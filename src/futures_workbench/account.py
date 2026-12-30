"""Prop account simulator: what happens when a daily P&L stream is run through a funded-account programme's rules.

A strategy with a good Sharpe can still be a poor fit for a prop account: the drawdown limit is small against its daily
swings, the profit target takes too long, or one large day breaks a consistency rule. This module replays many
possible futures of the strategy (resampled from its own daily history) through an explicit rule set and counts what
happens: how often the evaluation is passed, how long it takes, how often a payout arrives before the account is lost,
and what the whole exercise earns or costs after fees.

Rule sets are data, not code. firms.py holds the published rules of several firms, each with the date they were read and
the page they came from. Firms change their rules often, so check the page before relying on a result, and enter changes or
the rules of another account in a JSON file (RuleSet.load).

What is modelled
  evaluation: profit target, minimum trading days, a consistency rule (largest day as a share of total profit),
              a maximum loss that is static, trailing on end-of-day balance, or trailing on the intraday peak, with an
              optional lock, a daily loss limit that either fails the account or stops the day, fees and resets.
  funded:     the same loss rules (or their own values), payouts with a minimum profit, a buffer, winning-day and
              waiting-period requirements, a share of the profit and a cap per payout, a limit on the number of payouts, a
              loss limit that moves after a payout, and a profit split.
  business:   over a fixed horizon, a failed evaluation is bought again (or reset, when the firm sells resets) and a
              funded account that is lost or has made its last payout starts over.

What is not modelled: rules about news, position size, holding times, scaling plans, taxes, and anything a firm decides
case by case. Resampling whole days keeps each day's shape but assumes the future is drawn from the same distribution
as the history, which is the generous assumption.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

import numpy as np
import pandas as pd

from . import engine

DRAWDOWN_TYPES = ("static", "trailing_eod", "trailing_intraday")


@dataclass(frozen=True)
class RuleSet:
    name: str
    as_of: str                     # the date the rules were read, YYYY-MM-DD
    source: str                    # where they were read (a URL), or "illustrative example"
    account_size: float
    profit_target: float           # evaluation: profit needed to pass
    max_drawdown: float            # maximum loss
    drawdown_type: str = "trailing_eod"
    drawdown_lock: float | None = 0.0      # the loss limit stops rising once it reaches account_size + this; None = it never stops
    daily_loss_limit: float | None = None
    daily_loss_fails: bool = False         # True: reaching the daily limit loses the account; False: trading stops for the day
    min_trading_days: int = 0
    consistency: float | None = None       # evaluation: the largest day may be at most this share of total profit (0.5 = 50%)
    eval_fee: float | None = 0.0           # paid for each evaluation attempt; None = not published, enter it before a simulation
    eval_fee_monthly: bool = False         # True: eval_fee is charged again every 21 trading days of an attempt
    eval_max_days: int | None = None       # trading days allowed for one attempt; None = no limit
    activation_fee: float = 0.0            # paid once when an evaluation is passed
    funded_max_drawdown: float | None = None       # None = same as max_drawdown
    funded_drawdown_type: str | None = None        # None = same as drawdown_type
    funded_daily_loss_limit: float | None = None   # None = same as daily_loss_limit
    payout_min_profit: float = 0.0         # profit above the starting balance needed before a payout can be asked for
    payout_buffer: float = 0.0             # profit that must stay in the account after a payout
    payout_min_winning_days: int = 0       # winning days needed since the last payout
    winning_day_amount: float = 0.0        # a day counts as winning at or above this profit
    payout_interval_days: int = 0          # trading days between payouts
    payout_cap: float | None = None        # most that can be withdrawn at once; None = no cap
    profit_split: float = 1.0              # the trader's share of a withdrawal
    reset_fee: float | None = None         # paid instead of eval_fee for the attempt after a failed one; None = eval_fee again
    funded_drawdown_lock: float | None = None      # None = same as drawdown_lock
    payout_share: float = 1.0              # most that can be withdrawn at once, as a share of the profit in the account
    payout_cycle_multiple: float | None = None     # most that can be withdrawn at once, as a multiple of the profit since the last payout
    payout_min_amount: float = 0.0         # smallest payout the firm accepts
    payout_min_cycle_profit: float = 0.0   # profit needed since the last payout
    payout_consistency: float | None = None        # the largest day since the last payout may be at most this share of the profit since then
    payout_caps: tuple = ()                # caps for the 1st, 2nd, ... payout; the last one repeats. Used instead of payout_cap
    max_payouts: int | None = None         # the account ends after this many payouts
    payout_moves_limit: float | None = None        # a payout moves the loss limit up to account_size + this
    firm: str = ""                         # the firm, plan and largest position in mini contracts: shown, not simulated
    plan: str = ""
    max_contracts: float | None = None
    fee_note: str = ""                     # set when the fee could not be read on the firm's own page
    notes: str = ""                        # what differs from the firm's rules
    links: tuple = ()                      # the firm's pages the rules were read on

    def __post_init__(self):
        for k in ("payout_caps", "links"):
            object.__setattr__(self, k, tuple(getattr(self, k) or ()))
        for kind in (self.drawdown_type, self.funded_drawdown_type or self.drawdown_type):
            if kind not in DRAWDOWN_TYPES:
                raise ValueError(f"drawdown type must be one of {DRAWDOWN_TYPES}")
        if self.account_size <= 0 or self.max_drawdown <= 0 or self.profit_target <= 0:
            raise ValueError("account_size, max_drawdown and profit_target must be positive")
        if not 0 < self.profit_split <= 1:
            raise ValueError("profit_split must be in (0, 1]")
        for k in ("consistency", "payout_consistency", "payout_share"):
            if getattr(self, k) is not None and not 0 < getattr(self, k) <= 1:
                raise ValueError(f"{k} must be in (0, 1]")

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1)

    @staticmethod
    def from_dict(d: dict) -> "RuleSet":
        known = {f.name for f in fields(RuleSet)}
        unknown = set(d) - known
        if unknown:
            raise ValueError(f"unknown rule fields {sorted(unknown)}")
        return RuleSet(**d)

    @staticmethod
    def load(path: str) -> "RuleSet":
        with open(path, encoding="utf-8-sig") as f:
            return RuleSet.from_dict(json.load(f))


def daily_extremes(result: engine.Result) -> pd.DataFrame:
    """Per session: net P&L and the worst and best open equity reached during the day (from each trade's adverse and
    favourable excursion), relative to the day's start. This is what an intraday loss limit is tested against.
    Trades are taken one after another in exit order, which is exact when they do not overlap."""
    return _extremes(result.trades, result.daily.index)


def from_trades(path: str, tz: str = "UTC") -> pd.DataFrame:
    """Days for simulate() from a trade list file. A list written by `fwb backtest --trades` carries each trade's
    excursions, so intraday limits are tested properly; any other list (see portfolio.load_trades) gives net P&L only,
    and a day's low is then taken as its close, which flatters intraday rules. Weekdays without a trade count as flat
    days, so durations are in trading days."""
    from . import data, portfolio
    head = data.read_table(path, nrows=0).columns
    if {"exit_session", "net", "mae", "mfe", "slippage", "commission"} <= set(head):
        t = data.read_table(path)
        t["exit_session"] = pd.to_datetime(t["exit_session"]).dt.date
        frame = _extremes(t, sorted(set(t["exit_session"])))
    else:
        net = portfolio.load_trades(path, tz)
        frame = pd.DataFrame(_days(net), index=pd.to_datetime(pd.Index(net.index)).date, columns=["net", "low", "high"])
    if not len(frame):
        raise ValueError(f"{os.path.basename(path)}: no trades")
    days = pd.bdate_range(min(frame.index), max(frame.index)).date
    return frame.reindex(frame.index.union(days), fill_value=0.0).rename_axis("session")


def _extremes(t: pd.DataFrame, sessions) -> pd.DataFrame:
    rows = {s: [0.0, 0.0, 0.0] for s in sessions}                    # net, low, high
    for session, net, mae, mfe, costs in zip(t["exit_session"], t["net"], t["mae"], t["mfe"], t["slippage"] + t["commission"]):
        r = rows[session]
        r[1] = min(r[1], r[0] - mae - costs)
        r[2] = max(r[2], r[0] + mfe)
        r[0] += net
        r[1], r[2] = min(r[1], r[0]), max(r[2], r[0])
    return pd.DataFrame.from_dict(rows, orient="index", columns=["net", "low", "high"]).rename_axis("session")


def _days(daily) -> np.ndarray:
    """n x 3 array (net, low, high) from a Series of daily P&L or a frame from daily_extremes."""
    if isinstance(daily, pd.DataFrame):
        return daily[["net", "low", "high"]].to_numpy(float)
    net = np.asarray(daily, float)
    return np.column_stack([net, np.minimum(net, 0.0), np.maximum(net, 0.0)])


class _Stage:
    """One account under one set of loss rules, fed one day at a time."""
    __slots__ = ("size", "bal", "peak", "floor", "kind", "max_dd", "lock", "dll", "dll_fails")

    def __init__(self, size, kind, max_dd, lock, dll, dll_fails):
        self.size, self.bal, self.peak, self.kind, self.max_dd, self.dll, self.dll_fails = size, size, size, kind, max_dd, dll, dll_fails
        self.lock = None if lock is None or kind == "static" else size + lock
        self.floor = size - max_dd

    def day(self, net, low, high) -> tuple[bool, float]:
        """Applies a day. Returns (account lost, the day's realised P&L)."""
        if self.dll is not None and low <= -self.dll:
            if self.dll_fails:
                self.bal -= self.dll
                return True, -self.dll
            net, low = -self.dll, -self.dll                # stopped for the day at the limit; the day's high is kept
        start = self.bal
        if start + low <= self.floor:                      # the day's worst point reaches the limit as it stood
            self.bal = self.floor
            return True, self.floor - start
        if self.kind == "trailing_intraday":
            # The limit follows the day's best open equity. The order of the day's high and low is unknown, so the
            # cautious reading is used: the high came first, and the account must then survive its close.
            self._raise_floor(start + high)
            if start + net <= self.floor:
                self.bal = self.floor
                return True, self.floor - start
        self.bal = start + net
        if self.kind == "trailing_eod":
            self._raise_floor(self.bal)
        return False, net

    def fix(self, limit, for_good):
        """After a payout: the loss limit is at `limit`, and stays there when the firm says so."""
        self.floor = limit
        if for_good:
            self.kind = "static"

    def _raise_floor(self, level):
        if level > self.peak:
            self.peak = level
            floor = self.peak - self.max_dd
            if self.lock is not None:
                floor = min(floor, self.lock)
            self.floor = max(self.floor, floor)


def evaluate(days: np.ndarray, rules: RuleSet, again: bool = False) -> dict:
    """One evaluation attempt on a sequence of days (n x 3: net, low, high). Outcome: pass, fail or unfinished.
    again: the attempt before this one failed, so the reset fee applies when the firm has one."""
    st = _Stage(rules.account_size, rules.drawdown_type, rules.max_drawdown, rules.drawdown_lock, rules.daily_loss_limit, rules.daily_loss_fails)
    traded, best, fees = 0, 0.0, rules.reset_fee if again and rules.reset_fee is not None else rules.eval_fee
    for k, (net, low, high) in enumerate(days, 1):
        if rules.eval_fee_monthly and k > 1 and (k - 1) % 21 == 0:
            fees += rules.eval_fee
        before = st.bal
        lost, _ = st.day(net, low, high)
        if lost:
            return {"outcome": "fail", "days": k, "fees": fees, "profit": st.bal - rules.account_size}
        got = st.bal - before
        traded += bool(net or low or high)
        best = max(best, got)
        profit = st.bal - rules.account_size
        if profit >= rules.profit_target and traded >= rules.min_trading_days and (rules.consistency is None or best <= rules.consistency * profit):
            return {"outcome": "pass", "days": k, "fees": fees + rules.activation_fee, "profit": profit}
        if rules.eval_max_days is not None and k >= rules.eval_max_days:
            return {"outcome": "fail", "days": k, "fees": fees, "profit": profit}
    return {"outcome": "unfinished", "days": len(days), "fees": fees, "profit": st.bal - rules.account_size}


def _payout(rules: RuleSet, profit: float, cycle: float, best: float, wins: int, since: int, done: int) -> float:
    """The most that can be withdrawn today, or 0 when a payout is not allowed yet."""
    if (profit < rules.payout_min_profit or cycle < rules.payout_min_cycle_profit or wins < rules.payout_min_winning_days or since < rules.payout_interval_days
            or (rules.payout_consistency is not None and best > rules.payout_consistency * cycle)):
        return 0.0
    amount = min(profit - rules.payout_buffer, profit * rules.payout_share)
    cap = rules.payout_caps[min(done, len(rules.payout_caps) - 1)] if rules.payout_caps else rules.payout_cap
    if cap is not None:
        amount = min(amount, cap)
    if rules.payout_cycle_multiple is not None:
        amount = min(amount, rules.payout_cycle_multiple * cycle)
    return amount if amount > 0 and amount >= rules.payout_min_amount else 0.0


def funded(days: np.ndarray, rules: RuleSet) -> dict:
    """A funded account on a sequence of days, until it is lost, has made its last payout, or the days run out. Payouts
    are taken as soon as allowed."""
    st = _Stage(rules.account_size, rules.funded_drawdown_type or rules.drawdown_type, rules.funded_max_drawdown or rules.max_drawdown,
                rules.funded_drawdown_lock if rules.funded_drawdown_lock is not None else rules.drawdown_lock,
                rules.funded_daily_loss_limit if rules.funded_daily_loss_limit is not None else rules.daily_loss_limit, rules.daily_loss_fails)
    paid, payouts, first, wins, since, best, base = 0.0, 0, None, 0, 0, 0.0, st.bal
    for k, (net, low, high) in enumerate(days, 1):
        before = st.bal
        lost, _ = st.day(net, low, high)
        if lost:
            return {"lost": True, "finished": False, "days": k, "paid": float(paid), "payouts": payouts, "first_payout_day": first}
        got = st.bal - before
        since += 1
        wins += got >= rules.winning_day_amount and got > 0
        best = max(best, got)
        amount = _payout(rules, st.bal - rules.account_size, st.bal - base, best, wins, since, payouts)
        limit = st.floor if rules.payout_moves_limit is None else max(st.floor, rules.account_size + rules.payout_moves_limit)
        if amount and st.bal - amount > limit:
            st.bal -= amount
            st.fix(limit, rules.payout_moves_limit is not None)
            paid += amount * rules.profit_split
            payouts += 1
            first = first or k
            wins, since, best, base = 0, 0, 0.0, st.bal
            if rules.max_payouts is not None and payouts >= rules.max_payouts:
                return {"lost": False, "finished": True, "days": k, "paid": float(paid), "payouts": payouts, "first_payout_day": first}
    return {"lost": False, "finished": False, "days": len(days), "paid": float(paid), "payouts": payouts, "first_payout_day": first}


def _resample(days: np.ndarray, n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """Block bootstrap: a path of n days built from runs of `block` consecutive historical days."""
    starts = rng.integers(0, len(days), size=n // block + 1)
    idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % len(days)
    return days[idx]


def simulate(daily, rules: RuleSet, size: float = 1.0, months: int = 12, paths: int = 1000, block: int = 5, seed: int = 0,
             funded_size: float | None = None) -> dict:
    """Runs `paths` resampled futures of `months` (21 trading days each) through the whole business: buy an evaluation,
    buy another after a failure, trade the funded account after a pass, take payouts, start over when it is lost.

    daily: a Series of daily P&L, or the frame from daily_extremes(result) so intraday limits see intraday swings.
    size:  multiplier applied to the P&L (contracts per signal).
    funded_size: a different multiplier once the account is funded (None = size)."""
    if rules.eval_fee is None:
        raise ValueError(f"enter the evaluation price of {rules.name} (eval_fee) first: {rules.fee_note}")
    history = _days(daily)
    days, share = history * size, (size if funded_size is None else funded_size) / size
    if len(days) < 20:
        raise ValueError("need at least 20 days of history")
    horizon, rng = months * 21, np.random.default_rng(seed)
    cash, first_pay, attempts, passes, pass_days, funded_lost, funded_n, payouts, fees_all = [], [], 0, 0, [], 0, 0, [], []
    for _ in range(paths):
        path = _resample(days, horizon, block, rng)
        t, money, fees, first, n_pay, again = 0, 0.0, 0.0, None, 0, False
        while t < horizon:
            e = evaluate(path[t:], rules, again)
            fees += e["fees"]
            if e["outcome"] == "unfinished":
                break
            attempts += 1
            t += e["days"]
            again = e["outcome"] == "fail"
            if again:
                continue
            passes += 1
            pass_days.append(e["days"])
            f = funded(path[t:] * share, rules)
            funded_n += 1
            funded_lost += f["lost"]
            money += f["paid"]
            n_pay += f["payouts"]
            if first is None and f["first_payout_day"] is not None:
                first = t + f["first_payout_day"]
            t += f["days"]
        cash.append(money - fees)
        fees_all.append(fees)
        payouts.append(n_pay)
        first_pay.append(first)
    cash, got = np.array(cash), [d for d in first_pay if d is not None]
    return {
        "rules": rules.name, "size": size, "funded_size": size if funded_size is None else funded_size, "months": months, "paths": paths,
        "pass_rate": passes / attempts if attempts else 0.0, "median_days_to_pass": float(np.median(pass_days)) if pass_days else None,
        "attempts_per_path": attempts / paths, "funded_loss_rate": funded_lost / funded_n if funded_n else None,
        "p_payout": len(got) / paths, "median_days_to_first_payout": float(np.median(got)) if got else None,
        "mean_payouts": float(np.mean(payouts)), "mean_fees": float(np.mean(fees_all)),
        "cash_mean": float(cash.mean()), "cash_median": float(np.median(cash)), "cash_p10": float(np.percentile(cash, 10)), "cash_p90": float(np.percentile(cash, 90)),
        "p_net_loss": float((cash < 0).mean()), "worst_case_fees": float(max(fees_all)),
    }


def size_sweep(daily, rules: RuleSet, sizes=(1, 2, 3, 4, 5), **kwargs) -> pd.DataFrame:
    """simulate() at several sizes. Look for a plateau: sizes where cash stays near its best while the chance of a net
    loss stays low. A single peak next to a cliff is a sizing accident, not a plan."""
    keep = ["size", "pass_rate", "median_days_to_pass", "funded_loss_rate", "p_payout", "median_days_to_first_payout", "cash_mean", "cash_median", "cash_p10", "p_net_loss", "mean_fees"]
    return pd.DataFrame([{k: v for k, v in simulate(daily, rules, size=s, **kwargs).items() if k in keep} for s in sizes])[keep]
