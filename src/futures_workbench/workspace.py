"""Workspace: one folder on your computer that holds everything the browser page works with.

    data/          bar tables (.csv, .csv.gz, .parquet), and instruments.json for symbols you added yourself
    strategies/    your strategy files (.py)
    results/       saved backtests and imported trade lists: one row per day, the original trade list, and for a backtest the
                   profit through each day
    rules/         prop account rule sets (.json)
    notes.json     the status and notes of each strategy
    portfolios.json
    pages/         pages of your own, one folder each (see docs/your-own-pages.md)
    removed/       files removed from the page; nothing is deleted

The package holds code only and the workspace holds what is yours, so the package can be updated or replaced without
touching a strategy, a result or a setting.
"""
from __future__ import annotations

import ast
import datetime as dt
import html
import inspect
import json
import math
import os
import re
import shutil
import sys
import types

import numpy as np
import pandas as pd

from . import account, data, engine, firms, portfolio
from .strategies import shared

BAR_SUFFIXES = (".csv", ".csv.gz", ".parquet")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._+()&,-]{0,79}")
_PAGE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_FILE = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*\.(html|js|css|json|svg|png|woff2)")
MICROS = ("MES", "MNQ", "M2K", "MYM", "MGC", "MCL", "M6E", "M6J", "M6B", "M6A", "SIL", "MHG", "MBT", "MET")
_HIDDEN_PARAMS = ("name", "tick")
STATUSES = ("Idea", "Testing", "Ready", "Running", "Retired")


def safe_name(text: str, what: str = "name") -> str:
    """A name that is also safe as a file name: no folders, no leading dot, nothing the file system treats specially."""
    text = str(text).strip()
    if not _NAME.fullmatch(text) or text.endswith("."):
        raise ValueError(f"{what} {text[:80]!r} is not usable: start with a letter or number, then letters, numbers, spaces and . , _ + - & ( ) only")
    return text


# --------------------------------------------------------------------------------------------- strategies from files
def strategy_params(cls) -> list[dict]:
    """The parameters of a strategy class and their defaults, read from its constructor."""
    out = []
    for p in list(inspect.signature(cls).parameters.values()):
        if p.name in _HIDDEN_PARAMS or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is p.empty:
            raise ValueError(f"{cls.__name__}: parameter {p.name!r} needs a default value")
        out.append({"name": p.name, "default": p.default})
    return out


def coerce_params(cls, raw: dict) -> dict:
    """Form values to the types of the strategy's own defaults. Unknown names are an error, not ignored."""
    defaults = {p["name"]: p["default"] for p in strategy_params(cls)}
    out = {}
    for key, value in raw.items():
        if key not in defaults:
            raise ValueError(f"unknown parameter {key!r}")
        d = defaults[key]
        if value is None or value == "":
            continue
        if isinstance(d, bool):
            text = str(value).lower()
            if text not in ("true", "false"):
                raise ValueError(f"{key} must be true or false")
            out[key] = text == "true"
        elif isinstance(d, int):
            if float(value) != int(float(value)):
                raise ValueError(f"{key} must be a whole number")
            out[key] = int(float(value))
        elif isinstance(d, float):
            out[key] = float(value)
        elif d is None:                                      # no default to copy the type from: a number if it reads as one
            try:
                out[key] = float(value)
            except (TypeError, ValueError):
                out[key] = str(value)
        else:
            out[key] = str(value)
    return out


def outline(source: str, filename: str = "strategy.py") -> list[str]:
    """Names of the classes with an `orders` method in a strategy file, read WITHOUT running the file."""
    try:
        tree = ast.parse(source, filename)
    except SyntaxError as e:
        raise ValueError(f"{filename}, line {e.lineno}: {e.msg}") from None
    return [n.name for n in tree.body if isinstance(n, ast.ClassDef)
            and any(isinstance(m, ast.FunctionDef) and m.name == "orders" for m in n.body)]


def load_strategies(path: str) -> dict:
    """Imports a strategy file and returns name -> class. Importing RUNS the file, like any Python script."""
    stem = os.path.splitext(os.path.basename(path))[0]
    module_name = "fwb_strategy_" + re.sub(r"\W", "_", stem)
    module = types.ModuleType(module_name)
    module.__file__ = path
    sys.modules[module_name] = module                        # dataclasses look their module up here
    try:
        with open(path, encoding="utf-8") as f:
            exec(compile(f.read(), path, "exec"), module.__dict__)
    except Exception as e:
        sys.modules.pop(module_name, None)
        raise ValueError(f"{os.path.basename(path)} could not be loaded: {type(e).__name__}: {e}") from e
    found = {}
    for cls in vars(module).values():
        if not (inspect.isclass(cls) and cls.__module__ == module_name and callable(getattr(cls, "orders", None))):
            continue
        strategy_params(cls)
        try:
            made = cls()
            name, _ = str(made.name), dict(made.params)
        except Exception as e:
            raise ValueError(f"{cls.__name__} needs a name, a params dict and a default for every parameter ({type(e).__name__}: {e})") from e
        found[name if name not in found else f"{name} ({cls.__name__})"] = cls
    if not found:
        raise ValueError(f"{os.path.basename(path)} has no strategy: a class with a name, a params dict and an orders(bars) method")
    return found


# --------------------------------------------------------------------------------------------------------- workspace
class Workspace:
    def __init__(self, root: str, data_dir: str | None = None):
        """root: the workspace folder, created when missing. data_dir: another folder of bar tables to list as well (read only)."""
        self.root, self.data_dir = os.path.abspath(root), data_dir
        for sub in ("data", "strategies", "results", "rules"):
            os.makedirs(os.path.join(self.root, sub), exist_ok=True)
        self._modules, self._registered, self._pages = {}, set(), {}
        self._register_instruments()

    def path(self, *parts) -> str:
        return os.path.join(self.root, *parts)

    def _files(self, sub: str, suffix) -> list[str]:
        return sorted(f for f in os.listdir(self.path(sub)) if f.endswith(suffix) and not f.startswith("."))

    def _json(self, *parts, default=None):
        if not os.path.exists(self.path(*parts)):
            return default
        with open(self.path(*parts), encoding="utf-8") as f:
            return json.load(f)

    def _write_json(self, obj, *parts) -> None:
        tmp = self.path(*parts) + ".tmp"                     # written beside the file, then swapped in, so a crash cannot leave half a file
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1)
        os.replace(tmp, self.path(*parts))

    def _new(self, sub: str, filename: str) -> str:
        target = self.path(sub, filename)
        if os.path.exists(target):
            raise ValueError(f"{filename} already exists in the workspace; use another name or remove it first")
        return target

    # bar tables
    def datasets(self) -> dict:
        """File name -> path, from the workspace and from data_dir."""
        out = {}
        for folder in (self.data_dir, self.path("data")):
            if folder and os.path.isdir(folder):
                out.update({f: os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.endswith(BAR_SUFFIXES) and not f.startswith(".")})
        return dict(sorted(out.items()))

    def _register_instruments(self) -> None:
        """Symbols added in this workspace become known to the engine. The built-in specifications are never replaced."""
        for symbol, spec in (self._json("data", "instruments.json", default={}) or {}).items():
            if symbol not in engine.INSTRUMENTS or symbol in self._registered:
                engine.INSTRUMENTS[symbol] = engine.Instrument(symbol, float(spec["tick"]), float(spec["point_value"]))
                self._registered.add(symbol)

    @staticmethod
    def read_bars(path: str, options: dict) -> pd.DataFrame:
        """Runs the importer named in options: format, symbol, tz, stamp and front, as in `fwb import`."""
        fmt = options.get("format", "table")
        symbol, tz = (options.get("symbol") or "").strip() or None, options.get("tz") or "UTC"
        if fmt == "table":
            return data.load(path)
        if fmt == "ninjatrader":
            bars = data.import_ninjatrader(path, symbol, tz, options.get("stamp") or "end")
        elif fmt == "databento":
            bars = data.import_databento(path, symbol)
        elif fmt == "csv":
            if not symbol:
                raise ValueError("enter the symbol, for example ES")
            bars = data.import_csv(path, symbol, tz, options.get("stamp") or "start")
        else:
            raise ValueError(f"unknown format {fmt!r}")
        return data.front_by_volume(bars) if options.get("front") else bars

    def instrument_for(self, symbol: str, options: dict) -> engine.Instrument | None:
        """The built-in or saved specification of a symbol, or the one entered with the file. None when neither exists."""
        if symbol in engine.INSTRUMENTS:
            return engine.INSTRUMENTS[symbol]
        try:
            tick, point = float(options.get("tick") or 0), float(options.get("point_value") or 0)
        except ValueError:
            raise ValueError("tick size and point value must be numbers") from None
        return engine.Instrument(symbol, tick, point) if tick > 0 and point > 0 else None

    def add_bars(self, bars: pd.DataFrame, name: str, options: dict) -> str:
        symbol = str(bars["symbol"].iat[0])
        inst = self.instrument_for(symbol, options)
        if inst is None:
            raise ValueError(f"enter the tick size and point value of {symbol}")
        filename = safe_name(name, "file name")
        if not filename.endswith(BAR_SUFFIXES):
            filename += ".csv.gz"
        if filename in self.datasets():
            raise ValueError(f"{filename} already exists; use another name")
        data.save(bars, self._new("data", filename))
        if symbol not in engine.INSTRUMENTS:
            specs = self._json("data", "instruments.json", default={}) or {}
            specs[symbol] = {"tick": inst.tick, "point_value": inst.point_value}
            self._write_json(specs, "data", "instruments.json")
            self._register_instruments()
        return filename

    # strategies
    def strategies(self) -> tuple[dict, list[dict]]:
        """(name -> {cls, file}, files). Built-in examples first, then the workspace's own files. A file that fails to
        load is listed with its error and does not stop the others."""
        out = {name: {"cls": cls, "file": None} for name, cls in shared.BUILT_IN.items()}
        files = []
        for f in self._files("strategies", ".py"):
            path = self.path("strategies", f)
            stamp = (os.path.getmtime(path), os.path.getsize(path))
            if self._modules.get(f, (None,))[0] != stamp:    # load again only when the file has changed
                try:
                    self._modules[f] = (stamp, load_strategies(path), None)
                except ValueError as e:
                    self._modules[f] = (stamp, {}, str(e))
            _, found, error = self._modules[f]
            names = []
            for name, cls in found.items():
                key = name if name not in out else f"{name} ({os.path.splitext(f)[0]})"
                out[key] = {"cls": cls, "file": f}
                names.append(key)
            files.append({"file": f, "strategies": names, "error": error})
        return out, files

    def add_strategy(self, source: str, filename: str) -> list[str]:
        filename = safe_name(filename, "file name")
        if not filename.endswith(".py"):
            raise ValueError("a strategy file ends in .py")
        if not outline(source, filename):
            raise ValueError(f"{filename} has no class with an orders(bars) method")
        target = self._new("strategies", filename)
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(source)
        try:
            return list(load_strategies(target))
        except ValueError:
            os.remove(target)                                # it never loaded, so it was never part of the workspace
            raise

    def save_strategy(self, source: str, filename: str) -> list[str]:
        """Writes a strategy file from the page, over an earlier version of it if there is one. The earlier version is moved
        to removed/, and put back when the new one does not load."""
        filename = safe_name(filename, "file name")
        if not os.path.exists(self.path("strategies", filename)):
            return self.add_strategy(source, filename)
        if not outline(source, filename):
            raise ValueError(f"{filename} has no class with an orders(bars) method")
        kept = self.remove("strategies", filename)
        try:
            return self.add_strategy(source, filename)
        except ValueError:
            shutil.copyfile(os.path.join(kept, filename), self.path("strategies", filename))
            raise

    def notes(self) -> dict:
        """Strategy name -> {status, note}. A name without a strategy file is an idea that has not been written yet."""
        return self._json("notes.json", default={}) or {}

    def save_note(self, name: str, status: str, note: str) -> None:
        name, notes = safe_name(name), self.notes()
        if status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if len(note) > 5000:
            raise ValueError("notes can have up to 5,000 characters")
        notes[name] = {"status": status, "note": note}
        self._write_json(notes, "notes.json")

    def drop_note(self, name: str) -> None:
        self._write_json({k: v for k, v in self.notes().items() if k != name}, "notes.json")

    # results: what a portfolio is built from
    def results(self) -> list[dict]:
        return [{"key": f[:-5], **self._json("results", f), "path": os.path.exists(self.path("results", f[:-5] + ".path"))} for f in self._files("results", ".json")]

    def day_paths(self, key: str) -> dict | None:
        """The profit through each day (see account.day_paths), or None when the result has only daily figures."""
        return self._json("results", safe_name(key, "result") + ".path")

    def trades(self, key: str) -> list[dict]:
        """The trade list of a result in one form, whichever program wrote it. Columns that the list does not have are None."""
        key = safe_name(key, "result")
        path = self.path("results", key + ".trades.csv")
        if not os.path.exists(path):
            return []
        raw = data.read_table(path, sep=None, engine="python")
        have = {str(c).strip().lower(): c for c in raw.columns}

        def column(*names):
            c = next((have[n] for n in names if n in have), None)
            return None if c is None else raw[c]

        def times(c):
            if c is None:
                return [None] * len(raw)
            t = pd.to_datetime(c, errors="coerce", utc=True)
            return [None if pd.isna(x) else x.strftime("%Y-%m-%d %H:%M:%S") for x in t]
        enter, leave = times(column("entry_ts", "entry_time", "entry time")), times(column("exit_ts", "exit_time", "exit time", "close time", "time"))
        net, qty, day = column("net", "pnl", "profit", "profit/loss", "net profit"), column("qty", "quantity"), column("exit_session", "session")
        side, name, reason = column("side", "market pos.", "market position", "direction"), column("strategy"), column("reason", "exit", "exit name", "exit_name")
        first, last = column("entry_price", "entry", "entry price"), column("exit_price", "exit price")
        net = portfolio._money(net) if net is not None else pd.Series(0.0, index=raw.index)
        session = [str(d)[:10] for d in day] if day is not None else [str(d) for d in data.session_date(pd.to_datetime(pd.Series(leave), utc=True))]
        text = lambda c, i: None if c is None or pd.isna(c.iat[i]) else str(c.iat[i])            # noqa: E731
        number = lambda c, i: None if c is None or pd.isna(c.iat[i]) else float(portfolio._money(c.iloc[[i]]).iat[0])      # noqa: E731
        return [{"day": session[i], "strategy": text(name, i), "side": {"1": "long", "-1": "short"}.get((text(side, i) or "").lower().replace(".0", ""), (text(side, i) or "").lower() or None), "qty": number(qty, i),
                 "entry_time": enter[i], "exit_time": leave[i], "entry": number(first, i), "exit": number(last, i), "net": round(float(net.iat[i]), 2), "reason": text(reason, i)} for i in range(len(raw))]

    def largest_position(self, items) -> dict:
        """The most contracts held at the same moment, in standard contracts (a micro counts as a tenth). A trade without an
        exit time is held until the next entry of its strategy or the end of its day. unknown: results without entry times."""
        sizes, events, unknown = self.check_items(items), [], []
        for r in self.results():
            if r["key"] not in sizes:
                continue
            trades = sorted((t for t in self.trades(r["key"]) if t["entry_time"]), key=lambda t: t["entry_time"])
            if not trades:
                unknown.append(r["key"])
            symbol = str(r.get("data", "")).split("_")[0]
            unit = sizes[r["key"]] * float(r.get("contract", 0.1 if symbol in MICROS else 1))
            for i, t in enumerate(trades):
                end = t["exit_time"] or min(t["day"] + " 22:00:00", trades[i + 1]["entry_time"] if i + 1 < len(trades) else "9999")
                events += [(t["entry_time"], 1, unit * (t["qty"] or 1)), (end, 0, -unit * (t["qty"] or 1))]
        now, most, when = 0.0, 0.0, None
        for at, _, change in sorted(events):
            now += change
            if now > most + 1e-9:
                most, when = now, at
        return {"most": round(most, 3), "when": when, "unknown": unknown}

    def daily(self, key: str) -> pd.DataFrame:
        """net, low and high per session (see account.daily_extremes)."""
        path = self.path("results", safe_name(key, "result") + ".daily.csv")
        if not os.path.exists(path):
            raise ValueError(f"no saved result named {key!r}")
        frame = pd.read_csv(path)
        frame.index = pd.Index(pd.to_datetime(frame.pop("session")).dt.date, name="session")
        return frame[["net", "low", "high"]]

    def add_result(self, name: str, daily: pd.DataFrame, meta: dict, trades: pd.DataFrame | None = None, source_file: str | None = None, paths: dict | None = None) -> str:
        key = safe_name(name)
        self._new("results", key + ".json")
        if len(daily) < 2:
            raise ValueError("need at least two days")
        daily[["net", "low", "high"]].round(2).rename_axis("session").to_csv(self.path("results", key + ".daily.csv"))
        if trades is not None:
            trades.to_csv(self.path("results", key + ".trades.csv"), index=False)
        elif source_file:
            shutil.copyfile(source_file, self.path("results", key + ".trades.csv"))
        if paths and paths["days"]:
            with open(self.path("results", key + ".path"), "w", encoding="utf-8") as f:
                json.dump(paths, f, separators=(",", ":"))
        self._write_json({**meta, "first": str(daily.index[0]), "last": str(daily.index[-1]), "sessions": int(len(daily)),
                          "net": round(float(daily["net"].sum()), 2), "added": dt.datetime.now().strftime("%Y-%m-%d %H:%M")}, "results", key + ".json")
        return key

    # portfolios
    def portfolios(self) -> list[dict]:
        return self._json("portfolios.json", default=[]) or []

    def check_items(self, items) -> dict:
        """[{key, size}] -> {key: size}, with every key a saved result and every size positive."""
        sizes = {}
        for item in items or []:
            key, size = safe_name(item["key"], "result"), float(item["size"])
            if not os.path.exists(self.path("results", key + ".json")):
                raise ValueError(f"no saved result named {key!r}")
            if not math.isfinite(size) or not 0 < size <= 1000:
                raise ValueError("sizes must be above 0 and at most 1,000")
            sizes[key] = size
        if not sizes:
            raise ValueError("the portfolio is empty")
        return sizes

    def save_portfolio(self, name: str, items, note: str = "") -> None:
        name, sizes, note = safe_name(name), self.check_items(items), str(note or "")
        if len(note) > 5000:
            raise ValueError("notes can have up to 5,000 characters")
        kept = [p for p in self.portfolios() if p["name"] != name]
        self._write_json(kept + [{"name": name, "items": [{"key": k, "size": s} for k, s in sizes.items()], **({"note": note} if note else {})}], "portfolios.json")

    def delete_portfolio(self, name: str) -> None:
        self._write_json([p for p in self.portfolios() if p["name"] != name], "portfolios.json")

    def book(self, items, start: str | None = None, end: str | None = None) -> tuple[dict, dict]:
        """({key: daily frame}, {key: size}) on one window, ready for portfolio.combine and book_days."""
        sizes, frames = self.check_items(items), {}
        for key in sizes:
            d = self.daily(key)
            if start:
                d = d[d.index >= dt.date.fromisoformat(start)]
            if end:
                d = d[d.index <= dt.date.fromisoformat(end)]
            frames[key] = d
        return frames, sizes

    # rule sets
    def rules(self) -> dict:
        out = dict(firms.RULES)
        for f in self._files("rules", ".json"):
            try:
                out[f[:-5]] = account.RuleSet.load(self.path("rules", f))
            except (ValueError, TypeError):                  # edited by hand into something invalid: leave it out
                continue
        return out

    def add_rules(self, raw: dict) -> str:
        rules = account.RuleSet.from_dict(raw)
        name = safe_name(rules.name, "rule set name")
        if name in firms.RULES:
            raise ValueError(f"{name} is the name of an included account; use another name")
        with open(self._new("rules", name + ".json"), "w", encoding="utf-8") as f:
            f.write(rules.to_json())
        return name

    # a line to compare a portfolio to
    def add_benchmark(self, dataset: str) -> str:
        """The daily result of holding one contract of a bar table, saved as a result with the role "benchmark". The price gap
        between two contracts on a roll day is left out."""
        if dataset not in self.datasets():
            raise ValueError(f"no bar table named {dataset!r} in the workspace")
        bars = data.load(self.datasets()[dataset])
        symbol = str(bars["symbol"].iat[0])
        inst = self.instrument_for(symbol, {})
        if inst is None:
            raise ValueError(f"the point value of {symbol} is not known")
        by_day = bars.groupby("session", sort=True)
        close, first, contract = by_day["close"].last(), by_day["open"].first(), by_day["contract"].last()
        start = close.shift().where(contract == contract.shift(), first)
        day = lambda p: (p - start) * inst.point_value          # noqa: E731
        frame = pd.DataFrame({"net": day(close), "low": day(by_day["low"].min()).clip(upper=0), "high": day(by_day["high"].max()).clip(lower=0)})
        return self.add_result(f"Holding 1 {symbol}", frame, {"kind": "import", "source": dataset, "role": "benchmark", "trades": 1, "intraday": True})

    # pages of your own
    def pages(self) -> list[dict]:
        """Folders of pages/ that hold an index.html. The title is the one in that file."""
        folder, out = self.path("pages"), []
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            page = os.path.join(folder, f, "index.html")
            if _PAGE.fullmatch(f) and os.path.isfile(page):
                with open(page, encoding="utf-8") as h:
                    title = re.search(r"<title>([^<]{1,40})</title>", h.read(4000))
                out.append({"id": f, "title": html.unescape(title.group(1)).strip() if title else f})
        return out

    def page_file(self, page: str, name: str) -> str:
        if not _PAGE.fullmatch(page) or not _FILE.fullmatch(name) or not os.path.isfile(self.path("pages", page, name)):
            raise ValueError("not found")
        return self.path("pages", page, name)

    def page_call(self, page: str, call: str, args: dict):
        """Runs answer(workspace, call, args) in the page's own page.py. The file is loaded again when it changes."""
        path = self.path("pages", page, "page.py")
        if not _PAGE.fullmatch(page) or not os.path.isfile(path):
            raise ValueError(f"the page {page!r} has no page.py")
        stamp = os.path.getmtime(path)
        if self._pages.get(page, (None,))[0] != stamp:
            module = types.ModuleType("fwb_page_" + page.replace("-", "_"))
            module.__file__ = path
            with open(path, encoding="utf-8") as f:
                exec(compile(f.read(), path, "exec"), module.__dict__)
            self._pages[page] = (stamp, module)
        return self._pages[page][1].answer(self, call, args)

    # removing: files are moved, never deleted
    def remove(self, kind: str, key: str) -> str:
        """Moves the files of one item to removed/ and returns the folder they are in."""
        key = safe_name(key)
        names = {"data": ("data", [key]), "strategies": ("strategies", [key]), "rules": ("rules", [key + ".json"]),
                 "results": ("results", [key + ".json", key + ".daily.csv", key + ".trades.csv", key + ".path"])}
        if kind not in names:
            raise ValueError(f"unknown kind {kind!r}")
        if kind == "results":
            used = [p["name"] for p in self.portfolios() if any(i["key"] == key for i in p["items"])]
            if used:
                raise ValueError(f"{key} is used by the portfolio {used[0]!r}; delete that portfolio or save it without this result first")
        sub, files = names[kind]
        present = [f for f in files if os.path.exists(self.path(sub, f))]
        if not present:
            raise ValueError(f"{key} is not in the workspace")
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        os.makedirs(self.path("removed", stamp), exist_ok=True)
        for f in present:
            shutil.move(self.path(sub, f), self.path("removed", stamp, f))
        return self.path("removed", stamp)


def book_days(frames: dict, sizes: dict, paths: dict | None = None) -> pd.DataFrame:
    """net, low and high per day of several results held together, for the account simulator. Each day's low is the sum
    of the components' lows, as if they all reached their worst point at the same moment. The true low is never below
    that, so intraday limits are tested on the cautious side. With paths ({key: day_paths}) the components are added minute
    by minute instead. The high is always the sum, which is the cautious side for a limit that follows the highest balance."""
    total = None
    for key, d in frames.items():
        d = d[["net", "low", "high"]] * sizes[key]
        total = d if total is None else total.add(d, fill_value=0.0)
    total = total.sort_index()
    if paths and any(paths.values()):
        low = account.combined_low([(sizes[k], frames[k], paths.get(k)) for k in frames], total.index)
        total["low"] = np.minimum(np.maximum(low, total["low"]), np.minimum(total["net"], 0.0))
    return total
