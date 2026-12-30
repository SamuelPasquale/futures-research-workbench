"""Three textbook strategies that show the interface. They are examples, not recommendations: none is claimed to be
profitable, and each is here because it exercises a different part of the engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .. import engine
from . import et_minute, signal_prices

RTH_OPEN, RTH_CLOSE = 9 * 60 + 30, 16 * 60


def _tick(bars: pd.DataFrame, tick: float | None) -> float:
    if tick:
        return tick
    symbol = str(bars["symbol"].iat[0])
    if symbol not in engine.INSTRUMENTS:
        raise ValueError(f"no built-in tick size for {symbol!r}; pass tick=")
    return engine.INSTRUMENTS[symbol].tick


def _hhmm(text: str) -> int:
    hh, mm = text.split(":")
    return int(hh) * 60 + int(mm)


@dataclass
class OpeningRangeBreakout:
    """Opening range breakout: a stop entry above and below the first minutes of the cash session, one of them at most.

    Uses: stop entries, an OCO pair, absolute stop and target prices, order expiry."""
    range_minutes: int = 15
    entry_until: str = "11:00"
    target_r: float = 1.5            # target distance as a multiple of the range height; 0 = no target
    min_range_ticks: int = 8
    tick: float | None = None
    name: str = "orb"
    title = "Opening range breakout"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick, minute = _tick(bars, self.tick), et_minute(bars)
        in_range = (minute >= RTH_OPEN) & (minute < RTH_OPEN + self.range_minutes)
        r = bars[in_range].assign(pos=np.flatnonzero(in_range))
        g = r.groupby("session").agg(hi=("high", "max"), lo=("low", "min"), n=("pos", "size"), last=("pos", "max"), contracts=("contract", "nunique"))
        g = g[(g["n"] == self.range_minutes) & (g["contracts"] == 1)]            # a complete opening range only
        valid = _hhmm(self.entry_until) - (RTH_OPEN + self.range_minutes)
        rows = []
        for k, s in enumerate(g.itertuples()):
            height = s.hi - s.lo
            if height < self.min_range_ticks * tick or valid < 1:
                continue
            up, down = s.hi + tick, s.lo - tick
            common = {"bar": int(s.last), "type": "stop", "valid_bars": valid, "oco": k}
            rows.append({**common, "side": 1, "price": up, "stop": s.lo, "target": up + self.target_r * height if self.target_r else np.nan, "tag": "long"})
            rows.append({**common, "side": -1, "price": down, "stop": s.hi, "target": down - self.target_r * height if self.target_r else np.nan, "tag": "short"})
        return engine.make_orders(rows)


@dataclass
class MovingAverageCross:
    """Moving-average crossover on 1-minute closes, traded in the cash session only.

    Uses: market entries, stops and targets in ticks, back-adjusted prices for an indicator that spans sessions."""
    fast: int = 30
    slow: int = 120
    stop_ticks: int = 40
    target_ticks: int = 80
    entry_from: str = "09:45"
    entry_until: str = "15:00"
    name: str = "sma_cross"
    title = "Moving average crossover"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        if self.fast >= self.slow:
            raise ValueError("fast must be shorter than slow")
        close = signal_prices(bars)["close"]
        diff = (close.rolling(self.fast).mean() - close.rolling(self.slow).mean()).to_numpy()
        prev = np.concatenate(([np.nan], diff[:-1]))
        minute = et_minute(bars)
        window = (minute >= _hhmm(self.entry_from)) & (minute < _hhmm(self.entry_until))
        up, down = window & (diff > 0) & (prev <= 0), window & (diff < 0) & (prev >= 0)
        pos = np.flatnonzero(up | down)
        return engine.make_orders({"bar": pos, "side": np.where(up[pos], 1, -1), "stop_ticks": float(self.stop_ticks),
                                   "target_ticks": float(self.target_ticks), "tag": np.where(up[pos], "long", "short")})


@dataclass
class DonchianBreakout:
    """Daily channel breakout: enter when the cash session trades beyond the highest high or lowest low of the previous
    sessions, with a stop sized from their average range, flat by the close.

    Uses: levels carried across sessions and rolls (adjusted levels converted back to traded prices), volatility-sized stops."""
    lookback: int = 20
    stop_range_mult: float = 0.5
    entry_until: str = "15:00"
    tick: float | None = None
    name: str = "donchian"
    title = "Donchian channel breakout"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick, minute = _tick(bars, self.tick), et_minute(bars)
        adj = signal_prices(bars)
        rth = (minute >= RTH_OPEN) & (minute < RTH_CLOSE)
        day = adj[rth].groupby("session").agg(hi=("high", "max"), lo=("low", "min"))
        chan_hi = day["hi"].rolling(self.lookback).max().to_numpy()
        chan_lo = day["lo"].rolling(self.lookback).min().to_numpy()
        avg_range = (day["hi"] - day["lo"]).rolling(self.lookback).mean().to_numpy()
        day_sessions = np.array(day.index)
        before = minute < RTH_OPEN
        pre = pd.DataFrame({"session": bars["session"].to_numpy()[before], "pos": np.flatnonzero(before)}).groupby("session")["pos"].max()
        valid = _hhmm(self.entry_until) - RTH_OPEN
        rows = []
        for k, (session, b) in enumerate(pre.items()):
            j = int(np.searchsorted(day_sessions, session))        # day rows [0, j) are earlier sessions: the only ones used
            if j < self.lookback or minute[b] != RTH_OPEN - 1 or valid < 1:
                continue
            shift = adj["adjustment"].iat[b]                       # traded price = adjusted level - adjustment
            up = np.ceil((chan_hi[j - 1] - shift) / tick) * tick + tick
            down = np.floor((chan_lo[j - 1] - shift) / tick) * tick - tick
            stop_ticks = max(4.0, round(self.stop_range_mult * avg_range[j - 1] / tick))
            common = {"bar": int(b), "type": "stop", "valid_bars": valid + 1, "oco": k, "stop_ticks": stop_ticks}
            rows.append({**common, "side": 1, "price": up, "tag": "long"})
            rows.append({**common, "side": -1, "price": down, "tag": "short"})
        return engine.make_orders(rows)


REGISTRY = {"orb": OpeningRangeBreakout, "sma_cross": MovingAverageCross, "donchian": DonchianBreakout}
