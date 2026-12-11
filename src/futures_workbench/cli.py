"""Command line entry point: fwb."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, data, engine, strategies, synth
from .strategies import examples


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
    strat = examples.REGISTRY[args.strategy](**{k: _value(v) for k, v in params.items()})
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
    if args.check_causal:
        problems = strategies.check_causal(strat, bars)
        print("  lookahead test: " + ("passed" if not problems else "FAILED"))
        for line in problems[:5]:
            print("    " + line)
        return 1 if problems else 0
    return 0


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
    b.add_argument("--strategy", required=True, choices=sorted(examples.REGISTRY))
    b.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="strategy parameter, repeatable")
    b.add_argument("--commission", type=float, default=2.0, help="per contract per side (default 2.0)")
    b.add_argument("--slip", type=float, default=1.0, help="ticks of slippage on market and stop-entry fills (default 1)")
    b.add_argument("--stop-slip", type=float, help="ticks of slippage on stop exits (default: same as --slip)")
    b.add_argument("--flat-time", default="16:55", help='ET time by which positions are closed, or "none" (default 16:55)')
    b.add_argument("--tick", type=float, help="tick size, for a symbol without a built-in specification")
    b.add_argument("--point-value", type=float, help="currency per point, with --tick")
    b.add_argument("--trades", help="write the trade list to this CSV file")
    b.add_argument("--check-causal", action="store_true", help="also run the lookahead test")
    b.set_defaults(func=_backtest)
    c = sub.add_parser("check", help="run the data checks on a bar table")
    c.add_argument("file")
    c.add_argument("--tick", type=float)
    c.set_defaults(func=_check)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
