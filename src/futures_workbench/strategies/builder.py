"""A strategy made from choices instead of code: an entry, a direction, trading hours, a stop and a target.

The Strategies page writes a small Python file with these choices (`source`), which then behaves like any other strategy
file. Every rule here uses closed bars only, so the strategies it makes pass the lookahead test."""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import asdict, dataclass, fields

import numpy as np
import pandas as pd

from .. import engine
from . import et_minute
from .examples import _tick
from .shared import _sessions, short_day

ENTRIES = {
    "opening range": "price leaves the range of the first minutes after the start time",
    "new high or low": "price passes its highest or lowest point of the last minutes",
    "average cross": "a fast average of the price crosses a slow one",
    "stretched price": "price is unusually far from its average, and the trade expects it to come back",
    "time of day": "the start time is reached",
}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri")


def _clock(text: str) -> int:
    """Minutes since 18:00 ET, when the futures session starts, so that times in a session are in order."""
    try:
        hh, mm = (int(x) for x in str(text).split(":"))
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError
    except ValueError:
        raise ValueError(f"{text!r} is not a time such as 09:30") from None
    return (hh * 60 + mm - 1080) % 1440


@dataclass
class BuiltStrategy:
    """A strategy made on the Strategies page."""
    entry: str = "opening range"       # one of ENTRIES
    direction: str = "both"            # both, long or short
    minutes: int = 15                  # length of the range, of the high and low, or of the average
    fast_minutes: int = 10             # average cross: length of the fast average
    stretch: float = 2.0               # stretched price: distance from the average, in standard deviations
    start: str = "09:30"               # US Eastern time
    entry_until: str = "11:00"
    exit_at: str = "15:55"
    days: str = "Mon Tue Wed Thu Fri"
    stop: float = 10.0                 # in points, or in percent of the average daily range
    stop_unit: str = "points"          # points or percent
    target_r: float = 2.0              # target as a multiple of the stop; 0 = no target
    max_minutes: int = 0               # close the trade after this many minutes; 0 = no limit
    trades_a_day: int = 1
    trend_days: int = 0                # trade only in the direction of the average close of this many days; 0 = off
    name: str = "my_strategy"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def check(self) -> None:
        if self.entry not in ENTRIES:
            raise ValueError(f"entry must be one of {', '.join(ENTRIES)}")
        if self.direction not in ("both", "long", "short"):
            raise ValueError("direction must be both, long or short")
        if self.stop_unit not in ("points", "percent"):
            raise ValueError("the stop is in points or percent")
        if not self.stop > 0 or self.target_r < 0 or self.minutes < 1 or self.trades_a_day < 1 or self.max_minutes < 0 or self.trend_days < 0 or self.stretch <= 0:
            raise ValueError("the stop, minutes, distance and trades a day must be above 0")
        if self.entry == "average cross" and not 0 < self.fast_minutes < self.minutes:
            raise ValueError("the fast average must be shorter than the slow one")
        if not _clock(self.start) < _clock(self.entry_until) <= _clock(self.exit_at) <= _clock("16:55"):
            raise ValueError("the times must be in order: start, last entry, exit (16:55 at the latest)")
        if not set(self.days.split()) <= set(DAYS) or not self.days.split():
            raise ValueError("choose at least one day of the week")

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        self.check()
        tick = _tick(bars, None)
        clock = (et_minute(bars) - 1080) % 1440
        h, l, c = (bars[x].to_numpy("float64") for x in ("high", "low", "close"))
        contract = bars["contract"].to_numpy()
        first, last, out = _clock(self.start), _clock(self.entry_until), _clock(self.exit_at)
        signal = self._signals(h, l, c, contract)
        allowed = {"both": (1, -1), "long": (1,), "short": (-1,)}[self.direction]
        wanted = {DAYS.index(d) for d in self.days.split()}
        rows, ranges, closes = [], [], []
        for day, a, b in _sessions(bars):
            size = self.stop / tick if self.stop_unit == "points" else (np.mean(ranges[-20:]) * self.stop / 100 / tick if len(ranges) >= 5 else 0.0)
            trend = 0 if not self.trend_days else (int(np.sign(closes[-1] - np.mean(closes[-self.trend_days:]))) if len(closes) >= self.trend_days else None)
            if size >= 1 and trend is not None and isinstance(day, dt.date) and day.weekday() in wanted and not short_day(day):
                at, taken = clock[a:b], 0
                for i, side in self._day(a, at, first, last, h, l, c, signal, allowed):
                    if side not in allowed or (self.trend_days and side != trend):
                        continue
                    left = out - int(clock[i]) - 1
                    rows.append({"bar": int(i), "side": int(side), "stop_ticks": float(size), "target_ticks": float(self.target_r * size) if self.target_r else np.nan,
                                 "max_bars": min(left, self.max_minutes) if self.max_minutes else left, "tag": "long" if side > 0 else "short"})
                    taken += 1
                    if taken >= self.trades_a_day:
                        break
            ranges.append(h[a:b].max() - l[a:b].min())
            if closes and contract[a] != contract[a - 1]:      # a new contract: earlier closes move with the gap, so the average has no jump
                gap = float(bars["open"].iat[a]) - closes[-1]
                closes = [x + gap for x in closes]
            closes.append(c[b - 1])
        return engine.make_orders(rows)

    def _signals(self, h, l, c, contract) -> np.ndarray:
        """+1 or -1 on each bar where an entry that looks back over a number of minutes starts, 0 elsewhere."""
        n, k = len(c), self.minutes
        out = np.zeros(n, int)
        s = pd.Series(c)
        if self.entry == "new high or low":
            up, down = c > pd.Series(h).rolling(k).max().shift(1), c < pd.Series(l).rolling(k).min().shift(1)
        elif self.entry == "average cross":
            gap = s.rolling(self.fast_minutes).mean() - s.rolling(k).mean()
            up, down = (gap > 0) & (gap.shift(1) <= 0), (gap < 0) & (gap.shift(1) >= 0)
        elif self.entry == "stretched price":
            z = (s - s.rolling(k).mean()) / s.rolling(k).std().replace(0, np.nan)
            up, down = (z <= -self.stretch) & (z.shift(1) > -self.stretch), (z >= self.stretch) & (z.shift(1) < self.stretch)
        else:
            return out
        out[np.asarray(up)], out[np.asarray(down)] = 1, -1
        out[:k + 1] = 0
        out[k + 1:][contract[k + 1:] != contract[:-(k + 1)]] = 0         # the window spans two contracts
        return out

    def _day(self, a, at, first, last, h, l, c, signal, allowed):
        """(signal bar, side) of one session, in order. An order is live on the bar after its signal."""
        if self.entry == "time of day":
            pos = np.flatnonzero(at == first - 1)                          # the bar that ends at the start time
            return [(a + int(pos[0]), s) for s in allowed[:1]] if len(pos) else []
        if self.entry == "opening range":
            box = a + np.flatnonzero((at >= first) & (at < first + self.minutes))
            if len(box) < self.minutes:
                return []
            top, low = h[box].max(), l[box].min()
            pos = a + np.flatnonzero((at >= first + self.minutes) & (at < last - 1))
            side = np.where(c[pos] > top, 1, np.where(c[pos] < low, -1, 0))
            fresh = side != np.r_[0, side[:-1]]                            # the bar that leaves the range, not every bar outside it
            keep = np.flatnonzero(fresh & (side != 0))
            return [(int(pos[i]), int(side[i])) for i in keep]
        pos = a + np.flatnonzero((at >= first) & (at < last - 1))
        return [(int(i), int(signal[i])) for i in pos[signal[pos] != 0]]


def describe(s: BuiltStrategy) -> str:
    """The rules in one paragraph."""
    side = {"both": "in either direction", "long": "long only", "short": "short only"}[s.direction]
    n = s.minutes
    how = {"opening range": f"Enters when a 1-minute bar closes outside the range of the first {n} minutes after {s.start}, with entries",
           "new high or low": f"Enters when a 1-minute bar closes above the high or below the low of the last {n} minutes, from {s.start}",
           "average cross": f"Enters when the {s.fast_minutes}-minute average crosses the {n}-minute average, from {s.start}",
           "stretched price": f"Enters against a move of {s.stretch:g} standard deviations from the {n}-minute average, from {s.start}",
           "time of day": f"Enters at {s.start}"}[s.entry]
    if s.entry == "time of day":
        side = "short" if s.direction == "short" else "long"
    parts = [f"{how}{'' if s.entry == 'time of day' else f' until {s.entry_until}'} ET, {side}.",
             f"The stop is {s.stop:g} points away" if s.stop_unit == "points" else f"The stop is {s.stop:g}% of the average daily range away"]
    parts[1] += f" and the target is {s.target_r:g} times as far." if s.target_r else " and there is no target."
    parts.append(f"Closes after {s.max_minutes} minutes, or at {s.exit_at}." if s.max_minutes else f"Closes at {s.exit_at}.")
    parts.append(f"At most {s.trades_a_day} trade{'' if s.trades_a_day == 1 else 's'} a day.")
    if s.trend_days:
        parts.append(f"Trades only in the direction of the {s.trend_days}-day trend.")
    if len(s.days.split()) < 5:
        parts.append(f"Trades on {', '.join(s.days.split())} only.")
    return " ".join(parts)


def from_choices(name: str, raw: dict) -> BuiltStrategy:
    """Form values to a strategy, with every value checked."""
    known = {f.name: f.default for f in fields(BuiltStrategy) if f.name != "name"}
    unknown = set(raw) - set(known)
    if unknown:
        raise ValueError(f"unknown choices {sorted(unknown)}")
    values = {}
    for k, v in raw.items():
        try:
            values[k] = int(float(v)) if isinstance(known[k], int) else float(v) if isinstance(known[k], float) else str(v)
        except (TypeError, ValueError):
            raise ValueError(f"{k.replace('_', ' ')} must be a number") from None
    s = BuiltStrategy(**values, name=name)
    s.check()
    return s


def source(s: BuiltStrategy) -> str:
    """The Python file of a built strategy."""
    cls = "".join(w.capitalize() for w in re.findall(r"[A-Za-z0-9]+", s.name)) or "Strategy"
    cls = cls if cls[0].isalpha() else "S" + cls
    # json.dumps writes any text as one quoted literal, which Python reads the same way
    lines = [f"    {k}: {type(v).__name__} = {json.dumps(v)}" for k, v in {**s.params, "name": s.name}.items()]
    return ('"""Made on the Strategies page. Change the values here, or replace `orders` with your own rules."""\n'
            "from dataclasses import dataclass\n\nfrom futures_workbench.strategies.builder import BuiltStrategy\n\n\n"
            f"@dataclass\nclass {cls}(BuiltStrategy):\n    " + json.dumps(describe(s)) + "\n" + "\n".join(lines)
            + "\n\n    def orders(self, bars):\n        return super().orders(bars)\n")
