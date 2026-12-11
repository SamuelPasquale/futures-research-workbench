"""Synthetic 1-minute futures bars.

The tape made here is SYNTHETIC. It is not market data, is not derived from market data, and says nothing about any real
market. It exists so that every part of the workbench runs on first launch, and so that tests and the public demo never
need licensed data. It is built to have the features that make intraday futures research hard to get right:

  * a 23-hour electronic session (18:00 to 17:00 US Eastern) with a one-hour daily break and a weekend,
  * an intraday volatility pattern: quiet overnight, bursts at 03:00, 08:30 and 10:00, a U shape over the cash session,
  * volatility that clusters from day to day and rises after down days, and fat-tailed minute returns,
  * gaps at the session open, larger after a weekend,
  * quarterly contracts (H, M, U, Z) with a carry basis, so the front-contract series has a price jump at each roll,
  * two instruments that share a market factor (SYNES and SYNNQ are strongly but not perfectly correlated),
  * prices on a tick grid and integer volume that follows the volatility pattern.

It has no exploitable structure by construction: returns are independent of everything a strategy could know in advance.
A strategy that "works" on this tape is overfitted, which makes the tape a useful negative control.

Determinism: the same (seed, symbol) gives the same bar for the same minute whatever date range is requested, so a
shorter range is an exact slice of a longer one.
"""
from __future__ import annotations

import datetime as dt
import zlib
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ET = ZoneInfo("America/New_York")
EPOCH = dt.date(2000, 1, 3)            # first session of every synthetic history (a Monday)
BARS_PER_SESSION = 23 * 60             # 18:00 to 17:00 ET
MONTH_CODES = {3: "H", 6: "M", 9: "U", 12: "Z"}
ROLL_DAYS_BEFORE_EXPIRY = 8            # the front contract changes on the Thursday of the week before expiry
CARRY = 0.03                           # annual rate of the futures basis (interest minus dividends)
COLUMNS = ["ts", "session", "symbol", "contract", "open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class SynthSpec:
    symbol: str
    beta: float          # loading on the shared market factor
    idio_vol: float      # annual volatility of the instrument's own factor
    drift: float         # annual drift of the log price
    base: float          # price level on EPOCH
    tick: float
    point_value: float   # USD per point
    daily_volume: float  # typical contracts per session


SPECS = {
    "SYNES": SynthSpec("SYNES", beta=1.00, idio_vol=0.03, drift=0.06, base=1000.0, tick=0.25, point_value=50.0, daily_volume=1_400_000),
    "SYNNQ": SynthSpec("SYNNQ", beta=1.25, idio_vol=0.08, drift=0.09, base=1500.0, tick=0.25, point_value=20.0, daily_volume=600_000),
}

# market factor: daily volatility follows a log AR(1) with a negative link to the day's return
_VOL_MEAN = 0.145 / np.sqrt(252.0)
_VOL_PHI, _VOL_ETA, _VOL_RHO = 0.97, 0.09, -0.6
_GAP_WEEKDAY, _GAP_WEEKEND = 0.05, 0.30      # session-open gap, as a fraction of the day's volatility
_T_DF = 5                                     # Student t degrees of freedom of the minute shocks


def _sessions(start: dt.date, end: dt.date) -> list[dt.date]:
    """Session dates (the date a session ends on): every Monday to Friday. Exchange holidays are not modelled."""
    return [d.date() for d in pd.bdate_range(start, end)]


def _profile() -> np.ndarray:
    """Share of a session's variance in each minute (index 0 = 18:00 ET). Sums to 1."""
    m = np.arange(BARS_PER_SESSION, dtype=float)
    tod = (18 * 60 + m) % 1440                      # minute of the day, ET

    def bump(hh, mm, amp, width):
        return amp * np.exp(-0.5 * ((tod - (hh * 60 + mm)) / width) ** 2)

    w = np.full(BARS_PER_SESSION, 0.18)             # overnight floor
    rth = (tod >= 9 * 60 + 30) & (tod < 16 * 60)
    w[rth] = 1.0
    w += bump(9, 35, 2.6, 18) + bump(15, 52, 1.8, 10) + bump(8, 30, 1.4, 4) + bump(10, 0, 0.8, 4) + bump(3, 0, 0.35, 35)
    w[(tod >= 16 * 60 + 15) & (tod < 17 * 60)] *= 0.6
    return w / w.sum()


_W = _profile()
_VOLUME_SHAPE = _W ** 0.8 / (_W ** 0.8).sum()


def _crc(symbol: str) -> int:
    return zlib.crc32(symbol.encode("ascii"))


def _daily_state(spec: SynthSpec, seed: int, end: dt.date) -> pd.DataFrame:
    """One row per session from EPOCH to end: the day's volatility, shocks, gap and the log price it opens and closes at."""
    days = _sessions(EPOCH, end)
    n = len(days)
    zm = np.random.default_rng([seed, 11]).standard_normal((n, 3))             # market: return shock, vol shock, gap shock
    zi = np.random.default_rng([seed, 12, _crc(spec.symbol)]).standard_normal((n, 2))   # own factor: return shock, volume shock
    logsig = np.empty(n)
    mu, x = np.log(_VOL_MEAN), np.log(_VOL_MEAN)
    for k in range(n):
        logsig[k] = x
        x = mu + _VOL_PHI * (x - mu) + _VOL_ETA * (_VOL_RHO * zm[k, 0] + np.sqrt(1 - _VOL_RHO ** 2) * zm[k, 1])
    sig = np.exp(logsig)
    sig_i = spec.idio_vol / np.sqrt(252.0) * np.sqrt(sig / _VOL_MEAN)
    monday = np.array([d.weekday() == 0 for d in days])
    gap = spec.beta * sig * np.where(monday, _GAP_WEEKEND, _GAP_WEEKDAY) * zm[:, 2]
    intraday = spec.beta * sig * zm[:, 0] + sig_i * zi[:, 0] + spec.drift / 252.0
    close = np.log(spec.base) + np.cumsum(gap + intraday)
    prev_close = np.concatenate(([np.log(spec.base)], close[:-1]))
    return pd.DataFrame({"sig": sig, "sig_i": sig_i, "z_m": zm[:, 0], "z_i": zi[:, 0], "vol_shock": zi[:, 1],
                         "gap": gap, "prev_close": prev_close}, index=pd.Index(days, name="session"))


def third_friday(year: int, month: int) -> dt.date:
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(4 - first.weekday()) % 7 + 14)


def front_contract(session: dt.date) -> tuple[str, dt.date]:
    """Contract code (for example H24) and expiry of the front contract on a session date."""
    y, cands = session.year, []
    for year in (y, y + 1):
        for month in (3, 6, 9, 12):
            cands.append((third_friday(year, month), month, year))
    for expiry, month, year in cands:
        if session < expiry - dt.timedelta(days=ROLL_DAYS_BEFORE_EXPIRY):
            return f"{MONTH_CODES[month]}{year % 100:02d}", expiry
    raise AssertionError("no front contract")  # pragma: no cover


def _bridged(rng: np.random.Generator, total: float) -> np.ndarray:
    """Fat-tailed minute shocks with the session's variance pattern whose sum is exactly `total`."""
    eps = rng.standard_t(_T_DF, BARS_PER_SESSION) * np.sqrt((_T_DF - 2) / _T_DF)
    x = np.sqrt(_W) * eps
    return x + _W * (total - x.sum())


def _quarterlies(session: dt.date) -> list[tuple[str, dt.date]]:
    out = []
    for year in (session.year, session.year + 1):
        for month in (3, 6, 9, 12):
            expiry = third_friday(year, month)
            if expiry >= session:
                out.append((f"{MONTH_CODES[month]}{year % 100:02d}", expiry))
    return out


def generate(symbol: str = "SYNES", start: str | dt.date = "2023-01-02", end: str | dt.date = "2023-12-29", seed: int = 7,
             contracts: str = "front") -> pd.DataFrame:
    """Synthetic 1-minute bars. Columns: ts (UTC, bar start), session, symbol, contract, OHLC, volume.

    contracts="front": one contract per session, changed on a fixed calendar rule (8 days before expiry).
    contracts="all":   the nearest contract until it expires and the next one from 30 days before that, with volume moving
                       from the first to the second over the days around the roll, as raw vendor files look. Use it to
                       exercise front-contract selection and roll adjustment."""
    if symbol not in SPECS:
        raise ValueError(f"unknown synthetic symbol {symbol!r}; choose one of {sorted(SPECS)}")
    if contracts not in ("front", "all"):
        raise ValueError('contracts must be "front" or "all"')
    spec = SPECS[symbol]
    start, end = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    if start < EPOCH:
        raise ValueError(f"start must be on or after {EPOCH}")
    if end < start:
        raise ValueError("end is before start")
    state = _daily_state(spec, seed, end)
    days = [d for d in state.index if d >= start]
    crc, parts = _crc(symbol), []
    minute_drift = spec.drift / 252.0 / BARS_PER_SESSION
    offsets = np.arange(BARS_PER_SESSION, dtype="int64") * 60_000_000_000

    def px(log_price, basis):
        return np.round(np.exp(log_price) * basis / spec.tick) * spec.tick

    for day in days:
        s = state.loc[day]
        xm = _bridged(np.random.default_rng([seed, 21, day.toordinal()]), s.z_m)
        rng = np.random.default_rng([seed, 22, crc, day.toordinal()])
        xi = _bridged(rng, s.z_i)
        r = spec.beta * s.sig * xm + s.sig_i * xi + minute_drift
        open0 = s.prev_close + s.gap
        log_close = open0 + np.cumsum(r)
        log_open = np.concatenate(([open0], log_close[:-1]))
        minute_sd = np.sqrt(_W) * np.hypot(spec.beta * s.sig, s.sig_i)
        # High and low: the maximum and minimum of a Brownian path between the bar's open and close. This keeps a
        # resting order fair: a price that is touched inside a bar is, on average, where the path continues from.
        d, u = log_close - log_open, rng.random((2, BARS_PER_SESSION))
        reach = np.sqrt(d * d - 2.0 * minute_sd ** 2 * np.log(1.0 - u))
        log_high, log_low = log_open + (d + reach[0]) / 2.0, log_open + (d - reach[1]) / 2.0
        day_volume = spec.daily_volume * (s.sig / _VOL_MEAN) * np.exp(0.25 * s.vol_shock)
        volume = day_volume * _VOLUME_SHAPE * np.exp(0.5 * rng.standard_normal(BARS_PER_SESSION) - 0.125)
        session_open = pd.Timestamp(dt.datetime.combine(day - dt.timedelta(days=1), dt.time(18, 0)), tz=ET).tz_convert("UTC")
        ts = pd.to_datetime(session_open.value + offsets, utc=True)
        if contracts == "front":
            code, expiry = front_contract(day)
            listed = [(code, expiry, 1.0)]
        else:
            (near, near_exp), (far, far_exp) = _quarterlies(day)[:2]
            dte = (near_exp - day).days
            share = 1.0 / (1.0 + np.exp(-(dte - ROLL_DAYS_BEFORE_EXPIRY - 0.5) / 1.2))
            listed = [(near, near_exp, share)] + ([(far, far_exp, 1.0 - share)] if dte <= 30 else [])
        for code, expiry, share in listed:
            basis = np.exp(CARRY * (expiry - day).days / 365.0)
            o, c = px(log_open, basis), px(log_close, basis)
            h = np.maximum(np.maximum(o, c), px(log_high, basis))
            l = np.minimum(np.minimum(o, c), px(log_low, basis))
            v = np.maximum(1, np.round(volume * share)).astype("int64")
            parts.append(pd.DataFrame({"ts": ts, "session": day, "symbol": symbol, "contract": code,
                                       "open": o, "high": h, "low": l, "close": c, "volume": v}))
    if not parts:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.concat(parts, ignore_index=True)[COLUMNS]
    return out if contracts == "front" else out.sort_values(["ts", "contract"], kind="stable").reset_index(drop=True)


def describe(bars: pd.DataFrame) -> dict:
    """Summary figures of a bar table, for a quick sanity check of generated or imported data."""
    if bars.empty:
        return {"bars": 0}
    daily = bars.groupby("session").agg(open=("open", "first"), close=("close", "last"), volume=("volume", "sum"), contract=("contract", "first"))
    same = daily["contract"].eq(daily["contract"].shift())
    ret = np.log(daily["close"] / daily["close"].shift())[same]
    minute = np.log(bars["close"] / bars["open"])
    return {
        "bars": int(len(bars)), "sessions": int(len(daily)), "first": str(bars["ts"].iloc[0]), "last": str(bars["ts"].iloc[-1]),
        "contracts": int(daily["contract"].nunique()),
        "annual_vol": float(ret.std() * np.sqrt(252)) if len(ret) > 2 else float("nan"),
        "minute_kurtosis": float(minute.kurt()),
        "mean_daily_volume": float(daily["volume"].mean()),
        "first_close": float(daily["close"].iloc[0]), "last_close": float(daily["close"].iloc[-1]),
    }


def write(bars: pd.DataFrame, path: str) -> str:
    """Writes bars to .parquet (needs pyarrow), .csv or .csv.gz, by the file extension."""
    if path.endswith(".parquet"):
        bars.to_parquet(path, index=False)
    else:
        out = bars.copy()
        out["ts"] = out["ts"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.to_csv(path, index=False)
    return path
