"""Strategies. A strategy is any object with a `name`, a `params` dict and an `orders(bars)` method that returns an order
table (see engine.make_orders). It must be causal: an order on bar b may use bars 0..b only. `check_causal` tests that.

`examples` has three textbook strategies that show the interface. `shared` has four strategies based on
published trading research. None can make money on the synthetic data, which has no edge.
"""
from __future__ import annotations

from typing import Protocol

import numpy as np
import pandas as pd

from .. import data as _data
from .. import engine as _engine


class Strategy(Protocol):
    name: str
    params: dict

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame: ...


def et_minute(bars: pd.DataFrame) -> np.ndarray:
    """Minute of the day in US Eastern time of each bar start (09:30 = 570)."""
    local = bars["ts"].dt.tz_convert("America/New_York")
    return (local.dt.hour * 60 + local.dt.minute).to_numpy()


def signal_prices(bars: pd.DataFrame) -> pd.DataFrame:
    """Difference back-adjusted copy of a front-contract series, for indicators that look across a roll. Its
    `adjustment` column converts a level back to a traded price: traded = adjusted - adjustment."""
    return _data.back_adjust(bars, method="difference")


def run(strategy: Strategy, bars: pd.DataFrame, instrument: _engine.Instrument | None = None,
        costs: _engine.CostModel = _engine.CostModel(), flat_time: str | None = "16:55") -> _engine.Result:
    """Backtests a strategy on a front-contract bar table."""
    bars = bars.reset_index(drop=True)
    if instrument is None:
        symbol = str(bars["symbol"].iat[0])
        if symbol not in _engine.INSTRUMENTS:
            raise ValueError(f"no built-in contract specification for {symbol!r}; pass instrument=Instrument(symbol, tick, point_value)")
        instrument = _engine.INSTRUMENTS[symbol]
    result = _engine.simulate(bars, strategy.orders(bars), instrument, costs, flat_time)
    result.meta.update({"strategy": strategy.name, "params": dict(strategy.params)})
    doc = (type(strategy).__doc__ or "").strip()
    if doc and not doc.startswith(type(strategy).__name__ + "("):                 # a dataclass without a docstring gets its signature as one
        about = " ".join(doc.split("\n\n")[0].split())
        result.meta["about"] = about if about.endswith(".") else about + "."
    if isinstance(getattr(strategy, "title", None), str):
        result.meta["title"] = strategy.title
    return result


def check_causal(strategy: Strategy, bars: pd.DataFrame, cuts: int = 12) -> list[str]:
    """Lookahead test. Picks orders the strategy placed, hides every bar after each order's signal bar, and asks the
    strategy again: the order, and every earlier one, must come out identical. An order that changes or disappears was
    using data it could not have had. Returns the differences found (empty = passed).
    Passing does not prove a strategy is causal (only `cuts` orders are tried); failing proves it is not."""
    bars = bars.reset_index(drop=True)
    full = _engine.make_orders(strategy.orders(bars))
    if full.empty:
        return []
    signal_bars = np.unique(full["bar"].to_numpy())
    picks = np.unique(signal_bars[(np.linspace(0.3, 0.98, cuts) * (len(signal_bars) - 1)).astype(int)])
    problems = []
    for b in picks:
        cut = int(b) + 1                                           # the strategy sees bars 0..b
        part = _engine.make_orders(strategy.orders(bars.iloc[:cut].copy()))
        want = full[full["bar"] < cut].reset_index(drop=True)
        got = part[part["bar"] < cut].reset_index(drop=True)
        if len(want) != len(got):
            problems.append(f"with bars after {b} hidden the strategy places {len(got)} orders up to there; with them visible, {len(want)}")
            continue
        later = want["exit_bar"] >= cut                            # an exit signal still in the future must not be known yet
        want.loc[later, "exit_bar"] = -1
        for col in _engine.ORDER_COLUMNS:
            x, y = want[col], got[col]
            same = np.isclose(x, y, rtol=0, atol=1e-9, equal_nan=True) if x.dtype.kind == "f" else (x == y).to_numpy()
            if not np.all(same):
                i = int(np.flatnonzero(~np.asarray(same))[0])
                problems.append(f"with bars after {b} hidden, the order on bar {int(want['bar'].iat[i])} has {col} = {y.iat[i]}; with them visible, {x.iat[i]}")
                break
    return problems
