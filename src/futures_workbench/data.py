"""Data layer: one bar table, importers for the files you already hold, roll handling and data checks.

The bar table (a pandas DataFrame) is the only data format the rest of the workbench reads:

    ts        bar START, timezone-aware UTC, unique and increasing per contract
    session   the trade date: the date of the day the 18:00 ET session ends on (ET clock time plus 6 hours)
    symbol    your name for the instrument, for example ES
    contract  the contract the bar is from, for example H24 or ESH4 ("" when unknown)
    open, high, low, close   floats        volume   integer

Nothing here downloads or ships market data. Importers read files you already hold.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

ET = "America/New_York"
COLUMNS = ["ts", "session", "symbol", "contract", "open", "high", "low", "close", "volume"]
SESSION_MINUTES = 23 * 60


# ------------------------------------------------------------------------------------------------ the bar table
def session_date(ts: pd.Series) -> pd.Series:
    """Trade date of each bar start: bars from 18:00 ET belong to the next calendar day's session."""
    return (ts.dt.tz_convert(ET) + pd.Timedelta(hours=6)).dt.date


def to_bars(df: pd.DataFrame, symbol: str, contract: str | pd.Series = "") -> pd.DataFrame:
    """Builds a bar table from a frame that has ts (tz-aware), open, high, low, close and optionally volume."""
    if df["ts"].dt.tz is None:
        raise ValueError("ts must be timezone-aware")
    out = pd.DataFrame({"ts": df["ts"].dt.tz_convert("UTC").to_numpy()}, index=df.index)
    out["ts"] = pd.to_datetime(out["ts"], utc=True)
    out["session"] = session_date(out["ts"])
    out["symbol"] = symbol
    out["contract"] = contract.to_numpy() if isinstance(contract, pd.Series) else contract
    for c in ("open", "high", "low", "close"):
        out[c] = pd.to_numeric(df[c], errors="raise").astype("float64").to_numpy()
    vol = df["volume"] if "volume" in df.columns else 0
    out["volume"] = pd.to_numeric(vol, errors="raise") if isinstance(vol, pd.Series) else vol
    out["volume"] = np.asarray(out["volume"]).round().astype("int64")
    return out.sort_values(["ts", "contract"], kind="stable").reset_index(drop=True)[COLUMNS]


def save(bars: pd.DataFrame, path: str) -> str:
    """Writes a bar table to .parquet (needs pyarrow), .csv or .csv.gz."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if path.endswith(".parquet"):
        bars.to_parquet(path, index=False)
    else:
        out = bars.copy()
        out["ts"] = out["ts"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.to_csv(path, index=False)
    return path


def load(path: str) -> pd.DataFrame:
    """Reads a bar table written by save() or by `fwb synth`."""
    if path.endswith(".parquet"):
        bars = pd.read_parquet(path)
        bars["ts"] = pd.to_datetime(bars["ts"], utc=True)
    else:
        bars = pd.read_csv(path, dtype={"symbol": str, "contract": str}, keep_default_na=False)
        bars["ts"] = pd.to_datetime(bars["ts"], utc=True, format="%Y-%m-%dT%H:%M:%SZ")
    missing = [c for c in COLUMNS if c not in bars.columns]
    if missing:
        raise ValueError(f"{path} is not a bar table (missing {missing}); use an importer")
    bars["session"] = pd.to_datetime(bars["session"]).dt.date
    bars["volume"] = bars["volume"].astype("int64")
    return bars[COLUMNS]


# ---------------------------------------------------------------------------------------------------- importers
_ALIASES = {
    "ts": ("ts", "timestamp", "datetime", "date_time", "ts_event", "time", "date"),
    "open": ("open", "o"), "high": ("high", "h"), "low": ("low", "l"), "close": ("close", "c", "last"),
    "volume": ("volume", "vol", "v"), "contract": ("contract", "contract_id", "symbol", "raw_symbol"),
}


def _pick(columns, key):
    lower = {str(c).strip().lower(): c for c in columns}
    for name in _ALIASES[key]:
        if name in lower:
            return lower[name]
    return None


def _localize(naive: pd.Series, tz: str) -> pd.Series:
    if naive.dt.tz is not None:
        return naive.dt.tz_convert("UTC")
    # a wall-clock time that occurs twice (autumn) is read as the first one; one that does not exist (spring) is shifted forward
    return naive.dt.tz_localize(tz, ambiguous=True, nonexistent="shift_forward").dt.tz_convert("UTC")


def read_table(path: str, **options) -> pd.DataFrame:
    """pandas.read_csv for files saved by other programs, including the "CSV UTF-8" of a spreadsheet, which starts with a
    byte-order mark that would otherwise become part of the first column's name."""
    try:
        return pd.read_csv(path, encoding="utf-8-sig", **options)
    except UnicodeDecodeError:
        raise ValueError(f"{os.path.basename(path)}: not a UTF-8 text file; save it again as CSV with UTF-8 encoding") from None


def import_csv(path: str, symbol: str, tz: str = "UTC", stamp: str = "start", bar_minutes: int = 1, contract: str = "") -> pd.DataFrame:
    """Reads a delimited text file of bars with a header row.

    Column names are matched without regard to case: a time column (ts, timestamp, datetime, time, or date plus time),
    open, high, low, close (or o, h, l, c) and optionally volume and contract.
    tz     the time zone the file's times are in when they carry no offset (for example UTC or America/Chicago).
    stamp  "start" when each time is the bar's first instant, "end" when it is the bar's last (NinjaTrader, many charts).
    """
    if stamp not in ("start", "end"):
        raise ValueError('stamp must be "start" or "end"')
    raw = read_table(path, sep=None, engine="python")
    cols = {k: _pick(raw.columns, k) for k in ("ts", "open", "high", "low", "close", "volume")}
    missing = [k for k in ("ts", "open", "high", "low", "close") if cols[k] is None]
    if missing:
        raise ValueError(f"{os.path.basename(path)}: no column for {missing}; found {list(raw.columns)}")
    lower = {str(c).strip().lower(): c for c in raw.columns}
    if "date" in lower and "time" in lower and not any(k in lower for k in ("ts", "timestamp", "datetime", "date_time", "ts_event")):
        clock = raw[lower["time"]]
        if pd.api.types.is_integer_dtype(clock):                       # 930 or 0930 for 09:30
            clock = (clock // 100).astype(str).str.zfill(2) + ":" + (clock % 100).astype(str).str.zfill(2)
        text = raw[lower["date"]].astype(str) + " " + clock.astype(str)
    else:
        text = raw[cols["ts"]].astype(str)
    ts = _localize(pd.to_datetime(text), tz)
    if stamp == "end":
        ts = ts - pd.Timedelta(minutes=bar_minutes)
    frame = pd.DataFrame({"ts": ts, **{k: raw[cols[k]] for k in ("open", "high", "low", "close")}})
    if cols["volume"] is not None:
        frame["volume"] = raw[cols["volume"]]
    ccol = lower.get("contract") or lower.get("contract_id")
    return to_bars(frame, symbol, raw[ccol].astype(str) if ccol is not None else contract)


def import_ninjatrader(path: str, symbol: str | None = None, tz: str = "UTC", stamp: str = "end", contract: str | None = None) -> pd.DataFrame:
    """Reads a NinjaTrader 8 historical data export of minute bars (Tools > Historical Data > Export).

    Lines look like 20240102 143100;4750.25;4751.00;4749.75;4750.50;1234 with no header. NinjaTrader exports times in
    UTC and stamps a minute bar with its END, which are the defaults here. The file name ("ES 03-24.Last.txt") gives
    the symbol and contract when they are not passed.
    """
    base = os.path.basename(path)
    name = base.split(".")[0]
    if symbol is None:
        symbol = name.split(" ")[0]
    if contract is None:
        contract = name.split(" ", 1)[1] if " " in name else ""
    raw = read_table(path, sep=";", header=None, names=["t", "open", "high", "low", "close", "volume"], dtype={"t": str})
    ts = _localize(pd.to_datetime(raw["t"], format="%Y%m%d %H%M%S"), tz)
    if stamp == "end":
        ts = ts - pd.Timedelta(minutes=1)
    return to_bars(raw.assign(ts=ts), symbol, contract)


def import_databento(path: str, symbol: str | None = None) -> pd.DataFrame:
    """Reads Databento OHLCV-1m data you downloaded with your own account: a .dbn / .dbn.zst file (needs the optional
    `databento` package) or its CSV export. ts_event is the bar start in UTC; the symbol column becomes the contract.
    Fixed-point integer prices (units of 1e-9) are converted."""
    if path.endswith((".dbn", ".dbn.zst")):
        try:
            import databento  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise ImportError("reading .dbn files needs the databento package: pip install databento") from e
        raw = databento.DBNStore.from_file(path).to_df().reset_index()  # pragma: no cover
    else:
        raw = read_table(path)
    if "ts_event" not in raw.columns:
        raise ValueError(f"{path}: no ts_event column; is this a Databento OHLCV file?")
    t = raw["ts_event"]
    ts = pd.to_datetime(t, utc=True, unit="ns") if pd.api.types.is_integer_dtype(t) else pd.to_datetime(t, utc=True)
    frame = pd.DataFrame({"ts": ts})
    for c in ("open", "high", "low", "close"):
        v = raw[c]
        frame[c] = v / 1e9 if pd.api.types.is_integer_dtype(v) else v
    frame["volume"] = raw["volume"]
    contract = raw["symbol"].astype(str) if "symbol" in raw.columns else ""
    if symbol is None:
        symbol = str(raw["symbol"].iloc[0])[:-2] if "symbol" in raw.columns and len(raw) else "UNKNOWN"
    return to_bars(frame, symbol, contract)


# -------------------------------------------------------------------------------------------------------- rolls
def front_by_volume(bars: pd.DataFrame) -> pd.DataFrame:
    """From bars of several contracts, keeps one contract per session: the one with the highest volume in the PREVIOUS
    session. The choice uses only past data, so a backtest on the result does not know the roll date in advance.
    The first session has no previous one and is dropped."""
    vol = bars.groupby(["session", "contract"])["volume"].sum().unstack(fill_value=0)
    front = vol.idxmax(axis=1).shift(1).dropna()
    key = pd.MultiIndex.from_arrays([bars["session"], bars["contract"]])
    keep = key.isin(pd.MultiIndex.from_arrays([front.index, front.to_numpy()]))
    return bars[keep].sort_values("ts", kind="stable").reset_index(drop=True)


def roll_table(front: pd.DataFrame, all_contracts: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per roll in a front-contract series: the first session of the new contract and the price gap between the
    contracts. With all_contracts (bars of every contract) the gap is measured where both traded: the two closes of the
    last session before the roll. Without it the gap is the new contract's first open minus the old contract's last
    close, which also contains whatever the market did over that break."""
    daily = front.groupby("session").agg(contract=("contract", "first"), open=("open", "first"), close=("close", "last"))
    rows = []
    for prev, cur in zip(daily.index[:-1], daily.index[1:]):
        old, new = daily.at[prev, "contract"], daily.at[cur, "contract"]
        if old == new:
            continue
        gap, how = daily.at[cur, "open"] - daily.at[prev, "close"], "open_minus_close"
        if all_contracts is not None:
            both = all_contracts[(all_contracts["session"] == prev) & (all_contracts["contract"] == new)]
            if len(both):
                gap, how = both["close"].iloc[-1] - daily.at[prev, "close"], "same_session_closes"
        rows.append({"session": cur, "from": old, "to": new, "gap": float(gap), "ratio": float((daily.at[prev, "close"] + gap) / daily.at[prev, "close"]), "method": how})
    return pd.DataFrame(rows, columns=["session", "from", "to", "gap", "ratio", "method"])


def back_adjust(front: pd.DataFrame, all_contracts: pd.DataFrame | None = None, method: str = "difference") -> pd.DataFrame:
    """Removes the roll jumps from a front-contract series by shifting all EARLIER bars. The latest contract keeps its
    traded prices. method "difference" adds the gaps (price differences stay true; old prices can become negative),
    "ratio" multiplies (returns stay true; prices leave the tick grid). Adds a column `adjustment`: what was added to
    (or multiplied into) the traded price. Use adjusted prices for signals and the traded price for fills and P&L ticks.

    Back-adjusted history changes every time a new roll happens. That is not lookahead for a backtest that computes
    signals from price differences or returns, but never store levels from one adjustment and compare them with another."""
    if method not in ("difference", "ratio"):
        raise ValueError('method must be "difference" or "ratio"')
    rolls = roll_table(front, all_contracts)
    out = front.copy()
    adj = np.zeros(len(out)) if method == "difference" else np.ones(len(out))
    sess = out["session"].to_numpy()
    for r in rolls.itertuples():
        before = sess < r.session
        if method == "difference":
            adj[before] += r.gap
        else:
            adj[before] *= r.ratio
    for c in ("open", "high", "low", "close"):
        out[c] = out[c] + adj if method == "difference" else out[c] * adj
    out["adjustment"] = adj
    return out


# ------------------------------------------------------------------------------------------------------- checks
@dataclass(frozen=True)
class Finding:
    level: str      # "error": the data is wrong; "warning": look before you trust it; "info"
    check: str
    message: str

    def __str__(self) -> str:
        return f"{self.level.upper():7s} {self.check}: {self.message}"


def check(bars: pd.DataFrame, tick: float | None = None, bar_minutes: int = 1) -> list[Finding]:
    """Looks for the usual ways a bar file is wrong. Returns findings; an empty list of errors does not prove the data
    is right, it means none of these checks caught anything."""
    f: list[Finding] = []

    def add(level, name, msg):
        f.append(Finding(level, name, msg))

    if bars.empty:
        return [Finding("error", "empty", "no bars")]
    n = len(bars)
    one = bars.sort_values(["contract", "ts"], kind="stable")
    dup = int(one.duplicated(["contract", "ts"]).sum())
    if dup:
        add("error", "duplicates", f"{dup:,} bars repeat a time within one contract")
    if bars["contract"].nunique() > 1 and bars.groupby("session")["contract"].nunique().max() > 1:
        add("warning", "overlapping_contracts", "some sessions hold bars of more than one contract; build a front series with front_by_volume() before backtesting")
    bad = int(((bars["high"] < bars[["open", "close"]].max(axis=1)) | (bars["low"] > bars[["open", "close"]].min(axis=1)) | (bars["high"] < bars["low"])).sum())
    if bad:
        add("error", "ohlc", f"{bad:,} bars have a high below, or a low above, their open or close")
    if (bars[["open", "high", "low", "close"]] <= 0).any().any():
        add("warning", "non_positive_price", "prices at or below zero (expected only in difference back-adjusted data)")
    if bars[["open", "high", "low", "close"]].isna().any().any():
        add("error", "missing_values", "empty price cells")
    if tick:
        off = int((np.abs(bars["close"] / tick - np.round(bars["close"] / tick)) > 1e-6).sum())
        if off:
            add("warning", "tick_grid", f"{off:,} closes are not a multiple of the tick {tick} (adjusted or wrongly scaled prices?)")

    local = bars["ts"].dt.tz_convert(ET)
    mins = local.dt.hour * 60 + local.dt.minute
    break_mask = (mins >= 17 * 60) & (mins < 18 * 60)
    in_break = int(break_mask.sum())
    break_days = local[break_mask].dt.date.nunique() / max(1, local.dt.date.nunique())
    weekend = int(((local.dt.day_of_week == 5) | ((local.dt.day_of_week == 6) & (mins < 18 * 60)) | ((local.dt.day_of_week == 4) & (mins >= 17 * 60))).sum())
    if in_break > 0.001 * n or weekend > 0.001 * n or break_days > 0.3:
        add("warning", "closed_hours", f"{in_break:,} bars in the 17:00 to 18:00 ET break and {weekend:,} on the weekend: the time zone or the bar stamp (start or end) is probably wrong")
    elif in_break or weekend:
        add("info", "closed_hours", f"{in_break + weekend:,} bars outside the usual electronic session")

    # time zone: on CME futures the busiest hours sit in the US day session
    if bars["volume"].sum() > 0:
        by_hour = bars.groupby(local.dt.hour)["volume"].sum().reindex(range(24), fill_value=0).to_numpy()
        window = [by_hour[np.arange(h, h + 8) % 24].sum() for h in range(24)]
        top = int(np.argmax(window))
        if top not in (7, 8, 9):
            add("warning", "time_zone", f"the busiest 8 hours start at {top:02d}:00 ET; for CME futures they normally start between 07:00 and 09:00 ET (the US day session), so the times may be in another zone")
        zero = float((bars["volume"] == 0).mean())
        if zero > 0.2:
            add("info", "zero_volume", f"{zero:.0%} of bars have zero volume (a vendor that fills empty minutes?)")
    else:
        add("info", "no_volume", "the file has no volume; volume-based checks and front_by_volume() are not available")

    per = bars.groupby("session").size()
    days = pd.bdate_range(min(per.index), max(per.index)).date
    gone = [d for d in days if d not in set(per.index)]
    if gone:
        show = ", ".join(str(d) for d in gone[:6]) + (" ..." if len(gone) > 6 else "")
        add("info" if len(gone) <= 0.05 * len(days) else "warning", "missing_sessions", f"{len(gone)} weekdays have no bars ({show}); holidays are expected, other gaps are not")
    expected = SESSION_MINUTES // bar_minutes
    typical = float(per.median())
    if typical < 0.5 * expected:
        add("info", "partial_sessions", f"a typical session has {typical:.0f} bars of {expected}: day-session-only data, or a vendor that skips minutes without trades")
    short = per[per < 0.6 * typical]
    if len(short):
        show = ", ".join(f"{d} ({k})" for d, k in list(short.items())[:6]) + (" ..." if len(short) > 6 else "")
        add("info" if len(short) <= 0.05 * len(per) else "warning", "short_sessions", f"{len(short)} sessions have under 60% of the usual bars: {show}; early closes are expected, other gaps are not")

    front = bars if bars.groupby("session")["contract"].nunique().max() == 1 else None
    if front is not None and "adjustment" not in bars.columns:
        rolls = roll_table(front)
        if len(rolls):
            add("info", "rolls", f"{len(rolls)} contract changes, mean absolute gap {rolls['gap'].abs().mean():.2f}; prices are unadjusted, so use back_adjust() before computing indicators across a roll")
        elif bars["contract"].nunique() == 1 and len(per) > 80:
            daily = bars.groupby("session").agg(open=("open", "first"), close=("close", "last"))
            gap = np.log(daily["open"] / daily["close"].shift()).dropna().abs()
            big = gap[(gap > 10 * gap.median()) & (gap > 0.004)]
            if len(big):
                show = ", ".join(str(d) for d in list(big.index)[:6]) + (" ..." if len(big) > 6 else "")
                add("warning", "unexplained_jumps", f"{len(big)} session opens far from the previous close ({show}): a continuous series with unmarked rolls, or real weekend gaps; check before computing indicators across them")
    span = f"{min(per.index)} to {max(per.index)}"
    add("info", "summary", f"{n:,} bars, {len(per)} sessions, {span}, {bars['contract'].nunique()} contract(s)")
    return f


def has_errors(findings: list[Finding]) -> bool:
    return any(x.level == "error" for x in findings)
