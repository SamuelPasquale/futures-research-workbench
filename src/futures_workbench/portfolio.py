"""Portfolios: several strategies on one account, judged together.

A strategy that looks fine alone can be useless in a book (it loses on the same days as the others) and a mediocre one
can be valuable (it does not). The unit that matters is the account's daily P&L, so that is what this module builds.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import data as _data
from . import engine, stats


def _money(series: pd.Series) -> pd.Series:
    """Numbers from text such as $1,234.50, (50.00) or -50."""
    if series.dtype.kind in "fi":
        return series.astype(float)
    text = series.astype(str).str.strip()
    negative = text.str.startswith("(") | text.str.startswith("-")
    digits = text.map(lambda s: re.sub(r"[^0-9.]", "", s) or "0").astype(float)
    return digits.where(~negative, -digits)


def load_trades(path: str, tz: str = "UTC") -> pd.Series:
    """Daily P&L from a trade list made elsewhere, so a strategy backtested in another tool can join a portfolio.

    Reads a NinjaTrader Strategy Analyzer export (Trades tab > right click > Export: columns "Exit time", "Profit") or
    any CSV with an exit time column (exit_time, exit time, exit_ts, close time, time) and a P&L column (net, pnl,
    profit, profit/loss). tz is the time zone of the times when they carry no offset. Returns net P&L per session."""
    raw = _data.read_table(path, sep=None, engine="python")
    lower = {str(c).strip().lower(): c for c in raw.columns}
    tcol = next((lower[k] for k in ("exit_ts", "exit_time", "exit time", "close time", "time") if k in lower), None)
    pcol = next((lower[k] for k in ("net", "pnl", "profit", "profit/loss", "net profit") if k in lower), None)
    if tcol is None or pcol is None:
        raise ValueError(f"{os.path.basename(path)}: need an exit time column and a profit column; found {list(raw.columns)}")
    t = pd.to_datetime(raw[tcol])
    t = t.dt.tz_convert("UTC") if t.dt.tz is not None else t.dt.tz_localize(tz, ambiguous=True, nonexistent="shift_forward").dt.tz_convert("UTC")
    daily = _money(raw[pcol]).groupby(_data.session_date(t).to_numpy()).sum()
    daily.index.name, daily.name = "session", "net"
    return daily


@dataclass
class Portfolio:
    daily: pd.DataFrame      # one column per component, already multiplied by its size; index = session
    sizes: dict

    @property
    def total(self) -> pd.Series:
        return self.daily.sum(axis=1).rename("net")

    def correlation(self) -> pd.DataFrame:
        """Correlation of the components' daily P&L, on the days at least one of them traded."""
        active = self.daily[(self.daily != 0).any(axis=1)]
        return active.corr().fillna(0.0)

    def components(self) -> pd.DataFrame:
        """Per component: its own figures, its share of the book's profit, and how it moves with the rest of the book."""
        total, rows = self.total, []
        for name in self.daily.columns:
            d = self.daily[name]
            rest = total - d
            both = (d != 0) | (rest != 0)
            corr = float(np.corrcoef(d[both], rest[both])[0, 1]) if len(self.daily.columns) > 1 and d[both].std() > 0 and rest[both].std() > 0 else 0.0
            worst = total.nsmallest(max(1, len(total) // 20)).index           # the book's worst 5% of days
            rows.append({"component": name, "size": self.sizes[name], "net": float(d.sum()), "sharpe": stats.sharpe(d) * np.sqrt(252),
                         "max_drawdown": max_drawdown(d), "share_of_net": float(d.sum() / total.sum()) if total.sum() else float("nan"),
                         "corr_to_rest": corr, "net_on_worst_days": float(d.loc[worst].sum()),
                         "book_sharpe_without": stats.sharpe(rest) * np.sqrt(252) if len(self.daily.columns) > 1 else float("nan")})
        return pd.DataFrame(rows)

    def summary(self) -> dict:
        total = self.total
        alone = sum(max_drawdown(self.daily[c]) for c in self.daily.columns)
        dd = max_drawdown(total)
        return {"components": len(self.daily.columns), "sessions": int(len(total)), "net": float(total.sum()),
                "sharpe": stats.sharpe(total) * np.sqrt(252), "max_drawdown": dd, "worst_day": float(total.min()), "best_day": float(total.max()),
                "sum_of_component_drawdowns": alone, "drawdown_diversification": float(alone / dd) if dd > 0 else float("nan"),
                "losing_days": float((total < 0).mean()), "mean_pairwise_correlation": _mean_offdiag(self.correlation())}


def _mean_offdiag(c: pd.DataFrame) -> float:
    n = len(c)
    return float((c.to_numpy().sum() - n) / (n * (n - 1))) if n > 1 else float("nan")


def max_drawdown(daily: pd.Series) -> float:
    equity = daily.cumsum()
    return float((equity.cummax().clip(lower=0) - equity).max()) if len(daily) else 0.0


def combine(components: dict, sizes: dict | None = None) -> Portfolio:
    """components: name -> an engine Result or a daily P&L Series (index = session date). sizes: name -> multiplier
    (default 1), for example contracts per signal. Days a component did not trade count as zero."""
    if not components:
        raise ValueError("no components")
    unknown = set(sizes or {}) - set(components)
    if unknown:
        raise ValueError(f"sizes given for unknown components {sorted(unknown)}")
    sizes = {name: float((sizes or {}).get(name, 1.0)) for name in components}
    cols = {}
    for name, c in components.items():
        d = c.daily if isinstance(c, engine.Result) else c
        cols[name] = d.astype(float) * sizes[name]
    daily = pd.concat(cols, axis=1).fillna(0.0).sort_index()
    daily.index.name = "session"
    return Portfolio(daily, sizes)
