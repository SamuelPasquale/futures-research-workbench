"""Backtest engine: a strategy turns bars into orders, one fill simulator turns orders into trades.

The split is the point. A strategy never computes its own fills or costs, so every strategy is measured the same way,
and the fill rules below are the only place where optimism could hide.

Fill rules (all prices are the traded prices of the bars given; ET = US Eastern):
  * An order placed on bar b is live from bar b + 1. Nothing can fill on the bar that produced the signal.
  * Market entry: the open of bar b + 1, plus slippage.
  * Stop entry: the first bar within its life that trades at the price; filled at the price, or at the bar's open when
    the bar opens beyond it, plus slippage.
  * Limit entry: only when a bar trades THROUGH the price by `limit_through_ticks` (default 1), because touching a
    limit does not mean your order in the queue was filled; filled at the price, or at a better open. No slippage.
  * Protective stop: filled at the stop, or at the open when a bar opens beyond it, plus slippage.
  * Target: a limit; needs the same trade-through; filled at the target, or at a better open. No slippage.
  * When one bar reaches both the stop and the target, the stop is taken.
  * On the bar where a stop or limit entry fills, the stop counts if the bar reaches it and the target is never
    credited, because the order of events inside the bar is unknown. A market entry fills at the open, so its whole
    first bar counts normally.
  * Forced exits: `max_bars` after entry, at `flat_time` (default 16:55 ET, and at the latest at the next session's
    first bar), and before a contract change (at the last close of the old contract). Each pays market slippage.
  * Signal exit: an order may name an `exit_bar`, the bar whose close says to leave; the trade closes at the next open with
    market slippage, and an entry that has not filled by that bar is cancelled.
  * One position at a time: while an earlier order is working or its trade is open, later orders are skipped. Orders
    sharing an `oco` id are alternatives: the first to fill wins and the rest are cancelled.
  * A trade still open at the end of the data is dropped and reported, not marked to market.

Costs are separate from fills: commission per side per contract, and slippage in ticks per fill type (CostModel).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ORDER_COLUMNS = ["bar", "side", "qty", "type", "price", "valid_bars", "stop", "target", "stop_ticks", "target_ticks", "max_bars", "exit_bar", "oco", "tag"]
_DEFAULTS = {"qty": 1, "type": "market", "price": np.nan, "valid_bars": 1, "stop": np.nan, "target": np.nan,
             "stop_ticks": np.nan, "target_ticks": np.nan, "max_bars": 0, "exit_bar": -1, "oco": -1, "tag": ""}


@dataclass(frozen=True)
class Instrument:
    symbol: str
    tick: float
    point_value: float      # currency per 1.00 of price, per contract


# Contract specifications as generally published by CME Group. Check them against the exchange before relying on them.
INSTRUMENTS = {i.symbol: i for i in [
    Instrument("ES", 0.25, 50.0), Instrument("MES", 0.25, 5.0), Instrument("NQ", 0.25, 20.0), Instrument("MNQ", 0.25, 2.0),
    Instrument("YM", 1.0, 5.0), Instrument("MYM", 1.0, 0.5), Instrument("RTY", 0.1, 50.0), Instrument("M2K", 0.1, 5.0),
    Instrument("GC", 0.1, 100.0), Instrument("MGC", 0.1, 10.0), Instrument("CL", 0.01, 1000.0), Instrument("MCL", 0.01, 100.0),
    Instrument("SYNES", 0.25, 50.0), Instrument("SYNNQ", 0.25, 20.0),
]}


@dataclass(frozen=True)
class CostModel:
    commission_per_side: float = 2.0     # currency per contract per fill; set your broker's or firm's real figure
    market_slip_ticks: float = 1.0       # market entries, stop entries and forced exits
    stop_slip_ticks: float = 1.0         # protective stop exits
    limit_through_ticks: float = 1.0     # how far price must trade through a limit or target before it counts as filled

    def stressed(self, extra_ticks: float = 1.0) -> "CostModel":
        """The same model with extra slippage on every market and stop fill: rerun a result with it before believing it."""
        return CostModel(self.commission_per_side, self.market_slip_ticks + extra_ticks, self.stop_slip_ticks + extra_ticks, self.limit_through_ticks)


def make_orders(rows) -> pd.DataFrame:
    """Order table from a list of dicts (or a DataFrame). Required: bar (position of the signal bar) and side (+1 / -1).

    type        "market" (default), "stop" or "limit"; stop and limit need `price`
    valid_bars  how many bars a stop or limit entry stays working (default 1)
    stop, target            absolute prices, or
    stop_ticks, target_ticks   distances from the entry price in ticks
    max_bars    forced exit this many bars after entry (0 = none)
    exit_bar    position of the bar whose close signals the exit, filled at the next open (-1 = none)
    oco         orders with the same id >= 0 are alternatives; tag: free text carried to the trade
    """
    df = pd.DataFrame(rows) if not isinstance(rows, pd.DataFrame) else rows.copy()
    if df.empty:
        return pd.DataFrame({c: pd.Series(dtype="object" if c in ("type", "tag") else "float64") for c in ORDER_COLUMNS})
    for c in ("bar", "side"):
        if c not in df.columns:
            raise ValueError(f"orders need a {c!r} column")
    unknown = [c for c in df.columns if c not in ORDER_COLUMNS]
    if unknown:
        raise ValueError(f"unknown order columns {unknown}")
    for c, v in _DEFAULTS.items():
        if c not in df.columns:
            df[c] = v
        else:
            df[c] = df[c].fillna(v) if not (isinstance(v, float) and np.isnan(v)) else df[c]
    if not df["side"].isin([1, -1]).all():
        raise ValueError("side must be +1 or -1")
    if not df["type"].isin(["market", "stop", "limit"]).all():
        raise ValueError('type must be "market", "stop" or "limit"')
    if df.loc[df["type"] != "market", "price"].isna().any():
        raise ValueError("stop and limit orders need a price")
    if (df["qty"] < 1).any() or (df["valid_bars"] < 1).any():
        raise ValueError("qty and valid_bars must be at least 1")
    if ((df["exit_bar"] >= 0) & (df["exit_bar"] <= df["bar"])).any():
        raise ValueError("exit_bar must come after the signal bar")
    df = df.astype({"bar": "int64", "side": "int64", "qty": "int64", "valid_bars": "int64", "max_bars": "int64", "exit_bar": "int64", "oco": "int64"})
    return df[ORDER_COLUMNS].sort_values("bar", kind="stable").reset_index(drop=True)


@dataclass
class Result:
    trades: pd.DataFrame
    orders: pd.DataFrame          # the order table with a `status` column
    daily: pd.Series              # net P&L per session, zero on sessions without an exit
    open_at_end: int
    instrument: Instrument
    costs: CostModel
    meta: dict = field(default_factory=dict)

    def metrics(self) -> dict:
        return metrics(self.trades, self.daily)


TRADE_COLUMNS = ["order", "tag", "side", "qty", "entry_ts", "entry_session", "entry_bar", "entry_raw", "entry_price", "exit_ts", "exit_session",
                 "exit_bar", "exit_raw", "exit_price", "reason", "bars_held", "gross", "slippage", "commission", "net", "mae", "mfe"]


def _session_minute(ts: pd.Series) -> np.ndarray:
    local = ts.dt.tz_convert("America/New_York")
    return ((local.dt.hour * 60 + local.dt.minute - 18 * 60) % 1440).to_numpy()


def _parse_time(text: str) -> int:
    hh, mm = text.split(":")
    return (int(hh) * 60 + int(mm) - 18 * 60) % 1440


def simulate(bars: pd.DataFrame, orders: pd.DataFrame, instrument: Instrument, costs: CostModel = CostModel(),
             flat_time: str | None = "16:55", allow_overlap: bool = False) -> Result:
    """Fills `orders` on `bars` under the rules in this module's docstring. `bars` must be one contract per session,
    sorted by time, with a 0..n-1 index: order.bar refers to positions in it."""
    orders = make_orders(orders)
    n = len(bars)
    if not bars["ts"].is_monotonic_increasing or not bars["ts"].is_unique:
        raise ValueError("bars must be sorted by time with one bar per time (one contract per session)")
    o, h, l, c = (bars[x].to_numpy("float64") for x in ("open", "high", "low", "close"))
    tick, pv = instrument.tick, instrument.point_value
    sess_code = pd.factorize(bars["session"])[0]
    con_code = pd.factorize(bars["contract"])[0]
    sm = _session_minute(bars["ts"])
    idx = np.arange(n)
    # for each bar: position of the first bar of the next session / of the next contract
    def next_change(code):
        change = np.flatnonzero(np.diff(code) != 0) + 1
        bounds = np.append(change, n)
        return bounds[np.searchsorted(change, idx, side="right")]
    next_session, next_contract = next_change(sess_code), next_change(con_code)
    if flat_time is None:
        flat_at, entry_ok = np.full(n, n + 1), np.ones(n, bool)
    else:
        fm = _parse_time(flat_time)
        entry_ok = sm < fm
        late = np.where(~entry_ok, idx, n + 1)
        # first bar at or after the flat time in the same session, else the next session's first bar
        first_late = np.minimum.accumulate(late[::-1])[::-1]
        flat_at = np.minimum(first_late, next_session)

    through = costs.limit_through_ticks * tick
    status = np.array(["expired"] * len(orders), dtype=object)
    rows, open_at_end, busy_until = [], 0, -1

    def find_entry(k):
        """(bar, raw price, slippage ticks, last working bar) of order k's entry fill; bar = -1 when it never fills."""
        od = orders.iloc[k]
        a = int(od.bar) + 1
        if a >= n or od.bar < 0:
            return -1, np.nan, 0.0, a, "no_data"
        if not entry_ok[a]:
            return -1, np.nan, 0.0, a, "after_flat_time"
        if od.type == "market":
            return a, o[a], costs.market_slip_ticks, a, ""
        last = min(a + int(od.valid_bars) - 1, int(flat_at[a]) - 1, int(next_contract[a]) - 1, n - 1, int(od.exit_bar) if od.exit_bar >= 0 else n - 1)
        hi, lo, op = h[a:last + 1], l[a:last + 1], o[a:last + 1]
        if od.type == "stop":
            hit = hi >= od.price if od.side > 0 else lo <= od.price
        else:
            hit = lo <= od.price - through if od.side > 0 else hi >= od.price + through
        if not hit.any():
            return -1, np.nan, 0.0, last, "expired"
        j = int(np.argmax(hit))
        better = min if (od.type == "limit") == (od.side > 0) else max     # limit: the better of price and open; stop: the worse
        raw = better(od.price, op[j])
        return a + j, float(raw), (costs.market_slip_ticks if od.type == "stop" else 0.0), last, ""

    done = np.zeros(len(orders), bool)
    for k in range(len(orders)):
        if done[k]:
            continue
        od = orders.iloc[k]
        group = [k] if od.oco < 0 else [int(x) for x in np.flatnonzero((orders["oco"] == od.oco).to_numpy() & ~done)]
        done[group] = True
        a = int(od.bar) + 1
        if not allow_overlap and a <= busy_until:
            status[group] = "skipped_busy"
            continue
        found = {g: find_entry(g) for g in group}
        filled = [g for g in group if found[g][0] >= 0]
        for g in group:
            status[g] = found[g][4] or "cancelled_oco"
        if not filled:
            busy_until = max(busy_until, max(found[g][3] for g in group)) if not allow_overlap else busy_until
            continue
        # the alternative that fills first wins; on the same bar, the one whose price is nearer the bar's open
        win = min(filled, key=lambda g: (found[g][0], abs(found[g][1] - o[found[g][0]])))
        od = orders.iloc[win]
        ei, raw, slip_in, _, _ = found[win]
        side, qty = int(od.side), int(od.qty)
        stop = od.stop if not np.isnan(od.stop) else (raw - side * od.stop_ticks * tick if not np.isnan(od.stop_ticks) else np.nan)
        target = od.target if not np.isnan(od.target) else (raw + side * od.target_ticks * tick if not np.isnan(od.target_ticks) else np.nan)
        bounds = {"time": ei + int(od.max_bars) if od.max_bars > 0 else n + 1, "flat": int(flat_at[ei]) if flat_at[ei] > ei else int(next_session[ei]),
                  "roll": int(next_contract[ei]) if next_contract[ei] < n else n + 1,
                  "signal": int(od.exit_bar) + 1 if od.exit_bar >= 0 else n + 1}
        why = min(bounds, key=bounds.get)
        end = min(bounds[why], n)
        hi, lo, op = h[ei:end], l[ei:end], o[ei:end]
        none = len(hi) + 1
        if side > 0:
            s_hit = lo <= stop if not np.isnan(stop) else np.zeros(len(lo), bool)
            t_hit = hi >= target + through if not np.isnan(target) else np.zeros(len(hi), bool)
        else:
            s_hit = hi >= stop if not np.isnan(stop) else np.zeros(len(hi), bool)
            t_hit = lo <= target - through if not np.isnan(target) else np.zeros(len(lo), bool)
        if od.type != "market" and len(t_hit):
            t_hit[0] = False
        js = int(np.argmax(s_hit)) if s_hit.any() else none
        jt = int(np.argmax(t_hit)) if t_hit.any() else none
        if js == none and jt == none:
            if bounds[why] > n or (why != "roll" and end >= n):
                open_at_end += 1
                status[win] = "open_at_end"
                busy_until = n
                continue
            if why == "roll":
                xi, xraw = end - 1, c[end - 1]
            else:
                xi, xraw = end, o[end]
            reason, slip_out, last_live = why, costs.market_slip_ticks, min(xi, end - 1)
        elif js <= jt:
            xi = ei + js
            gap = js > 0 and (op[js] < stop if side > 0 else op[js] > stop)
            xraw, reason, slip_out, last_live = (op[js] if gap else stop), "stop", costs.stop_slip_ticks, xi
        else:
            xi = ei + jt
            gap = (op[jt] > target if side > 0 else op[jt] < target)
            xraw, reason, slip_out, last_live = (op[jt] if gap else target), "target", 0.0, xi
        entry_price = raw + side * slip_in * tick
        exit_price = xraw - side * slip_out * tick
        gross = side * (xraw - raw) * pv * qty
        slippage = (slip_in + slip_out) * tick * pv * qty
        commission = 2 * costs.commission_per_side * qty
        seg_hi, seg_lo = h[ei:last_live + 1], l[ei:last_live + 1]
        worst = (raw - seg_lo.min()) if side > 0 else (seg_hi.max() - raw)
        best = (seg_hi.max() - raw) if side > 0 else (raw - seg_lo.min())
        rows.append((win, od.tag, side, qty, bars["ts"].iat[ei], bars["session"].iat[ei], ei, raw, entry_price,
                     bars["ts"].iat[xi], bars["session"].iat[xi], xi, float(xraw), float(exit_price), reason, xi - ei,
                     gross, slippage, commission, gross - slippage - commission, max(0.0, worst) * pv * qty, max(0.0, best) * pv * qty))
        status[win] = "filled"
        if not allow_overlap:
            busy_until = xi if reason in ("stop", "target", "roll") else xi - 1   # a forced exit at an open frees that bar

    trades = pd.DataFrame(rows, columns=TRADE_COLUMNS)
    sessions = pd.Index(pd.unique(bars["session"]), name="session")
    daily = trades.groupby("exit_session")["net"].sum().reindex(sessions, fill_value=0.0) if len(trades) else pd.Series(0.0, index=sessions)
    daily.name = "net"
    return Result(trades, orders.assign(status=status), daily, open_at_end, instrument, costs,
                  {"flat_time": flat_time, "allow_overlap": allow_overlap, "bars": n, "sessions": len(sessions)})


def metrics(trades: pd.DataFrame, daily: pd.Series) -> dict:
    """Headline figures. Sharpe is on daily net P&L over every session in the data, flat days included, annualised by 252."""
    n = len(trades)
    out = {"trades": n, "sessions": int(len(daily)), "net": float(trades["net"].sum()) if n else 0.0}
    if not n:
        return out
    wins, losses = trades.loc[trades["net"] > 0, "net"].sum(), -trades.loc[trades["net"] < 0, "net"].sum()
    equity = daily.cumsum()
    sd = daily.std()
    out.update({
        "gross": float(trades["gross"].sum()), "slippage": float(trades["slippage"].sum()), "commission": float(trades["commission"].sum()),
        "win_rate": float((trades["net"] > 0).mean()), "avg_trade": float(trades["net"].mean()),
        "profit_factor": float(wins / losses) if losses > 0 else float("inf"),
        "sharpe": float(daily.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0,
        "max_drawdown": float((equity.cummax().clip(lower=0) - equity).max()),
        "best_day": float(daily.max()), "worst_day": float(daily.min()),
        "trades_per_session": n / max(1, len(daily)),
    })
    return out
