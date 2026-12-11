"""Command line entry point: fwb."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, data, synth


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
    c = sub.add_parser("check", help="run the data checks on a bar table")
    c.add_argument("file")
    c.add_argument("--tick", type=float)
    c.set_defaults(func=_check)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
