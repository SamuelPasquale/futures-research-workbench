"""Command line entry point: fwb."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, account, data, engine, firms, portfolio, research, strategies, synth, tearsheet
from .strategies import shared


def _synth(args) -> int:
    os.makedirs(args.out, exist_ok=True)
    manifest = {"synthetic": True, "note": "SYNTHETIC bars made by futures-workbench. Not market data.", "seed": args.seed,
                "start": args.start, "end": args.end, "generator": f"futures-workbench {__version__}", "files": {}}
    for symbol in args.symbol:
        bars = synth.generate(symbol, args.start, args.end, args.seed)
        path = synth.write(bars, os.path.join(args.out, f"{symbol}_1m.{args.format}"))
        info = synth.describe(bars)
        manifest["files"][os.path.basename(path)] = info
        print(f"{symbol}: {info['bars']:,} bars, {info['sessions']} sessions, {info['contracts']} contracts, "
              f"annual vol {info['annual_vol']:.1%} -> {path}")
    with open(os.path.join(args.out, "SYNTHETIC_MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    return 0


def _import(args) -> int:
    if args.format == "ninjatrader":
        bars = data.import_ninjatrader(args.file, args.symbol, args.tz or "UTC", args.stamp or "end")
    elif args.format == "databento":
        bars = data.import_databento(args.file, args.symbol)
    else:
        if not args.symbol:
            print("--symbol is required for --format csv", file=sys.stderr)
            return 2
        bars = data.import_csv(args.file, args.symbol, args.tz or "UTC", args.stamp or "start")
    if args.front:
        bars = data.front_by_volume(bars)
    data.save(bars, args.out)
    print(f"{len(bars):,} bars -> {args.out}")
    return _report(bars, args.tick)


def _report(bars, tick) -> int:
    findings = data.check(bars, tick=tick)
    for x in findings:
        print(x)
    return 1 if data.has_errors(findings) else 0


def _check(args) -> int:
    return _report(data.load(args.file), args.tick)


def _value(text: str):
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text


def _backtest(args) -> int:
    bars = data.load(args.data)
    params = dict(p.split("=", 1) for p in args.param)
    strat = shared.BUILT_IN[args.strategy](**{k: _value(v) for k, v in params.items()})
    costs = engine.CostModel(args.commission, args.slip, args.stop_slip if args.stop_slip is not None else args.slip)
    instrument = engine.Instrument(str(bars["symbol"].iat[0]), args.tick, args.point_value) if args.tick and args.point_value else None
    result = strategies.run(strat, bars, instrument, costs, None if args.flat_time == "none" else args.flat_time)
    m = result.metrics()
    print(f"{strat.name} {strat.params}")
    print(f"costs: {costs.commission_per_side:g} per side, {costs.market_slip_ticks:g} tick(s) on market and stop-entry fills, {costs.stop_slip_ticks:g} on stop exits")
    if not m["trades"]:
        print("no trades")
        return 0
    for label, key, fmt in (("trades", "trades", "{:,}"), ("sessions", "sessions", "{:,}"), ("net", "net", "{:,.2f}"), ("gross", "gross", "{:,.2f}"),
                            ("slippage", "slippage", "{:,.2f}"), ("commission", "commission", "{:,.2f}"), ("win rate", "win_rate", "{:.1%}"),
                            ("average trade", "avg_trade", "{:,.2f}"), ("profit factor", "profit_factor", "{:.2f}"),
                            ("Sharpe (daily, annualised)", "sharpe", "{:.2f}"), ("max drawdown", "max_drawdown", "{:,.2f}")):
        print(f"  {label:28s}{fmt.format(m[key])}")
    print("  exits: " + ", ".join(f"{k} {v}" for k, v in result.trades["reason"].value_counts().items()))
    if result.open_at_end:
        print(f"  {result.open_at_end} trade(s) still open at the end of the data were dropped")
    if args.trades:
        result.trades.to_csv(args.trades, index=False)
        print(f"  trades -> {args.trades}")
    if args.tearsheet:
        with open(args.tearsheet, "w", encoding="utf-8") as f:
            f.write(tearsheet.render(result))
        print(f"  tear sheet -> {args.tearsheet}")
    if args.check_causal:
        problems = strategies.check_causal(strat, bars)
        print("  lookahead test: " + ("passed" if not problems else "FAILED"))
        for line in problems[:5]:
            print("    " + line)
        return 1 if problems else 0
    return 0


def _sweep(args) -> int:
    bars = data.load(args.data)
    grid = {}
    for item in args.grid:
        name, values = item.split("=", 1)
        grid[name] = [_value(v) for v in values.split(",")]
    costs = engine.CostModel(args.commission, args.slip, args.slip)
    study = research.Study(args.ledger, args.holdout_start, costs)
    factory = shared.BUILT_IN[args.strategy]
    sweep = study.sweep(factory, grid, bars)
    table = sweep.table.drop(columns=["ledger_seq"]).sort_values("sharpe", ascending=False)
    print(table.to_string(index=False, float_format=lambda v: f"{v:,.2f}"))
    strat = factory(**sweep.best_params())
    print()
    print("Best variant, judged against every trial in the ledger:")
    print(research.card_text(study.report(study.run(strat, bars))))
    if len(sweep.table) >= 2 and len(sweep.daily) >= 40:
        p = sweep.pbo(args.pbo_splits)
        print(f"  probability of backtest overfitting (CSCV, {p['n_combinations']} splits): {p['pbo']:.2f}")
    print(f"ledger: {args.ledger} ({len(study.ledger.entries())} entries)")
    return 0


def _portfolio(args) -> int:
    components, sizes = {}, {}
    for item in args.component:
        name, rest = item.split("=", 1)
        path, _, size = rest.partition("@")
        components[name] = portfolio.load_trades(path, args.tz)
        sizes[name] = float(size) if size else 1.0
    book = portfolio.combine(components, sizes)
    s = book.summary()
    print(f"{s['components']} components, {s['sessions']:,} sessions")
    for label, key, fmt in (("net", "net", "{:,.2f}"), ("Sharpe (daily, annualised)", "sharpe", "{:.2f}"), ("max drawdown", "max_drawdown", "{:,.2f}"),
                            ("sum of component drawdowns", "sum_of_component_drawdowns", "{:,.2f}"), ("worst day", "worst_day", "{:,.2f}"),
                            ("mean pairwise correlation", "mean_pairwise_correlation", "{:.2f}")):
        print(f"  {label:28s}{fmt.format(s[key])}")
    print(book.components().to_string(index=False, float_format=lambda v: f"{v:,.2f}"))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(tearsheet.render_portfolio(book, args.title))
        print(f"tear sheet -> {args.out}")
    return 0


def _account(args) -> int:
    rules = firms.RULES[args.rules] if args.rules in firms.RULES else account.RuleSet.load(args.rules)
    if args.show_rules:
        print(rules.to_json())
        return 0
    if not args.trades:
        print("--trades is required", file=sys.stderr)
        return 2
    try:
        days = account.from_trades(args.trades, args.tz)
    except (OSError, ValueError) as e:
        print(f"cannot read the trade list: {e}", file=sys.stderr)
        return 2
    sizes = [float(x) for x in args.sizes.split(",")]
    print(f"rules: {rules.name} (as of {rules.as_of}; {rules.source})")
    print(f"history: {len(days):,} trading days, {int((days['net'] != 0).sum()):,} with trades; {args.paths:,} resampled paths of {args.months} months, blocks of {args.block} days")
    try:
        table = account.size_sweep(days, rules, sizes, months=args.months, paths=args.paths, block=args.block, seed=args.seed)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    table.columns = ["size", "pass rate", "days to pass", "funded lost", "P(payout)", "days to 1st payout", "mean cash", "median cash", "10th pct cash", "P(net loss)", "mean fees", "95th pct own money"]
    print(table.to_string(index=False, na_rep="-", formatters={
        "size": "{:g}".format, "pass rate": "{:.0%}".format, "funded lost": "{:.0%}".format, "P(payout)": "{:.0%}".format, "P(net loss)": "{:.0%}".format,
        "days to pass": "{:.0f}".format, "days to 1st payout": "{:.0f}".format, "mean cash": "{:,.0f}".format, "median cash": "{:,.0f}".format,
        "10th pct cash": "{:,.0f}".format, "mean fees": "{:,.0f}".format, "95th pct own money": "{:,.0f}".format}))
    return 0


def _ui(args) -> int:
    from . import ui
    ui.serve(args.workspace, args.data, args.ledger, args.port, args.holdout_start, not args.no_browser)
    return 0


def _demo(args) -> int:
    from . import ui
    files = ui.build_demo(args.out)
    print(f"{len(files)} files -> {args.out} (open index.html, or host the folder as static files)")
    return 0


def _ledger(args) -> int:
    led = research.Ledger(args.file)
    entries = led.entries()
    problems = led.verify()
    counts = {}
    for e in entries:
        key = (e.get("family", ""), e["kind"])
        counts[key] = counts.get(key, 0) + 1
    for (family, kind), k in sorted(counts.items()):
        print(f"{family:20s} {kind:16s} {k}")
    print(f"{len(entries)} entries; chain " + ("intact" if not problems else "BROKEN"))
    for line in problems[:10]:
        print("  " + line)
    return 1 if problems else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="fwb", description="futures-workbench command line")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("synth", help="generate SYNTHETIC 1-minute bars (not market data)")
    s.add_argument("--symbol", nargs="+", default=sorted(synth.SPECS), choices=sorted(synth.SPECS))
    s.add_argument("--start", default="2021-01-04")
    s.add_argument("--end", default="2024-12-31")
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--out", default=os.path.join("data", "synthetic"))
    s.add_argument("--format", default="csv.gz", choices=["csv.gz", "csv", "parquet"])
    s.set_defaults(func=_synth)
    i = sub.add_parser("import", help="convert a bar file you hold into the workbench's bar table, then check it")
    i.add_argument("file")
    i.add_argument("--format", required=True, choices=["csv", "ninjatrader", "databento"])
    i.add_argument("--symbol", help="your name for the instrument, for example ES (read from the file name or data when left out)")
    i.add_argument("--tz", help="time zone of the file's times when they carry no offset (default UTC)")
    i.add_argument("--stamp", choices=["start", "end"], help="whether each time is the bar's start or end (default: end for ninjatrader, start for csv)")
    i.add_argument("--front", action="store_true", help="the file holds several contracts: keep the previous session's highest-volume contract")
    i.add_argument("--tick", type=float, help="tick size, to check that prices sit on the grid")
    i.add_argument("--out", required=True, help="output file: .csv, .csv.gz or .parquet")
    i.set_defaults(func=_import)
    b = sub.add_parser("backtest", help="run one of the example strategies on a bar table")
    b.add_argument("--data", required=True)
    b.add_argument("--strategy", required=True, choices=sorted(shared.BUILT_IN))
    b.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="strategy parameter, repeatable")
    b.add_argument("--commission", type=float, default=2.0, help="per contract per side (default 2.0)")
    b.add_argument("--slip", type=float, default=1.0, help="ticks of slippage on market and stop-entry fills (default 1)")
    b.add_argument("--stop-slip", type=float, help="ticks of slippage on stop exits (default: same as --slip)")
    b.add_argument("--flat-time", default="16:55", help='ET time by which positions are closed, or "none" (default 16:55)')
    b.add_argument("--tick", type=float, help="tick size, for a symbol without a built-in specification")
    b.add_argument("--point-value", type=float, help="currency per point, with --tick")
    b.add_argument("--trades", help="write the trade list to this CSV file")
    b.add_argument("--tearsheet", help="write a self-contained HTML tear sheet to this file")
    b.add_argument("--check-causal", action="store_true", help="also run the lookahead test")
    b.set_defaults(func=_backtest)
    w = sub.add_parser("sweep", help="run a parameter grid; every variant is recorded and the best one is judged against all of them")
    w.add_argument("--data", required=True)
    w.add_argument("--strategy", required=True, choices=sorted(shared.BUILT_IN))
    w.add_argument("--grid", action="append", required=True, metavar="NAME=V1,V2,...", help="values to try for one parameter, repeatable")
    w.add_argument("--ledger", required=True, help="trial ledger file (created if missing, appended to otherwise)")
    w.add_argument("--holdout-start", help="first date of the sealed holdout; the sweep sees only earlier sessions")
    w.add_argument("--commission", type=float, default=2.0)
    w.add_argument("--slip", type=float, default=1.0)
    w.add_argument("--pbo-splits", type=int, default=10)
    w.set_defaults(func=_sweep)
    f = sub.add_parser("portfolio", help="combine trade lists into one book: figures, correlations and a tear sheet")
    f.add_argument("component", nargs="+", metavar="NAME=TRADES.csv[@SIZE]", help="a trade list (from `fwb backtest --trades`, NinjaTrader or any CSV with exit time and profit) and an optional size multiplier")
    f.add_argument("--tz", default="UTC", help="time zone of trade times that carry no offset (default UTC)")
    f.add_argument("--out", help="write a self-contained HTML tear sheet to this file")
    f.add_argument("--title", default="Portfolio")
    f.set_defaults(func=_portfolio)
    a = sub.add_parser("account", help="run a trade list through a funded-account rule set at several sizes")
    a.add_argument("--trades", help="trade list: from `fwb backtest --trades`, NinjaTrader, or any CSV with exit time and profit")
    a.add_argument("--rules", required=True, help=f"a JSON file, or one of the included accounts: {', '.join(firms.RULES)}")
    a.add_argument("--show-rules", action="store_true", help="print the rule set as JSON (a template for your own file) and stop")
    a.add_argument("--sizes", default="1,2,3,4,5", help="size multipliers to compare (default 1,2,3,4,5)")
    a.add_argument("--months", type=int, default=12)
    a.add_argument("--paths", type=int, default=1000)
    a.add_argument("--block", type=int, default=5, help="days per resampled block (default 5)")
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--tz", default="UTC", help="time zone of trade times that carry no offset (default UTC)")
    a.set_defaults(func=_account)
    u = sub.add_parser("ui", help="open the browser UI (served on this machine only)")
    u.add_argument("--workspace", default="workspace", help="folder for everything loaded or saved in the page; created when missing (default workspace)")
    u.add_argument("--data", default=os.path.join("data", "synthetic"), help="another folder of bar tables to list as well (default data/synthetic)")
    u.add_argument("--ledger", help="trial ledger file; every run from the page is recorded here (default trials.jsonl in the workspace)")
    u.add_argument("--holdout-start", help="first date of the sealed holdout; the page sees only earlier sessions")
    u.add_argument("--port", type=int, default=8765)
    u.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    u.set_defaults(func=_ui)
    d = sub.add_parser("demo", help="write the read-only demo (precomputed runs on SYNTHETIC data) as static files")
    d.add_argument("--out", default=os.path.join("docs", "demo"))
    d.set_defaults(func=_demo)
    g = sub.add_parser("ledger", help="verify a trial ledger and count its entries")
    g.add_argument("file")
    g.set_defaults(func=_ledger)
    c = sub.add_parser("check", help="run the data checks on a bar table")
    c.add_argument("file")
    c.add_argument("--tick", type=float)
    c.set_defaults(func=_check)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
