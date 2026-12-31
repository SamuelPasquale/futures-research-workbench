"""Strategies based on published trading research. The rules and code are complete, so they can be run on your
own market data. Test them on that data before relying on them.

All of them were written for NQ and MNQ on 1-minute bars, hold nothing overnight and skip US holidays and early closes. The
synthetic data included with the workbench contains no edge, so results on it say nothing about any of them."""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .. import engine
from . import et_minute, examples
from .examples import RTH_CLOSE, RTH_OPEN, _hhmm, _tick


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def short_day(day: dt.date) -> bool:
    """True on US market holidays and scheduled early closes, from calendar rules alone. Good Friday and unscheduled
    closures are not included."""
    y = day.year
    memorial = dt.date(y, 5, 31) - dt.timedelta(days=dt.date(y, 5, 31).weekday())
    thanksgiving = _nth_weekday(y, 11, 3, 4)
    days = {_nth_weekday(y, 1, 0, 3), _nth_weekday(y, 2, 0, 3), memorial, _nth_weekday(y, 9, 0, 1),
            thanksgiving, thanksgiving + dt.timedelta(days=1), dt.date(y, 12, 24), dt.date(y, 7, 3)}
    for month, date in [(1, 1), (7, 4), (12, 25)] + ([(6, 19)] if y >= 2022 else []):
        holiday = dt.date(y, month, date)
        shift = {5: -1, 6: 1}.get(holiday.weekday(), 0)              # Saturday is observed on Friday, Sunday on Monday
        days.add(holiday + dt.timedelta(days=0 if (month, holiday.weekday()) == (1, 5) else shift))
    return day in days


def _sessions(bars: pd.DataFrame) -> list[tuple[dt.date, int, int]]:
    """(session date, first row, row after the last) for each session in the table."""
    code = pd.factorize(bars["session"])[0]
    starts = np.flatnonzero(np.r_[True, np.diff(code) != 0])
    ends = np.r_[starts[1:], len(bars)]
    return [(pd.Timestamp(bars["session"].iat[a]).date(), int(a), int(b)) for a, b in zip(starts, ends)]


@dataclass
class Raschke8020:
    """Follows a day with a large move in one direction. Opens a trade the next morning if the price passes that day's high or low and then reverses.

    My variant of the 80-20 setup from Street Smarts by Linda Raschke and Laurence Connors (1995).

    Rules for a long (the short is the mirror image):
      * The prior session (18:00 to 17:00 ET) opened in the top `edge` of its range, closed in the bottom `edge`, and its
        range was at least `min_range_atr` times the average true range of the sessions before it.
      * Between 09:30 and `entry_until` ET, price trades below the prior session's low and a 1-minute bar then closes back
        above it. Buy the next bar's open. One trade a day at most.
      * The stop is `stop_atr` times ATR, the target is `target_r` times the stop distance, and the exit is at `flat_at`."""
    edge: float = 0.20
    min_range_atr: float = 1.0
    stop_atr: float = 0.5
    target_r: float = 1.5            # 0 = no target
    atr_days: int = 20
    entry_until: str = "13:00"
    flat_at: str = "15:55"
    tick: float | None = None
    name: str = "raschke_80_20"
    title = "Raschke 80-20"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick, minute = _tick(bars, self.tick), et_minute(bars)
        o, h, l, c = (bars[x].to_numpy("float64") for x in ("open", "high", "low", "close"))
        contract = bars["contract"].to_numpy()
        last, flat = _hhmm(self.entry_until), _hhmm(self.flat_at)
        rows, true_range, prev = [], [], None
        for day, a, b in _sessions(bars):
            if prev is not None and len(true_range) > 10 and contract[a] == prev["contract"] and not short_day(day):
                side = self._setup(prev, np.mean(true_range[-self.atr_days - 1:-1]))
                if side:
                    level = prev["low"] if side > 0 else prev["high"]
                    pos = a + np.flatnonzero((minute[a:b] >= RTH_OPEN) & (minute[a:b] < last))
                    beyond = np.logical_or.accumulate(l[pos] < level if side > 0 else h[pos] > level)
                    back = c[pos] > level if side > 0 else c[pos] < level
                    hit = np.flatnonzero(beyond & back)
                    if len(hit):
                        i = int(pos[hit[0]])
                        stop_ticks = self.stop_atr * np.mean(true_range[-self.atr_days:]) / tick
                        rows.append({"bar": i, "side": side, "stop_ticks": stop_ticks, "max_bars": flat - int(minute[i]) - 1,
                                     "target_ticks": self.target_r * stop_ticks if self.target_r else np.nan, "tag": "long" if side > 0 else "short"})
            today = {"open": o[a], "high": h[a:b].max(), "low": l[a:b].min(), "close": c[b - 1], "contract": contract[a]}
            same = prev is not None and prev["contract"] == today["contract"]          # no roll gap in the true range
            true_range.append(max(today["high"], prev["close"]) - min(today["low"], prev["close"]) if same else today["high"] - today["low"])
            prev = today
        return engine.make_orders(rows)

    def _setup(self, prev: dict, atr_before: float) -> int:
        size = prev["high"] - prev["low"]
        if size <= 0 or size < self.min_range_atr * atr_before:
            return 0
        opened, closed = (prev["open"] - prev["low"]) / size, (prev["close"] - prev["low"]) / size
        if opened >= 1 - self.edge and closed <= self.edge:
            return 1
        return -1 if opened <= self.edge and closed >= 1 - self.edge else 0


def _regular_days(bars: pd.DataFrame, minute: np.ndarray) -> list[tuple[dt.date, np.ndarray]]:
    """(session date, rows from 09:30 to 16:00 ET) for each session that opens at 09:30 and is not a holiday or early close."""
    out = []
    for day, a, b in _sessions(bars):
        pos = a + np.flatnonzero((minute[a:b] >= RTH_OPEN) & (minute[a:b] < RTH_CLOSE))
        if len(pos) and minute[pos[0]] == RTH_OPEN and not short_day(day):
            out.append((day, pos))
    return out


@dataclass
class VolatilityBreakout:
    """Opens a trade when the price has moved half of the previous day's range from the opening price, and holds it until near the close.

    My variant of the volatility breakout from Long-Term Secrets to Short-Term Trading by Larry Williams.

    Rules:
      * From 09:31 to `entry_until` ET, a buy stop rests at the 09:30 open plus `k` times the prior day's 09:30 to 16:00 range,
        and a sell stop the same distance below the open. The first to fill cancels the other.
      * The stop is the same distance from the entry, there is no target, and the exit is at `flat_at`."""
    k: float = 0.5
    entry_until: str = "15:30"
    flat_at: str = "15:55"
    tick: float | None = None
    name: str = "volatility_breakout"
    title = "Volatility breakout"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick, minute = _tick(bars, self.tick), et_minute(bars)
        o, h, l = (bars[x].to_numpy("float64") for x in ("open", "high", "low"))
        last, flat, rows, size = _hhmm(self.entry_until), _hhmm(self.flat_at), [], 0.0
        for n, (_, pos) in enumerate(_regular_days(bars, minute)):
            distance = self.k * size
            if distance > 0:
                close_out = pos[minute[pos] >= flat - 1]                      # the bar before flat_at, unknown until it prints
                leave = int(close_out[0]) if len(close_out) else -1
                for side in (1, -1):
                    rows.append({"bar": int(pos[0]), "side": side, "type": "stop", "price": o[pos[0]] + side * distance,
                                 "valid_bars": last - RTH_OPEN - 1,
                                 "stop_ticks": distance / tick, "exit_bar": leave, "oco": n, "tag": "long" if side > 0 else "short"})
            size = h[pos].max() - l[pos].min()
        return engine.make_orders(rows)


@dataclass
class FirstHourTrendDay:
    """Opens a trade when the first hour after a quiet day moves clearly in one direction, and holds it until near the close.

    My rules for the trend day described by Linda Raschke.

    Rules for a long (the short is the mirror image):
      * The prior day's 09:30 to 16:00 range is below the average of the last `range_days` days.
      * The 09:30 open is in the bottom `edge` of the first hour's range and the 10:29 close is in the top `edge`.
      * Buy the 10:30 open. The stop is `stop_range` times the first hour's range, and the exit is at `flat_at`."""
    edge: float = 0.30
    stop_range: float = 0.75
    range_days: int = 20
    flat_at: str = "15:59"
    tick: float | None = None
    name: str = "first_hour_trend_day"
    title = "First-hour trend day"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick, minute = _tick(bars, self.tick), et_minute(bars)
        o, h, l, c = (bars[x].to_numpy("float64") for x in ("open", "high", "low", "close"))
        flat, rows, ranges = _hhmm(self.flat_at), [], []
        for _, pos in _regular_days(bars, minute):
            hour = pos[minute[pos] < RTH_OPEN + 60]
            high, low, i = h[hour].max(), l[hour].min(), int(hour[-1])
            quiet = len(ranges) >= self.range_days and ranges[-1] < np.mean(ranges[-self.range_days:])
            if quiet and high > low and minute[i] == RTH_OPEN + 59:
                opened, closed = (o[pos[0]] - low) / (high - low), (c[i] - low) / (high - low)
                side = 1 if opened <= self.edge and closed >= 1 - self.edge else -1 if opened >= 1 - self.edge and closed <= self.edge else 0
                if side:
                    rows.append({"bar": i, "side": side, "stop_ticks": self.stop_range * (high - low) / tick,
                                 "max_bars": flat - int(minute[i]) - 1, "tag": "long" if side > 0 else "short"})
            ranges.append(h[pos].max() - l[pos].min())
        return engine.make_orders(rows)


@dataclass
class NoiseAreaMomentum:
    """Opens a trade when the day's move is larger than normal for that time of day, and closes it when the price returns.

    My implementation of Beat the Market by Carlo Zarattini, Andrew Aziz and Andrea Barbon (2024), with one contract per trade.

    Rules, checked every 30 minutes from 10:00 to 15:30 ET:
      * The noise area at each minute is the average absolute move from the 09:30 open at that minute over the last `days` days,
        times `width`. It is measured up from the higher, and down from the lower, of the 09:30 open and the prior close.
      * Buy above the area and sell short below it, at the next bar's open.
      * Leave a long when price is below the higher of the upper edge and the day's VWAP (the short is the mirror image), or at
        the close. A trade may reverse at the same check."""
    days: int = 14
    width: float = 1.0
    flat_at: str = "15:59"
    tick: float | None = None
    name: str = "noise_area_momentum"
    title = "Noise area momentum"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        minute, contract, flat = et_minute(bars), bars["contract"].to_numpy(), _hhmm(self.flat_at)
        o, h, l, c, v = (bars[x].to_numpy("float64") for x in ("open", "high", "low", "close", "volume"))
        rows, moves, prev = [], [], None
        for _, pos in _regular_days(bars, minute):
            m, start = minute[pos], o[pos[0]]
            if len(moves) >= self.days:
                past = np.array(moves[-self.days:])[:, m - RTH_OPEN]
                seen = np.isfinite(past)
                noise = self.width * np.where(seen, past, 0).sum(axis=0) / np.maximum(seen.sum(axis=0), 1)
                last = c[prev] if prev is not None and contract[prev] == contract[pos[0]] else start          # no gap across a roll
                upper, lower = max(start, last) * (1 + noise), min(start, last) * (1 - noise)
                vwap = np.cumsum((h[pos] + l[pos] + c[pos]) / 3 * v[pos]) / np.maximum(np.cumsum(v[pos]), 1)
                rows += self._day(pos, m, c[pos], upper, lower, vwap, flat)
            move = np.full(RTH_CLOSE - RTH_OPEN, np.nan)
            move[m - RTH_OPEN] = np.abs(c[pos] / start - 1)
            moves.append(move)
            prev = int(pos[-1])
        return engine.make_orders(rows)

    @staticmethod
    def _day(pos, m, c, upper, lower, vwap, flat) -> list[dict]:
        rows, side = [], 0
        for k in np.flatnonzero(((m + 1) % 30 == 0) & (m >= 599) & (m < 930)):
            edge = max(upper[k], vwap[k]) if side > 0 else min(lower[k], vwap[k])
            if side and side * (c[k] - edge) < 0:
                rows[-1]["exit_bar"], side = int(pos[k]), 0
            if not side:
                side = 1 if c[k] > upper[k] else -1 if c[k] < lower[k] else 0
                if side:
                    rows.append({"bar": int(pos[k]), "side": side, "exit_bar": -1, "max_bars": flat - int(m[k]) - 1, "tag": "long" if side > 0 else "short"})
        return rows


REGISTRY = {"raschke_80_20": Raschke8020, "noise_area_momentum": NoiseAreaMomentum,
            "volatility_breakout": VolatilityBreakout, "first_hour_trend_day": FirstHourTrendDay}
BUILT_IN = {**REGISTRY, **examples.REGISTRY}
