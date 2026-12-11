"""Command line entry point: fwb."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, synth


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
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
