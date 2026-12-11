"""Research discipline: a ledger that counts every backtest, a sealed holdout, and a report card that uses the count.

The usual way a backtest lies is not a bug. It is that twenty variants were tried and the best one was kept. The fix is
bookkeeping: every run goes into an append-only ledger, the number of runs goes into the statistics, and the last part
of the data stays out of reach until a strategy is frozen.

    study = Study("study.jsonl", holdout_start="2024-01-01")
    result = study.run(strategy, bars)                # sees only data before 2024; recorded
    table = study.sweep(OpeningRangeBreakout, {"range_minutes": [5, 15, 30], "target_r": [1, 2]}, bars)
    card = study.report(result)                       # deflated by every trial recorded for that strategy family
    study.preregister("orb", "the 15-minute range with a 1.5 R target", criteria="holdout Sharpe above 0.5")
    final = study.open_holdout(strategy, bars)        # recorded; a second look is counted and shown
"""
from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import json
import os

import numpy as np
import pandas as pd

from . import engine, stats, strategies


# -------------------------------------------------------------------------------------------------------- ledger
class Ledger:
    """Append-only JSON-lines file. Each entry carries the hash of the one before it, so an entry that is edited or
    removed afterwards breaks the chain and verify() says where. It protects against self-deception and accidents,
    not against someone who rewrites the whole file."""

    def __init__(self, path: str):
        self.path = path

    def entries(self) -> list[dict]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    @staticmethod
    def _hash(entry: dict) -> str:
        body = {k: v for k, v in entry.items() if k != "hash"}
        return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def record(self, kind: str, payload: dict) -> dict:
        prior = self.entries()
        entry = {"seq": len(prior) + 1, "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind,
                 "prev": prior[-1]["hash"] if prior else "", **payload}
        entry["hash"] = self._hash(entry)
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def verify(self) -> list[str]:
        problems, prev = [], ""
        for i, e in enumerate(self.entries(), 1):
            if e.get("seq") != i:
                problems.append(f"entry {i}: sequence number is {e.get('seq')} (an entry was removed or reordered)")
            if e.get("prev") != prev:
                problems.append(f"entry {i}: does not follow the entry before it")
            if e.get("hash") != self._hash(e):
                problems.append(f"entry {i}: content was changed after it was written")
            prev = e.get("hash", "")
        return problems

    def of(self, kind: str, family: str | None = None) -> list[dict]:
        return [e for e in self.entries() if e["kind"] == kind and (family is None or e.get("family") == family)]


def fingerprint(bars: pd.DataFrame) -> str:
    """Short identifier of a bar table's content, so a ledger entry says which data a result came from."""
    h = hashlib.sha256()
    h.update(bars["ts"].astype("int64").to_numpy().tobytes())
    for c in ("open", "high", "low", "close"):
        h.update(np.ascontiguousarray(bars[c].to_numpy("float64")).tobytes())
    return h.hexdigest()[:16]


def _plain(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


# --------------------------------------------------------------------------------------------------------- study
class Study:
    def __init__(self, ledger_path: str, holdout_start: str | dt.date | None = None,
                 costs: engine.CostModel = engine.CostModel(), flat_time: str | None = "16:55"):
        self.ledger = Ledger(ledger_path)
        self.holdout_start = pd.Timestamp(holdout_start).date() if holdout_start is not None else None
        self.costs, self.flat_time = costs, flat_time

    # the two windows
    def research_bars(self, bars: pd.DataFrame) -> pd.DataFrame:
        if self.holdout_start is None:
            return bars.reset_index(drop=True)
        return bars[bars["session"] < self.holdout_start].reset_index(drop=True)

    def _holdout_bars(self, bars: pd.DataFrame) -> pd.DataFrame:
        if self.holdout_start is None:
            raise ValueError("this study has no holdout_start")
        return bars[bars["session"] >= self.holdout_start].reset_index(drop=True)

    def _trial(self, kind, strategy, family, bars, result, extra=None) -> dict:
        m = result.metrics()
        daily = result.daily.to_numpy()
        payload = {"family": family or strategy.name, "strategy": strategy.name, "params": {k: _plain(v) for k, v in strategy.params.items()},
                   "data": fingerprint(bars), "first_session": str(bars["session"].iat[0]), "last_session": str(bars["session"].iat[-1]),
                   "costs": [self.costs.commission_per_side, self.costs.market_slip_ticks, self.costs.stop_slip_ticks, self.costs.limit_through_ticks],
                   "trades": m["trades"], "net": round(m["net"], 2), "sharpe_daily": round(stats.sharpe(daily), 6), "sessions": int(len(daily))}
        payload.update(extra or {})
        return self.ledger.record(kind, payload)

    def run(self, strategy, bars: pd.DataFrame, family: str | None = None) -> engine.Result:
        """Backtests on the research window (everything before the holdout) and records the run as a trial."""
        rb = self.research_bars(bars)
        if rb.empty:
            raise ValueError("no bars before the holdout")
        result = strategies.run(strategy, rb, costs=self.costs, flat_time=self.flat_time)
        entry = self._trial("trial", strategy, family, rb, result)
        result.meta.update({"family": entry["family"], "ledger_seq": entry["seq"], "window": "research"})
        return result

    def sweep(self, factory, grid: dict, bars: pd.DataFrame, family: str | None = None) -> "Sweep":
        """Runs every combination of the grid. Each one is a trial in the ledger."""
        names = list(grid)
        rows, dailies = [], []
        for values in itertools.product(*(grid[n] for n in names)):
            strat = factory(**dict(zip(names, values)))
            r = self.run(strat, bars, family)
            m = r.metrics()
            rows.append({**dict(zip(names, values)), "trades": m["trades"], "net": m["net"], "sharpe": m.get("sharpe", 0.0),
                         "profit_factor": m.get("profit_factor", float("nan")), "max_drawdown": m.get("max_drawdown", 0.0), "ledger_seq": r.meta["ledger_seq"]})
            dailies.append(r.daily.rename(len(dailies)))
        table = pd.DataFrame(rows)
        return Sweep(table, pd.concat(dailies, axis=1), family or factory().name)

    def n_trials(self, family: str) -> int:
        return len(self.ledger.of("trial", family))

    def report(self, result: engine.Result, family: str | None = None) -> dict:
        """Report card for one result, judged against every trial the ledger holds for its family."""
        family = family or result.meta.get("family") or result.meta.get("strategy")
        daily = result.daily.to_numpy(float)
        trials = self.ledger.of("trial", family)
        sr, n = stats.sharpe(daily), len(daily)
        g3, g4 = stats.moments(daily)
        srs = np.array([t["sharpe_daily"] for t in trials], float)
        n_trials = max(1, len(trials))
        var_sr = float(srs.var(ddof=1)) if len(srs) > 1 else 0.0
        card = {"family": family, "strategy": result.meta.get("strategy"), "params": result.meta.get("params"), "window": result.meta.get("window", "unrecorded"),
                "sessions": n, "trades": int(len(result.trades)), "net": float(result.daily.sum()), "sharpe_annual": sr * np.sqrt(252),
                "n_trials": n_trials, "psr": stats.probabilistic_sharpe(sr, n, g3, g4) if n > 2 and daily.std() > 0 else None,
                "dsr": None, "luck_sharpe_annual": None, "newey_west_t": stats.newey_west_t(daily)["t"],
                "sign_flip_p": stats.sign_flip_pvalue(daily), "min_track_record_days": stats.min_track_record(sr, g3, g4),
                "min_backtest_years": stats.min_backtest_years(n_trials, sr * np.sqrt(252)), "years": n / 252.0, "flags": []}
        if card["psr"] is not None:
            d = stats.deflated_sharpe(sr, n, n_trials, var_sr, g3, g4)
            card["dsr"], card["luck_sharpe_annual"] = d["dsr"], d["sr0"] * np.sqrt(252)
        if "ledger_seq" not in result.meta:
            card["flags"].append("this result is not in the ledger: run it through Study.run so it is counted")
        if card["trades"] < 100:
            card["flags"].append(f"only {card['trades']} trades: every figure here is fragile")
        if card["min_backtest_years"] and card["years"] < card["min_backtest_years"]:
            card["flags"].append(f"{card['years']:.1f} years of data, but the best of {n_trials} unskilled trials is expected to show this Sharpe within {card['min_backtest_years']:.1f} years")
        if card["dsr"] is not None and card["dsr"] < 0.95:
            card["flags"].append(f"deflated Sharpe {card['dsr']:.2f} is below 0.95: not distinguishable from the best of {n_trials} lucky tries")
        opened = self.ledger.of("holdout", family)
        if opened:
            card["flags"].append(f"the holdout has been opened {len(opened)} time(s) for this family")
        broken = self.ledger.verify()
        if broken:
            card["flags"].append(f"the ledger fails verification ({broken[0]})")
        return card

    def preregister(self, family: str, hypothesis: str, criteria: str = "", params: dict | None = None) -> dict:
        """Writes down, before the holdout is opened, what is being tested and what would count as passing."""
        return self.ledger.record("preregistration", {"family": family, "hypothesis": hypothesis, "criteria": criteria,
                                                      "params": {k: _plain(v) for k, v in (params or {}).items()}})

    def open_holdout(self, strategy, bars: pd.DataFrame, family: str | None = None, note: str = "") -> engine.Result:
        """Runs the frozen strategy on the holdout window. Each call is recorded and never forgotten: the first look is
        a test, every later look is one more trial on data that has already been seen."""
        family = family or strategy.name
        hb = self._holdout_bars(bars)
        if hb.empty:
            raise ValueError("no bars in the holdout window")
        prior = self.ledger.of("holdout", family)
        registered = self.ledger.of("preregistration", family)
        result = strategies.run(strategy, hb, costs=self.costs, flat_time=self.flat_time)
        entry = self._trial("holdout", strategy, family, hb, result, {"look": len(prior) + 1, "preregistered": bool(registered), "note": note,
                                                                      "research_trials": self.n_trials(family)})
        result.meta.update({"family": family, "ledger_seq": entry["seq"], "window": "holdout", "look": entry["look"], "preregistered": entry["preregistered"]})
        return result


class Sweep:
    def __init__(self, table: pd.DataFrame, daily: pd.DataFrame, family: str):
        self.table, self.daily, self.family = table, daily, family

    def best(self) -> int:
        return int(self.table["sharpe"].idxmax())

    def best_params(self) -> dict:
        """The grid values of the highest-Sharpe row, with their original types."""
        skip = {"trades", "net", "sharpe", "profit_factor", "max_drawdown", "ledger_seq"}
        i = self.best()
        return {c: _plain(self.table[c].iat[i]) for c in self.table.columns if c not in skip}

    def pbo(self, n_splits: int = 10) -> dict:
        return stats.pbo_cscv(self.daily.to_numpy(float), n_splits)


def card_text(card: dict) -> str:
    """The report card as plain text."""
    def f(value, fmt):
        return "n/a" if value is None else fmt.format(value)
    lines = [f"{card['strategy']} {card['params']}  [{card['window']} window]",
             f"  sessions {card['sessions']:,}   trades {card['trades']:,}   net {card['net']:,.2f}",
             f"  Sharpe (annual)                 {card['sharpe_annual']:.2f}",
             f"  trials recorded for '{card['family']}'      {card['n_trials']}",
             f"  Sharpe expected from luck alone {f(card['luck_sharpe_annual'], '{:.2f}')}",
             f"  probabilistic Sharpe (vs 0)     {f(card['psr'], '{:.3f}')}",
             f"  deflated Sharpe                 {f(card['dsr'], '{:.3f}')}",
             f"  Newey-West t                    {f(card['newey_west_t'], '{:.2f}')}",
             f"  sign-flip p-value               {card['sign_flip_p']:.3f}",
             f"  track record needed (days)      {f(card['min_track_record_days'], '{:,.0f}')}"]
    lines += [f"  ! {flag}" for flag in card["flags"]] or ["  no flags"]
    return "\n".join(lines)
