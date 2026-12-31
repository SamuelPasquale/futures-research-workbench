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
              funded account that is lost or has made its last payout starts over. plan() starts with one account and buys
              copies of it from the payouts, within a limit on your own money.

What is not modelled: rules about news, position size, holding times, scaling plans, taxes, and anything a firm decides
case by case. Resampling whole days keeps each day's shape but assumes the future is drawn from the same distribution
as the history, which is the generous assumption.
"""
from __future__ import annotations

import json
import os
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


def day_paths(result: engine.Result, bars: pd.DataFrame, minutes: int = 5) -> dict:
    """The open profit of each trading day through the day, so that several strategies can be added up minute by minute.
    {"minutes": n, "days": {session: [first bucket, before, after, close, [changes]]}}. Buckets count from 18:00 in New York. The
    value of a bucket is the lowest profit of the day so far inside it, in whole dollars and with the costs of open trades taken off."""
    t, out = result.trades, {}
    if not len(t):
        return {"minutes": minutes, "days": out}
    ts = bars["ts"].dt.tz_convert("America/New_York")
    bucket = ((((ts.dt.hour * 60 + ts.dt.minute) - 1080) % 1440) // minutes).to_numpy()
    low, high, session, pv = bars["low"].to_numpy(float), bars["high"].to_numpy(float), bars["session"].to_numpy(), result.instrument.point_value
    for day, trades in t.groupby("exit_session", sort=True):
        done, marks = 0.0, {}
        for x in trades.sort_values("exit_ts", kind="stable").itertuples():
            a, b, costs = int(x.entry_bar), int(x.exit_bar), x.slippage + x.commission
            worst = (low[a:b + 1] - x.entry_raw if x.side > 0 else x.entry_raw - high[a:b + 1]) * x.qty * pv
            worst = np.maximum(np.minimum(worst, 0.0) if a == b else worst, -x.mae) - costs
            worst[-1] = min(worst[-1], x.net)
            for i in range(a, b + 1):
                if session[i] == day:
                    k = int(bucket[i])
                    marks[k] = min(marks.get(k, np.inf), done + worst[i - a])
            done += x.net
            marks.setdefault(int(bucket[b]), done)
        first, values, last = min(marks), [], 0.0
        for k in range(first, max(marks) + 1):
            last = marks.get(k, _after(trades, bucket, k))
            values.append(int(np.floor(last)))
        out[str(day)] = [first, 0, int(np.floor(done)), int(np.floor(done)), [int(v) for v in np.diff([0] + values)]]
    return {"minutes": minutes, "days": out}


def _after(trades: pd.DataFrame, bucket: np.ndarray, k: int) -> float:
    """Profit of the trades that were closed before bucket k."""
    return float(trades["net"][bucket[trades["exit_bar"].to_numpy(int)] < k].sum())


def combined_low(parts: list, sessions) -> np.ndarray:
    """The lowest point of each day for several strategies held together. parts: (size, daily frame, day_paths or None). A strategy
    without minute values counts at its own worst point for the whole day, which is the cautious reading."""
    out = []
    for day in sessions:
        base, start, end, curves = 0.0, 0.0, 0.0, []
        for size, daily, paths in parts:
            row = paths["days"].get(str(day)) if paths else None
            if row is None:
                base += size * float(daily["low"].get(day, 0.0))
                continue
            start += size * row[1]
            end += size * row[3]
            if row[4]:
                curves.append((size, row[0] * paths["minutes"], paths["minutes"], row[1], row[2], np.cumsum(row[4])))
            else:
                base += size * min(0.0, row[1], row[3])
        lowest = min(0.0, start, end)
        if curves:
            a, b = min(c[1] for c in curves), max(c[1] + c[2] * len(c[5]) for c in curves)
            total = np.zeros(b - a)
            for size, at, n, before, after, values in curves:
                line = np.full(b - a, float(after))
                line[:at - a] = before
                line[at - a:at - a + n * len(values)] = np.repeat(values, n)
                total += size * line
            lowest = min(lowest, float(total.min()))
        out.append(base + lowest)
    return np.array(out)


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


def _payout(rules: RuleSet, profit: float, cycle: float, best: float, wins: int, since: int, done: int, full: bool = False) -> float:
    """The most that can be withdrawn today, or 0 when a payout is not allowed yet. full: wait until the firm's largest payout is reached."""
    if (profit < rules.payout_min_profit or cycle < rules.payout_min_cycle_profit or wins < rules.payout_min_winning_days or since < rules.payout_interval_days
            or (rules.payout_consistency is not None and best > rules.payout_consistency * cycle)):
        return 0.0
    amount = min(profit - rules.payout_buffer, profit * rules.payout_share)
    cap = rules.payout_caps[min(done, len(rules.payout_caps) - 1)] if rules.payout_caps else rules.payout_cap
    if cap is not None:
        if full and amount < cap:
            return 0.0
        amount = min(amount, cap)
    if rules.payout_cycle_multiple is not None:
        amount = min(amount, rules.payout_cycle_multiple * cycle)
    return amount if amount > 0 and amount >= rules.payout_min_amount else 0.0


def funded(days: np.ndarray, rules: RuleSet, full_payouts: bool = False) -> dict:
    """A funded account on a sequence of days, until it is lost, has made its last payout, or the days run out. Payouts
    are taken as soon as allowed, or with full_payouts as soon as the firm's largest payout can be taken."""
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
        amount = _payout(rules, st.bal - rules.account_size, st.bal - base, best, wins, since, payouts, full_payouts)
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


def _prepare(daily, size: float, own_stop: float | None = None, haircut: float = 0.0) -> np.ndarray:
    """Days at one size. haircut takes a share of the average daily profit off every day, for a future that is worse than the
    history. own_stop is a daily loss at which trading stops, set by the trader and not by the firm."""
    days = _days(daily)
    days = (days - haircut * days[:, 0].mean()) if haircut and days[:, 0].mean() > 0 else days
    days = days * size
    if own_stop is not None:
        hit = days[:, 1] <= -own_stop
        days[hit, 0] = days[hit, 1] = -own_stop
    return np.column_stack([days[:, 0], np.minimum(days[:, 1], 0.0), np.maximum(days[:, 2], 0.0)])


def simulate(daily, rules: RuleSet, size: float = 1.0, months: int = 12, paths: int = 1000, block: int = 5, seed: int = 0,
             funded_size: float | None = None, full_payouts: bool = False, stop_after_last: bool = False, own_stop: float | None = None,
             haircut: float = 0.0, own_limit: float = 1000.0, max_evaluations: int | None = None) -> dict:
    """Runs `paths` resampled futures of `months` (21 trading days each) through the whole business: buy an evaluation,
    buy another after a failure, trade the funded account after a pass, take payouts, start over when it is lost.

    daily: a Series of daily P&L, or the frame from daily_extremes(result) so intraday limits see intraday swings.
    size:  multiplier applied to the P&L (contracts per signal).
    funded_size: a different multiplier once the account is funded (None = size).
    full_payouts: wait for the firm's largest payout. stop_after_last: do not start over after the last payout.
    own_stop, haircut: see _prepare.
    own_limit: p_own_over is the chance that the fees paid before payouts cover them come to more than this.
    max_evaluations: stop when this many evaluations were bought (None = buy another after every failure)."""
    if rules.eval_fee is None:
        raise ValueError(f"enter the evaluation price of {rules.name} (eval_fee) first: {rules.fee_note}")
    ev, fu = _prepare(daily, size, own_stop, haircut), _prepare(daily, size if funded_size is None else funded_size, own_stop, haircut)
    if len(ev) < 20:
        raise ValueError("need at least 20 days of history")
    horizon, rng = months * 21, np.random.default_rng(seed)
    cash, first_pay, attempts, passes, pass_days, funded_lost, funded_n, payouts, fees_all, own_all = [], [], 0, 0, [], 0, 0, [], [], []
    for _ in range(paths):
        idx = _resample(np.arange(len(ev)), horizon, block, rng)
        t, money, fees, first, n_pay, again, own, bought = 0, 0.0, 0.0, None, 0, False, 0.0, 0
        while t < horizon and (max_evaluations is None or bought < max_evaluations):
            bought += 1
            e = evaluate(ev[idx[t:]], rules, again)
            fees += e["fees"]
            own = max(own, fees - money)
            if e["outcome"] == "unfinished":
                break
            attempts += 1
            t += e["days"]
            again = e["outcome"] == "fail"
            if again:
                continue
            passes += 1
            pass_days.append(e["days"])
            f = funded(fu[idx[t:]], rules, full_payouts)
            funded_n += 1
            funded_lost += f["lost"]
            money += f["paid"]
            n_pay += f["payouts"]
            if first is None and f["first_payout_day"] is not None:
                first = t + f["first_payout_day"]
            t += f["days"]
            if f["finished"] and stop_after_last:
                break
        cash.append(money - fees)
        own_all.append(own)
        fees_all.append(fees)
        payouts.append(n_pay)
        first_pay.append(first)
    cash, own_all, got = np.array(cash), np.array(own_all), [d for d in first_pay if d is not None]
    return {
        "rules": rules.name, "size": size, "funded_size": size if funded_size is None else funded_size, "months": months, "paths": paths,
        "pass_rate": passes / attempts if attempts else 0.0, "median_days_to_pass": float(np.median(pass_days)) if pass_days else None,
        "attempts_per_path": attempts / paths, "funded_loss_rate": funded_lost / funded_n if funded_n else None,
        "p_payout": len(got) / paths, "median_days_to_first_payout": float(np.median(got)) if got else None,
        "mean_payouts": float(np.mean(payouts)), "mean_fees": float(np.mean(fees_all)),
        "cash_mean": float(cash.mean()), "cash_median": float(np.median(cash)), "cash_p10": float(np.percentile(cash, 10)), "cash_p90": float(np.percentile(cash, 90)),
        "p_net_loss": float((cash < 0).mean()), "worst_case_fees": float(max(fees_all)),
        "own_median": float(np.median(own_all)), "own_p95": float(np.percentile(own_all, 95)), "p_own_over": float((own_all > own_limit).mean()),
    }


class _Slot:
    """One place for an account in plan(): an evaluation, the funded account after it, and the next evaluation when it is lost.
    The rules are those of evaluate() and funded(), one day at a time. pay(fee) says whether the money for a fee is there; while
    it is not, the account waits."""

    def __init__(self, rules: RuleSet, full: bool, due: float):
        self.rules, self.full, self.ended = rules, full, False
        self._buy(due)

    def _buy(self, due):
        self.due, self.is_funded = due, False
        r = self.rules
        self.st = _Stage(r.account_size, r.drawdown_type, r.max_drawdown, r.drawdown_lock, r.daily_loss_limit, r.daily_loss_fails)
        self.k, self.traded, self.best = 0, 0, 0.0

    def _fund(self):
        r = self.rules
        self.is_funded = True
        self.st = _Stage(r.account_size, r.funded_drawdown_type or r.drawdown_type, r.funded_max_drawdown or r.max_drawdown,
                         r.funded_drawdown_lock if r.funded_drawdown_lock is not None else r.drawdown_lock,
                         r.funded_daily_loss_limit if r.funded_daily_loss_limit is not None else r.daily_loss_limit, r.daily_loss_fails)
        self.wins, self.since, self.best, self.payouts, self.base = 0, 0, 0.0, 0, r.account_size

    def day(self, ev, fu, pay) -> float:
        """Applies a day and returns the payout received on it."""
        r, again = self.rules, _reset_price(self.rules)
        if self.due:
            if not pay(self.due):
                return 0.0
            self.due = 0.0
        if not self.is_funded:
            self.k += 1
            if r.eval_fee_monthly and self.k > 1 and (self.k - 1) % 21 == 0:
                self.due = r.eval_fee
                if not pay(self.due):
                    self._buy(r.eval_fee)                  # the subscription ran out, so the attempt is over
                    return 0.0
                self.due = 0.0
            before = self.st.bal
            lost, _ = self.st.day(*ev)
            if lost:
                self._buy(again)
                return 0.0
            self.traded += bool(ev[0] or ev[1] or ev[2])
            self.best = max(self.best, self.st.bal - before)
            profit = self.st.bal - r.account_size
            if profit >= r.profit_target and self.traded >= r.min_trading_days and (r.consistency is None or self.best <= r.consistency * profit):
                self._fund()
                self.due = r.activation_fee
                if self.due and pay(self.due):
                    self.due = 0.0
            elif r.eval_max_days is not None and self.k >= r.eval_max_days:
                self._buy(again)
            return 0.0
        before = self.st.bal
        lost, _ = self.st.day(*fu)
        if lost:
            self._buy(r.eval_fee)
            return 0.0
        got = self.st.bal - before
        self.since += 1
        self.wins += got >= r.winning_day_amount and got > 0
        self.best = max(self.best, got)
        amount = _payout(r, self.st.bal - r.account_size, self.st.bal - self.base, self.best, self.wins, self.since, self.payouts, self.full)
        limit = self.st.floor if r.payout_moves_limit is None else max(self.st.floor, r.account_size + r.payout_moves_limit)
        if not amount or self.st.bal - amount <= limit:
            return 0.0
        self.st.bal -= amount
        self.st.fix(limit, r.payout_moves_limit is not None)
        self.payouts += 1
        self.wins, self.since, self.best, self.base = 0, 0, 0.0, self.st.bal
        self.ended = r.max_payouts is not None and self.payouts >= r.max_payouts
        return amount * r.profit_split


def _reset_price(rules: RuleSet) -> float:
    return rules.eval_fee if rules.reset_fee is None else rules.reset_fee


def plan_path(ev: np.ndarray, fu: np.ndarray, rules: RuleSet, accounts: int = 3, share: float = 0.5, kept: float = 2.0, own_limit: float = 1000.0,
              own_again: bool = False, refill: bool = False, full_payouts: bool = False) -> dict:
    """One sequence of days (n x 3 arrays at the evaluation size and at the funded size) for a set of accounts that all copy
    the same trades. The first evaluation is paid with your own money. `share` of every payout goes into a reserve until it holds the
    price of one evaluation plus `kept` evaluations for each account; the rest is yours. Fees come out of the reserve first.
    Your own money pays only until the first payout, up to own_limit, and with own_again also when no account is left.
    Another account is bought when the reserve holds its price and `kept` evaluations for every account then open."""
    price, slots, refilled = rules.eval_fee, [], 0
    most, m = price * (1 + accounts * kept), {"reserve": 0.0, "own": 0.0, "yours": 0.0, "fees": 0.0, "paid": 0.0}
    first, added, waited, by_month = None, [], False, []

    def pay(fee):
        nonlocal waited
        short = max(0.0, fee - m["reserve"])
        allowed = first is None or (own_again and all(s.ended or s.due for s in slots))
        if short > 1e-9 and not (allowed and m["own"] + short <= own_limit + 1e-9):
            waited = True
            return False
        m["reserve"] = max(0.0, m["reserve"] - fee)
        m["own"] += short if short > 1e-9 else 0.0
        m["fees"] += fee
        return True

    slots.append(_Slot(rules, full_payouts, price))
    for j in range(len(ev)):
        for s in slots:
            if s.ended:
                continue
            got = s.day(ev[j], fu[j], pay)
            if got:
                put = min(share * got, max(0.0, most - m["reserve"]))
                m["reserve"] += put
                m["yours"] += got - put
                m["paid"] += got
                first = first or j + 1
        n_open = sum(not s.ended for s in slots)
        if (n_open if refill else len(slots)) < accounts and m["reserve"] >= price * (1 + (n_open + 1) * kept) - 1e-9 and pay(price):
            slots.append(_Slot(rules, full_payouts, 0.0))
            added.append(j + 1)
        if (j + 1) % 21 == 0:
            by_month.append((m["yours"] - m["own"], m["reserve"], sum(not s.ended and not s.due for s in slots)))
    return {**m, "first": first, "added": added, "waited": waited, "stuck": any(s.due and not s.ended for s in slots), "months": by_month}


def plan(daily, rules: RuleSet, size: float = 1.0, funded_size: float | None = None, months: int = 24, paths: int = 500, block: int = 5, seed: int = 0,
         own_stop: float | None = None, haircut: float = 0.0, **choices) -> dict:
    """plan_path() on many possible futures. choices: accounts, share, kept, own_limit, own_again, refill, full_payouts."""
    if rules.eval_fee is None:
        raise ValueError(f"enter the evaluation price of {rules.name} (eval_fee) first: {rules.fee_note}")
    ev, fu, rng = _prepare(daily, size, own_stop, haircut), _prepare(daily, size if funded_size is None else funded_size, own_stop, haircut), np.random.default_rng(seed)
    out = []
    for _ in range(paths):
        idx = _resample(np.arange(len(ev)), months * 21, block, rng)
        out.append(plan_path(ev[idx], fu[idx], rules, **choices))
    yours, own = np.array([o["yours"] - o["own"] for o in out]), np.array([o["own"] for o in out])
    first = [o["first"] for o in out if o["first"] is not None]
    return {"cash_mean": float(yours.mean()), "cash_median": float(np.median(yours)), "p_net_loss": float((yours < 0).mean()), "own_mean": float(own.mean()), "own_p95": float(np.percentile(own, 95)),
            "p_waited": float(np.mean([o["waited"] for o in out])), "p_payout": len(first) / paths, "median_days_to_first_payout": float(np.median(first)) if first else None,
            "reserve_mean": float(np.mean([o["reserve"] for o in out])), "accounts_mean": float(np.mean([o["months"][-1][2] for o in out]))}


def size_sweep(daily, rules: RuleSet, sizes=(1, 2, 3, 4, 5), **kwargs) -> pd.DataFrame:
    """simulate() at several sizes. Look for a plateau: sizes where cash stays near its best while the chance of a net
    loss stays low. A single peak next to a cliff is a sizing accident, not a plan."""
    keep = ["size", "pass_rate", "median_days_to_pass", "funded_loss_rate", "p_payout", "median_days_to_first_payout", "cash_mean", "cash_median", "cash_p10", "p_net_loss", "mean_fees", "own_p95"]
    return pd.DataFrame([{k: v for k, v in simulate(daily, rules, size=s, **kwargs).items() if k in keep} for s in sizes])[keep]
