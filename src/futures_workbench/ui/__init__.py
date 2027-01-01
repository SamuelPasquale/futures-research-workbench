"""Browser UI: a page in front of the same engine, statistics, portfolio code and account simulator the command line uses.

`fwb ui` starts a small server on this machine only (127.0.0.1) and opens the page. What you load or save from the page
goes into the workspace folder (see workspace.py). Every backtest run from the page is recorded in the trial ledger,
exactly as `fwb sweep` records its variants, so clicking through parameters in a browser cannot hide trials from the
overfitting statistics.

`fwb demo` writes the same page as static files with a few precomputed runs on synthetic data, for hosting read-only.

The server uses only the standard library. It answers local requests only, and a page on another site cannot use it:
the host name is checked, a foreign Origin is refused, and every write needs a content type that browsers do not send
across sites without permission. This matters because a strategy file added here is Python code that runs on this machine.
"""
from __future__ import annotations

import base64
import collections
import dataclasses
import inspect
import itertools
import json
import math
import mimetypes
import os
import secrets
import shutil
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from .. import __version__, account, data, engine, firms, portfolio, research, sample, stats, strategies as _strategies, synth, tearsheet
from ..workspace import STATUSES, Workspace, book_days, coerce_params, outline, strategy_params
from ..strategies import builder, shared

MAX_JSON, MAX_UPLOAD = 1_000_000, 2_000_000_000
SIZES = "0.5,1,1.5,2,3"
MAX_VARIATIONS = 60


def _finite(d: dict) -> dict:
    """JSON has no NaN or infinity (a profit factor with no losing trade is infinite)."""
    return {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in d.items()}


def _days_json(frame: pd.DataFrame) -> dict:
    return {"dates": [str(d) for d in frame.index], **{c: [round(float(v), 2) + 0.0 for v in frame[c]] for c in ("net", "low", "high")}}


class Workbench:
    """What the page can ask for. One instance per server; work is serialised because runs share a ledger and a workspace."""

    def __init__(self, workspace: str, data_dir: str | None = None, ledger_path: str | None = None, holdout_start: str | None = None, paths: int = 1000):
        self.ws = Workspace(workspace, data_dir)
        self.ledger_path = ledger_path or self.ws.path("trials.jsonl")
        self.holdout_start, self.paths = holdout_start, paths
        self._lock, self._bars = threading.RLock(), {}
        self._recent = collections.OrderedDict()             # trial number -> (result, output), so a run can be saved after the fact
        self._incoming = tempfile.TemporaryDirectory(prefix="fwb-")
        self._pending = {}                                   # token -> {path, filename, bars, options}

    # what is in the workspace
    def info(self) -> dict:
        with self._lock:
            found, files = self.ws.strategies()
            info = {name: {"doc": (s["cls"].__doc__ or "").strip().split("\n")[0], "params": strategy_params(s["cls"]), "file": s["file"],
                           "title": getattr(s["cls"], "title", None) if s["file"] is None else None, "built": issubclass(s["cls"], builder.BuiltStrategy)} for name, s in found.items()}
            own = set(self.ws._files("data", (".csv", ".gz", ".parquet")))
            return {"version": __version__, "mode": "local", "workspace": self.ws.root, "datasets": list(self.ws.datasets()), "own_datasets": sorted(own),
                    "strategies": info, "strategy_files": files, "results": self.ws.results(), "portfolios": self.ws.portfolios(),
                    "rules": {k: dataclasses.asdict(r) for k, r in self.ws.rules().items()}, "included_rules": list(firms.RULES),
                    "notes": self.ws.notes(), "statuses": STATUSES, "pages": self.ws.pages(),
                    "instruments": {k: [i.tick, i.point_value] for k, i in engine.INSTRUMENTS.items()},
                    "defaults": {"commission": 2.0, "slip": 1.0, "sizes": SIZES, "months": 12},
                    "holdout_start": self.holdout_start, "ledger": os.path.basename(self.ledger_path)}

    def ledger(self) -> dict:
        led = research.Ledger(self.ledger_path)
        entries = led.entries()
        counts = {}
        for e in entries:
            counts[e.get("family", "")] = counts.get(e.get("family", ""), 0) + (e["kind"] == "trial")
        recent = [{"seq": e["seq"], "kind": e["kind"], "family": e.get("family", ""), "params": e.get("params", {}), "net": e.get("net"),
                   "sharpe": e.get("sharpe_daily"), "trades": e.get("trades")} for e in entries[-50:]][::-1]
        return {"entries": len(entries), "intact": not led.verify(), "trials_by_family": counts, "recent": recent}

    def daily(self, req: dict) -> dict:
        return _days_json(self.ws.daily(str(req.get("key", ""))))

    def day_paths(self, req: dict) -> dict:
        return self.ws.day_paths(str(req.get("key", ""))) or {"minutes": 1, "days": {}}

    def trades(self, req: dict) -> dict:
        return {"trades": self.ws.trades(str(req.get("key", "")))}

    def position(self, req: dict) -> dict:
        with self._lock:
            return self.ws.largest_position(req.get("items"))

    def benchmark(self, req: dict) -> dict:
        with self._lock:
            return {"key": self.ws.add_benchmark(str(req.get("data", "")))}

    def page_call(self, req: dict) -> dict:
        return {"answer": self.ws.page_call(str(req.get("page", "")), str(req.get("call", "")), dict(req.get("args") or {}))}

    # backtests
    def _load(self, name: str):
        paths = self.ws.datasets()
        if name not in paths:                                # a listed file name only: no paths from the page
            raise ValueError(f"no bar table named {name!r} in the workspace")
        key = (name, os.path.getmtime(paths[name]))
        if key not in self._bars:
            self._bars = {key: data.load(paths[name])}       # keep one table in memory
        return self._bars[key]

    def run(self, req: dict) -> dict:
        """One backtest, recorded as a trial, with its report card, tear sheet and (optionally) the lookahead test."""
        name = str(req.get("strategy", ""))
        with self._lock:
            found, _ = self.ws.strategies()
            if name not in found:
                raise ValueError(f"unknown strategy {name!r}")
            cls = found[name]["cls"]
            strat = cls(**coerce_params(cls, req.get("params") or {}))
            slip = float(req.get("slip", 1.0))
            costs = engine.CostModel(float(req.get("commission", 2.0)), slip, slip)
            bars = self._load(str(req.get("data", "")))
            study = research.Study(self.ledger_path, self.holdout_start, costs)
            try:
                result = study.run(strat, bars)
                lookahead = _strategies.check_causal(strat, study.research_bars(bars))[:5] if req.get("check_causal") else None
            except Exception as e:
                if found[name]["file"] is None or isinstance(e, ValueError):
                    raise
                raise ValueError(f"{found[name]['file']} failed: {type(e).__name__}: {e}") from e
            card = research.card_text(study.report(result))
            out = {"strategy": name, "data": str(req.get("data")), "params": strat.params, "metrics": _finite(result.metrics()),
                   "trial": int(result.meta["ledger_seq"]), "lookahead": lookahead, "days": _days_json(account.daily_extremes(result)), "tearsheet": tearsheet.render(result, card_text=card)}
            self._recent[out["trial"]] = (result, out)
            while len(self._recent) > 10:
                self._recent.popitem(last=False)
        return out

    def _trial(self, number):
        if int(number) not in self._recent:
            raise ValueError("that run is no longer in memory; run it again")
        return self._recent[int(number)]

    def save_run(self, req: dict) -> dict:
        """Keeps a recent run as a result, so it can join a portfolio."""
        with self._lock:
            result, out = self._trial(req.get("trial", 0))
            paths = account.day_paths(result, research.Study(self.ledger_path, self.holdout_start, result.costs).research_bars(self._load(out["data"])))
            if not out["metrics"]["trades"]:
                raise ValueError("this run has no trades")
            c = result.costs
            meta = {"kind": "backtest", "strategy": out["strategy"], "params": out["params"], "data": out["data"], "trial": out["trial"], "trades": out["metrics"]["trades"],
                    "costs": f"{c.commission_per_side:g} per side, {c.market_slip_ticks:g} tick(s) slippage", "intraday": True, "lookahead_failed": bool(out["lookahead"])}
            return {"key": self.ws.add_result(req.get("name") or f"{out['strategy']} {out['trial']}", account.daily_extremes(result), meta, trades=result.trades, paths=paths)}

    def vary(self, req: dict) -> dict:
        """Every combination of a few values of one or two settings. Each one is a trial in the ledger, and the best is
        judged against all of them."""
        name = str(req.get("strategy", ""))
        with self._lock:
            found, _ = self.ws.strategies()
            if name not in found:
                raise ValueError(f"unknown strategy {name!r}")
            cls, raw = found[name]["cls"], req.get("vary") or {}
            if not 1 <= len(raw) <= 2:
                raise ValueError("choose one or two settings to vary")
            base = coerce_params(cls, {k: v for k, v in (req.get("params") or {}).items() if k not in raw})
            grid = {}
            for key, text in raw.items():
                values = [coerce_params(cls, {key: v.strip()}).get(key) for v in str(text).split(",") if v.strip()]
                grid[key] = list(dict.fromkeys(values))
            total = math.prod(len(v) for v in grid.values())
            if not 2 <= total <= MAX_VARIATIONS:
                raise ValueError(f"that makes {total} variations; 2 to {MAX_VARIATIONS} can be tested at once")
            for values in itertools.product(*grid.values()):     # a wrong combination is refused before any of them is recorded
                made = cls(**base, **dict(zip(grid, values)))
                if hasattr(made, "check"):
                    made.check()
            slip = float(req.get("slip", 1.0))
            study = research.Study(self.ledger_path, self.holdout_start, engine.CostModel(float(req.get("commission", 2.0)), slip, slip))
            sweep = study.sweep(lambda **kw: cls(**base, **kw), grid, self._load(str(req.get("data", ""))), family=cls().name)
            best = sweep.best()
            seq = int(sweep.table["ledger_seq"].iat[best])
            trials = study.ledger.of("trial", cls().name)
            daily = sweep.daily.iloc[:, best].to_numpy(float)
            sharpes = pd.Series([t["sharpe_daily"] for t in trials], dtype=float)
            corrected = stats.deflated_sharpe(stats.sharpe(daily), len(daily), len(trials), float(sharpes.var(ddof=1)), *stats.moments(daily)) if daily.std() > 0 else {"dsr": None, "sr0": None}
            overfit = sweep.pbo()["pbo"] if len(sweep.daily) >= 40 else None
        return {"strategy": name, "vary": grid, "rows": json.loads(sweep.table.to_json(orient="records")), "best": best, "trial": seq, "trials": len(trials),
                **_finite({"real": corrected["dsr"], "luck": None if corrected["sr0"] is None else corrected["sr0"] * math.sqrt(252), "overfit": overfit})}

    # writing strategies
    def strategy_source(self, req: dict) -> dict:
        """The code of a strategy, and its choices when it was made on the Strategies page."""
        with self._lock:
            found, files = self.ws.strategies()
            name, file = str(req.get("name", "")), str(req.get("file", ""))
            if name in found:
                s = found[name]
                if s["file"] is None:
                    return {"file": None, "source": inspect.getsource(s["cls"])}
                file = s["file"]
            elif file not in [f["file"] for f in files]:     # a file that does not load can still be opened and corrected
                raise ValueError(f"unknown strategy {name or file!r}")
            with open(self.ws.path("strategies", file), encoding="utf-8") as f:
                return {"file": file, "source": f.read()}

    def write_strategy(self, req: dict) -> dict:
        """Saves code from the editor. The file runs here for the first time, as with an uploaded one."""
        file = str(req.get("file", "")).strip()
        file += "" if file.endswith(".py") else ".py"
        with self._lock:
            if not req.get("replace") and os.path.exists(self.ws.path("strategies", os.path.basename(file))):
                raise ValueError(f"{file} already exists; use another name")
            return {"file": file, "added": self.ws.save_strategy(str(req.get("source", "")), file)}

    def build_strategy(self, req: dict) -> dict:
        """Makes a strategy from the choices on the page and saves it as a Python file. With preview, it is only described."""
        name = str(req.get("name", "")).strip()
        made = builder.from_choices(name, req.get("choices") or {})
        if req.get("preview"):
            return {"about": builder.describe(made), "source": builder.source(made)}
        with self._lock:
            found, _ = self.ws.strategies()
            if name in found and not req.get("replace"):
                raise ValueError(f"there is already a strategy named {name!r}")
            return self.write_strategy({"file": (found[name]["file"] if name in found and found[name]["file"] else name), "source": builder.source(made), "replace": req.get("replace")})

    def save_note(self, req: dict) -> dict:
        with self._lock:
            if req.get("remove"):
                self.ws.drop_note(str(req.get("name", "")))
            else:
                self.ws.save_note(str(req.get("name", "")), str(req.get("status", "")), str(req.get("note", "")))
        return {"ok": True}

    def save_rules(self, req: dict) -> dict:
        """Account rules entered on the page."""
        with self._lock:
            return {"added": [self.ws.add_rules(dict(req.get("rules") or {}))]}

    # portfolios and the account simulator
    def simulate_account(self, req: dict) -> dict:
        """A portfolio (items, start, end) or a recent run (trial) through a rule set, at several multiples of its size."""
        rules = self.ws.rules().get(str(req.get("rules", "")))
        if rules is None:
            raise ValueError(f"unknown rule set {req.get('rules')!r}")
        try:
            sizes = [float(x) for x in str(req.get("sizes", SIZES)).split(",") if x.strip()]
            months = int(req.get("months", 12))
        except ValueError:
            raise ValueError("sizes are numbers separated by commas, and months is a whole number") from None
        if not sizes or len(sizes) > 12 or not all(math.isfinite(s) and 0 < s <= 1000 for s in sizes) or not 1 <= months <= 60:
            raise ValueError("give 1 to 12 sizes above 0, and 1 to 60 months")
        with self._lock:
            days = account.daily_extremes(self._trial(req["trial"])[0]) if req.get("trial") else self._book_days(req)
        table = account.size_sweep(days, rules, sorted(set(sizes)), months=months, paths=self.paths)
        return {"rules": rules.name, "as_of": rules.as_of, "source": rules.source, "months": months, "paths": self.paths, "days": len(days),
                "rows": json.loads(table.to_json(orient="records"))}

    def _book_days(self, req: dict) -> pd.DataFrame:
        frames, sizes = self.ws.book(req.get("items"), req.get("start"), req.get("end"))
        return book_days(frames, sizes, {k: self.ws.day_paths(k) for k in frames})

    def report(self, req: dict) -> dict:
        with self._lock:
            frames, sizes = self.ws.book(req.get("items"), req.get("start"), req.get("end"))
            sample = any(r["kind"] == "sample" for r in self.ws.results() if r["key"] in frames)
        return {"html": tearsheet.render_portfolio(portfolio.combine({k: d["net"] for k, d in frames.items()}, sizes), str(req.get("title") or "Portfolio")[:80],
                                                   note="Includes sample results, which are random trades with a profit built in." if sample else "")}

    def tearsheet(self, req: dict) -> dict:
        """The tear sheet of one saved result, whichever program its trades came from."""
        key = str(req.get("key", ""))
        with self._lock:
            daily = self.ws.daily(key)
            meta = next(r for r in self.ws.results() if r["key"] == key)
        about = {"backtest": f"Strategy {meta.get('strategy')}, trial {meta.get('trial')}, costs {meta.get('costs')}.", "sample": f"Sample data: {meta.get('source')}."}
        return {"html": tearsheet.render_daily(daily["net"], key, about.get(meta["kind"], f"Loaded from {meta.get('source')}."), meta.get("trades"))}

    def save_portfolio(self, req: dict) -> dict:
        with self._lock:
            self.ws.save_portfolio(req.get("name", ""), req.get("items"), req.get("note", ""))
        return {"ok": True}

    def delete_portfolio(self, req: dict) -> dict:
        with self._lock:
            self.ws.delete_portfolio(str(req.get("name", "")))
        return {"ok": True}

    def remove(self, req: dict) -> dict:
        with self._lock:
            self.ws.remove(str(req.get("kind", "")), str(req.get("key", "")))
        return {"ok": True}

    # files from the page: upload, look at it, then add it
    def upload(self, filename: str, stream, length: int) -> dict:
        """Copies an uploaded file to a temporary folder. Nothing is read or run yet."""
        filename = os.path.basename(filename.replace("\\", "/"))
        token = secrets.token_hex(8)
        folder = os.path.join(self._incoming.name, token)
        os.makedirs(folder)
        path = os.path.join(folder, "upload" + "".join(c for c in filename if c.isalnum() or c in " ._-")[-120:])
        left = length
        with open(path, "wb") as f:
            while left > 0:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            shutil.rmtree(folder, ignore_errors=True)
            raise ValueError("the upload was cut off")
        self._pending[token] = {"path": path, "filename": filename}
        return {"token": token, "filename": filename, "bytes": length}

    def _read(self, req: dict):
        up = self._pending.get(str(req.get("token", "")))
        if up is None:
            raise ValueError("choose the file again")
        return up, str(req.get("kind", "")), dict(req.get("options") or {})

    def _pending_bars(self, up: dict, options: dict) -> pd.DataFrame:
        shape = {k: options.get(k) for k in ("format", "symbol", "tz", "stamp", "front")}
        if up.get("shape") != shape:                         # the preview's table is reused when nothing that affects it changed
            path = up["path"]
            if shape["format"] == "ninjatrader":             # this importer reads the symbol and contract from the file name
                named = os.path.join(os.path.dirname(path), os.path.basename(path)[len("upload"):])
                if not os.path.exists(named):
                    shutil.copyfile(path, named)
                path = named
            up["bars"], up["shape"] = self.ws.read_bars(path, options), shape
        return up["bars"]

    @staticmethod
    def _text(up: dict) -> str:
        with open(up["path"], "rb") as f:
            raw = f.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("this file is too large for its kind")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("this is not a text file") from None

    def preview(self, req: dict) -> dict:
        """What the file holds and what the checks say. A strategy file is shown, not run."""
        up, kind, options = self._read(req)
        with self._lock:
            if kind == "data":
                bars = self._pending_bars(up, options)
                if bars.empty:
                    raise ValueError("no bars found in this file")
                symbol = str(bars["symbol"].iat[0])
                inst = self.ws.instrument_for(symbol, options)
                findings = data.check(bars, tick=inst.tick if inst else None)
                head = [[str(r.ts)[:16], *(f"{v:g}" for v in (r.open, r.high, r.low, r.close, r.volume))] for r in bars.head(5).itertuples()]
                return {"symbol": symbol, "bars": len(bars), "first": str(bars["session"].iat[0]), "last": str(bars["session"].iat[-1]), "head": head,
                        "contracts": int(bars["contract"].nunique()), "findings": [{"level": f.level, "message": f.message} for f in findings],
                        "needs_spec": inst is None, "ok": not data.has_errors(findings)}
            if kind == "strategies":
                source = self._text(up)
                classes = outline(source, up["filename"])
                return {"source": source, "classes": classes, "ok": bool(classes), "needs_spec": False,
                        "findings": [] if classes else [{"level": "error", "message": "no class with an orders(bars) method was found in this file"}]}
            if kind == "results":
                frame, trades, intraday = self._trade_list(up, options)
                note = [] if intraday else [{"level": "info", "message": "closed profit only: intraday account limits will look easier than they are"}]
                return {"days": len(frame), "trades": trades, "net": float(frame["net"].sum()), "first": str(frame.index[0]), "last": str(frame.index[-1]), "findings": note, "ok": True}
            if kind == "rules":
                rules = account.RuleSet.from_dict(self._rules_json(up))
                return {"rules": dataclasses.asdict(rules), "findings": [], "ok": True}
        raise ValueError(f"unknown kind {kind!r}")

    def _trade_list(self, up: dict, options: dict):
        head = data.read_table(up["path"], sep=None, engine="python")
        intraday = {"mae", "mfe", "exit_session"} <= set(head.columns)
        return account.from_trades(up["path"], options.get("tz") or "UTC"), len(head), intraday

    def _rules_json(self, up: dict) -> dict:
        try:
            raw = json.loads(self._text(up))
        except json.JSONDecodeError as e:
            raise ValueError(f"not valid JSON, line {e.lineno}: {e.msg}") from None
        if not isinstance(raw, dict):
            raise ValueError("a rule set is one JSON object")
        return raw

    def add(self, req: dict) -> dict:
        """Adds an uploaded file to the workspace. For a strategy file this is the moment it runs for the first time."""
        up, kind, options = self._read(req)
        name = str(options.get("name") or os.path.splitext(up["filename"])[0])
        with self._lock:
            if kind == "data":
                bars = self._pending_bars(up, options)
                if data.has_errors(data.check(bars)) and not options.get("anyway"):
                    raise ValueError("the checks found errors in this file")
                added = [self.ws.add_bars(bars, name, options)]
            elif kind == "strategies":
                added = self.ws.add_strategy(self._text(up), up["filename"])
            elif kind == "results":
                frame, trades, intraday = self._trade_list(up, options)
                added = [self.ws.add_result(name, frame, {"kind": "import", "source": up["filename"], "trades": trades, "intraday": intraday}, source_file=up["path"])]
            elif kind == "rules":
                added = [self.ws.add_rules(self._rules_json(up))]
            else:
                raise ValueError(f"unknown kind {kind!r}")
            self._pending.pop(str(req["token"]), None)
            shutil.rmtree(os.path.dirname(up["path"]), ignore_errors=True)
        return {"added": added}

    def make_sample(self, req: dict) -> dict:
        """Synthetic bars, or the sample results and a portfolio of them. Both are made up; see synth.py and sample.py."""
        if req.get("kind") == "data":                          # takes a while, so the rest of the page stays usable meanwhile
            for symbol in sorted(synth.SPECS):
                file = f"{symbol}_1m.csv.gz"
                if file not in self.ws.datasets():
                    with tempfile.TemporaryDirectory(dir=self.ws.root) as tmp:
                        synth.write(synth.generate(symbol, "2022-01-03", "2023-12-29", 7), os.path.join(tmp, file))
                        with self._lock:
                            os.replace(os.path.join(tmp, file), self.ws.path("data", file))
            return {"ok": True}
        with self._lock:
            if req.get("kind") == "results":
                have = {r["key"] for r in self.ws.results()}
                for name, (frame, trades) in sample.generate().items():
                    if name not in have:
                        self.ws.add_result(name, frame, {"kind": "sample", "source": sample.NOTE, "trades": trades, "intraday": True})
                name, frame, trades, follows = sample.live()
                if name not in have:
                    self.ws.add_result(name, frame, {"kind": "import", "source": "simulated sample data", "trades": len(trades), "intraday": True, "role": "live", "tracks": follows}, trades)
                if not any(p["name"] == "Sample portfolio" for p in self.ws.portfolios()):
                    self.ws.save_portfolio("Sample portfolio", [{"key": k, "size": 1} for k in sample.SPECS])
                    self.ws.save_portfolio("Sample portfolio, three strategies", [{"key": "Sample trend", "size": 1}, {"key": "Sample reversal", "size": 2}, {"key": "Sample overnight", "size": 2}])
            else:
                raise ValueError("unknown sample")
        return {"ok": True}


# ------------------------------------------------------------------------------------------------------- server
def _handler(bench: Workbench):
    gets = {"/api/info": lambda q: bench.info(), "/api/ledger": lambda q: bench.ledger(), "/api/daily": bench.daily, "/api/path": bench.day_paths, "/api/trades": bench.trades, "/api/strategy": bench.strategy_source}
    posts = {"/api/run": bench.run, "/api/vary": bench.vary, "/api/strategy/build": bench.build_strategy, "/api/strategy/write": bench.write_strategy,
             "/api/note": bench.save_note, "/api/rules": bench.save_rules, "/api/save_run": bench.save_run, "/api/account": bench.simulate_account, "/api/report": bench.report, "/api/tearsheet": bench.tearsheet, "/api/preview": bench.preview,
             "/api/add": bench.add, "/api/remove": bench.remove, "/api/sample": bench.make_sample, "/api/position": bench.position, "/api/benchmark": bench.benchmark, "/api/page": bench.page_call,
             "/api/portfolio/save": bench.save_portfolio, "/api/portfolio/delete": bench.delete_portfolio}

    class Handler(BaseHTTPRequestHandler):
        server_version = "futures-workbench"

        def _send(self, code: int, body: bytes, kind: str):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def _local(self) -> bool:
            host = self.headers.get("Host") or ""
            if host.split(":")[0] not in ("127.0.0.1", "localhost"):     # a page on another site cannot reach the server by a made-up name
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin == f"http://{host}"

        def _answer(self, call, arg):
            try:
                self._json(200, call(arg))
            except (ValueError, TypeError, KeyError) as e:
                self._json(400, {"error": f"missing {e}" if isinstance(e, KeyError) else str(e)})
            except Exception as e:
                self._json(500, {"error": f"{type(e).__name__}: {e}"})

        def do_GET(self):
            if not self._local():
                return self._json(403, {"error": "local requests only"})
            url = urlsplit(self.path)
            if url.path in ("/", "/index.html"):
                return self._send(200, page().encode(), "text/html; charset=utf-8")
            if url.path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if url.path in gets:
                return self._answer(gets[url.path], {k: v[0] for k, v in parse_qs(url.query).items()})
            part = url.path.split("/")
            if len(part) == 4 and part[1] == "pages":           # /pages/<name>/<file>, from the workspace
                try:
                    with open(bench.ws.page_file(part[2], part[3] or "index.html"), "rb") as f:
                        return self._send(200, f.read(), (mimetypes.guess_type(part[3] or "index.html")[0] or "text/plain") + "; charset=utf-8")
                except ValueError:
                    pass
            self._json(404, {"error": "not found"})

        def do_POST(self):
            url, kind = urlsplit(self.path), self.headers.get("Content-Type", "").split(";")[0]
            wanted = "application/octet-stream" if url.path == "/api/upload" else "application/json"
            if not self._local() or kind != wanted:
                self.close_connection = True
                return self._json(403, {"error": "local requests from this page only"})
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = -1
            if not 0 <= length <= (MAX_UPLOAD if url.path == "/api/upload" else MAX_JSON):
                self.close_connection = True
                return self._json(413, {"error": "request too large"})
            if url.path == "/api/upload":
                name = parse_qs(url.query).get("name", ["file"])[0]
                return self._answer(lambda _: bench.upload(name, self.rfile, length), None)
            body = self.rfile.read(length)
            if url.path not in posts:
                return self._json(404, {"error": "not found"})
            self._answer(lambda raw: posts[url.path](json.loads(raw or b"{}")), body)

        def log_message(self, *args):
            pass

    return Handler


def make_server(bench: Workbench, port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), _handler(bench))


def serve(workspace: str = "workspace", data_dir: str | None = None, ledger_path: str | None = None, port: int = 8765, holdout_start: str | None = None,
          open_browser: bool = True) -> None:
    bench = Workbench(workspace, data_dir, ledger_path, holdout_start)
    server = make_server(bench, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"futures-workbench UI at {url}  (this machine only; Ctrl+C to stop)", flush=True)
    print(f"workspace: {bench.ws.root} ({len(bench.ws.datasets())} bar table(s), {len(bench.ws.results())} result(s)); ledger: {os.path.abspath(bench.ledger_path)}", flush=True)
    if open_browser:
        import webbrowser
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# --------------------------------------------------------------------------------------------------------- demo
def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name.lower()) + ".html"


def build_demo(out_dir: str, start: str = "2022-01-03", end: str = "2023-12-29", seed: int = 7, paths: int = 500) -> list[str]:
    """Writes a read-only copy of the page: the sample portfolio, and each example strategy at its default parameters on
    SYNTHETIC data. Portfolios can be rebuilt and resized in it, since that happens in the page. Returns the files written."""
    os.makedirs(out_dir, exist_ok=True)
    written, runs, daily, sheets, backtests, sweeps, sources = [], {}, {}, {}, {}, {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for symbol in sorted(synth.SPECS):
            synth.write(synth.generate(symbol, start, end, seed), os.path.join(tmp, f"{symbol}_1m.csv.gz"))
        bench = Workbench(os.path.join(tmp, "workspace"), tmp, paths=paths)
        for dataset in bench.ws.datasets():
            for name in shared.BUILT_IN:
                out = bench.run({"data": dataset, "strategy": name, "check_causal": True})
                symbol = dataset.split("_")[0]
                sheet = f"{name}_{symbol}.html"
                with open(os.path.join(out_dir, sheet), "w", encoding="utf-8") as f:
                    f.write(out.pop("tearsheet"))
                written.append(sheet)
                days = out.pop("days")
                run = runs[f"{dataset}|{name}"] = {**out, "tearsheet_file": sheet}
                if out["metrics"]["trades"]:
                    title = f"{shared.BUILT_IN[name].title}, {'S&P 500' if symbol == 'SYNES' else 'Nasdaq-100'}"
                    run["key"] = bench.save_run({"trial": out["trial"], "name": title})["key"]
                    backtests[run["key"]] = sheet
                else:
                    run["days"] = days
        for name, grid in (("orb", {"range_minutes": "5, 15, 30, 45, 60", "target_r": "0.75, 1, 1.5, 2, 3"}), ("volatility_breakout", {"k": "0.3, 0.4, 0.5, 0.6, 0.7"})):
            sweeps[name] = bench.vary({"data": "SYNES_1m.csv.gz", "strategy": name, "vary": grid})
        sources = {name: bench.strategy_source({"name": name})["source"] for name in shared.BUILT_IN}
        bench.make_sample({"kind": "results"})
        for p in bench.ws.portfolios():
            sheets[f"portfolio {p['name']}"] = (_slug(p["name"]), bench.report({"items": p["items"], "title": f"{p['name']} (random trades with a profit built in)"})["html"])
        for r in bench.ws.results():
            if r["kind"] != "backtest":                      # a backtest already has its own, fuller tear sheet
                sheets[r["key"]] = (_slug(f"result {r['key']}"), bench.tearsheet({"key": r["key"]})["html"])
            d = _days_json(bench.ws.daily(r["key"]))
            # whole dollars are enough for the extremes, which are only compared to the limits of an account
            daily[r["key"]] = {"dates": d["dates"], "net": d["net"], "low": [int(v) for v in d["low"]], "high": [int(v) for v in d["high"]]}
        trades = {r["key"]: bench.ws.trades(r["key"]) for r in bench.ws.results() if r.get("role") == "live"}
        info = bench.info()
        info.update({"mode": "demo", "ledger": "demo", "workspace": ""})
        demo = {"info": info, "runs": runs, "ledger": bench.ledger(), "daily": daily, "trades": trades, "sweeps": sweeps, "sources": sources, "sheets": {**backtests, **{k: v[0] for k, v in sheets.items()}},
                "note": f"The bars are SYNTHETIC ({start} to {end}, seed {seed}) and the sample results are random trades with a profit built in. "
                        "Nothing here is market data or the result of a real strategy."}
    for name, text in sheets.values():
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            f.write(text)
        written.append(name)
    # results that share a calendar share one copy of it
    calendars = []
    for d in demo["daily"].values():
        if d["dates"] not in calendars:
            calendars.append(d["dates"])
        d["dates"] = calendars.index(d["dates"])
    demo["calendars"] = calendars
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(demo))
    return ["index.html"] + written


# --------------------------------------------------------------------------------------------------------- page
def _static(name: str) -> str:
    return resources.files(__package__).joinpath("static", name).read_text(encoding="utf-8")


def page(demo: dict | None = None) -> str:
    """The page as one self-contained file: styles and scripts inside, nothing loaded from anywhere."""
    boot = "null" if demo is None else json.dumps(demo, default=str, separators=(",", ":")).replace("</", "<\\/")
    font = "data:font/woff2;base64," + base64.b64encode(resources.files(__package__).joinpath("static", "archivo.woff2").read_bytes()).decode()
    html = _static("index.html").replace("{{VERSION}}", __version__).replace("/*CSS*/", _static("app.css").replace("/*FONT*/", font))
    return html.replace("/*CORE*/", _static("core.js")).replace("/*APP*/", _static("app.js")).replace("/*DEMO*/null", boot)
