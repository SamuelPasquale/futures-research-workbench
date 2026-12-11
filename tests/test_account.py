import json

import numpy as np
import pandas as pd
import pytest

from futures_workbench import account as A
from futures_workbench.account import RuleSet


def rules(**kw):
    base = dict(name="t", as_of="2026-01-01", source="test", account_size=50_000, profit_target=3_000, max_drawdown=2_000)
    base.update(kw)
    return RuleSet(**base)


def days(*net):
    return A._days(pd.Series(net, dtype=float))


def test_static_limit_never_moves():
    r = rules(drawdown_type="static")
    assert A.evaluate(days(1500, -1900, -1500), r)["outcome"] == "unfinished"        # 50,100 > 48,000
    out = A.evaluate(days(1500, -1900, -1500, -200), r)
    assert out["outcome"] == "fail" and out["days"] == 4 and out["profit"] == -2_000


def test_eod_trailing_follows_closing_balance():
    r = rules(drawdown_type="trailing_eod", drawdown_lock=None)
    out = A.evaluate(days(1500, -1900, -200), r)                                     # floor 49,500 after day 1
    assert out["outcome"] == "fail" and out["days"] == 3


def test_eod_trailing_ignores_intraday_peak_but_intraday_trailing_does_not():
    d = np.array([[500.0, 0.0, 1800.0], [-1700.0, -1700.0, 0.0]])                    # ran up 1,800, closed +500
    assert A.evaluate(d, rules(drawdown_type="trailing_eod"))["outcome"] == "unfinished"
    out = A.evaluate(d, rules(drawdown_type="trailing_intraday"))                    # floor 49,800; 50,500 - 1,700 = 48,800
    assert out["outcome"] == "fail" and out["days"] == 2


def test_intraday_trailing_can_fail_on_the_same_day():
    d = np.array([[-100.0, -300.0, 2_000.0]])                                        # floor rises to 50,000; close 49,900
    assert A.evaluate(d, rules(drawdown_type="trailing_intraday", drawdown_lock=None))["outcome"] == "fail"


def test_lock_stops_the_trailing_limit():
    locked, free = rules(drawdown_lock=0.0), rules(drawdown_lock=None)
    d = days(2500, -2400)                                                            # floor would be 50,500; lock holds 50,000
    assert A.evaluate(d, locked)["outcome"] == "unfinished"
    assert A.evaluate(d, free)["outcome"] == "fail"


def test_daily_loss_limit_fails_or_stops_the_day():
    d = days(-1200, 100)
    out = A.evaluate(d, rules(daily_loss_limit=1_000, daily_loss_fails=True))
    assert out["outcome"] == "fail" and out["days"] == 1 and out["profit"] == -1_000
    out = A.evaluate(d, rules(daily_loss_limit=1_000, daily_loss_fails=False))
    assert out["outcome"] == "unfinished" and out["profit"] == -900                  # day capped at -1,000


def test_pass_needs_target_days_and_consistency():
    assert A.evaluate(days(3000), rules())["outcome"] == "pass"
    assert A.evaluate(days(3000), rules(min_trading_days=3))["outcome"] == "unfinished"
    out = A.evaluate(days(3000, 0, 10, 10), rules(min_trading_days=3))
    assert out["outcome"] == "pass" and out["days"] == 4                             # the flat day is not a trading day
    r = rules(consistency=0.5)
    assert A.evaluate(days(2500, 600), r)["outcome"] == "unfinished"                 # 2,500 is 81% of 3,100
    assert A.evaluate(days(2500, 600, 1000, 900), r)["outcome"] == "pass"            # 2,500 is 50% of 5,000


def test_fees_time_limit_and_activation():
    r = rules(eval_fee=100, eval_fee_monthly=True, activation_fee=80)
    assert A.evaluate(days(*[10] * 43), r)["fees"] == 300                            # days 1, 22 and 43
    assert A.evaluate(days(10, 3000), r)["fees"] == 180
    out = A.evaluate(days(*[10] * 12), rules(eval_max_days=10))
    assert out["outcome"] == "fail" and out["days"] == 10


def test_payouts_respect_minimum_buffer_cap_split_and_interval():
    r = rules(drawdown_type="static", payout_min_profit=1_000, payout_buffer=500, payout_cap=400, profit_split=0.8, payout_interval_days=2)
    out = A.funded(days(900, 200, 0, 0, 0), r)
    # day 2: profit 1,100 -> withdraw 400 (cap), trader keeps 320; day 4: profit 700 < 1,000 -> nothing more
    assert out == {"lost": False, "days": 5, "paid": 320.0, "payouts": 1, "first_payout_day": 2}
    out = A.funded(days(1500, 0, 0, 0), rules(drawdown_type="static", payout_min_profit=500, payout_cap=400, payout_interval_days=2))
    assert out["payouts"] == 2 and out["paid"] == 800


def test_payout_needs_winning_days_and_never_empties_the_account_to_its_limit():
    r = rules(drawdown_type="static", payout_min_winning_days=2, winning_day_amount=200)
    assert A.funded(days(1000, 100, 150), r)["payouts"] == 0
    assert A.funded(days(1000, 100, 250), r)["first_payout_day"] == 3
    locked = rules(drawdown_type="trailing_eod", drawdown_lock=0.0)                  # limit locked at 50,000 after +2,000
    assert A.funded(days(2500), locked)["payouts"] == 0                              # taking all 2,500 would sit on the limit


def test_funded_account_can_be_lost_and_uses_its_own_limits():
    r = rules(funded_max_drawdown=500, funded_drawdown_type="static")
    out = A.funded(days(-100, -450), r)
    assert out["lost"] and out["days"] == 2 and out["paid"] == 0


def test_rule_set_round_trip_and_validation(tmp_path):
    for r in A.EXAMPLES.values():
        assert "not the rules of any firm" in r.source
        path = tmp_path / f"{r.name}.json"
        path.write_text(r.to_json())
        assert RuleSet.load(str(path)) == r
    with pytest.raises(ValueError):
        rules(drawdown_type="weekly")
    with pytest.raises(ValueError):
        rules(profit_split=1.2)
    with pytest.raises(ValueError):
        RuleSet.from_dict({**json.loads(rules().to_json()), "daily_los_limit": 5})


def _history(seed=1, n=400, mean=60.0, sd=400.0):
    return pd.Series(np.random.default_rng(seed).normal(mean, sd, n))


def test_simulation_is_deterministic_and_adds_up():
    h, r = _history(), A.EXAMPLES["example_50k_eod"]
    a, b = A.simulate(h, r, paths=200, seed=3), A.simulate(h, r, paths=200, seed=3)
    assert a == b and a != A.simulate(h, r, paths=200, seed=4)
    assert 0 <= a["pass_rate"] <= 1 and 0 <= a["p_payout"] <= 1 and 0 <= a["p_net_loss"] <= 1
    assert a["cash_p10"] <= a["cash_median"] <= a["cash_p90"]
    assert a["mean_fees"] >= r.eval_fee and a["worst_case_fees"] >= a["mean_fees"]


def test_a_losing_history_only_costs_fees_and_a_strong_one_pays():
    r = A.EXAMPLES["example_50k_eod"]
    bad = A.simulate(_history(mean=-150), r, paths=200)
    assert bad["pass_rate"] < 0.2 and bad["cash_mean"] < 0 and bad["p_net_loss"] > 0.8
    good = A.simulate(_history(mean=300, sd=200), r, paths=200)
    assert good["pass_rate"] > 0.9 and good["p_payout"] > 0.9 and good["cash_median"] > 0


def test_size_sweep_and_short_history():
    table = A.size_sweep(_history(), A.EXAMPLES["example_50k_static"], sizes=(0.5, 1, 4), paths=100, months=6)
    assert list(table["size"]) == [0.5, 1, 4] and table["funded_loss_rate"].iloc[-1] >= table["funded_loss_rate"].iloc[0]
    with pytest.raises(ValueError):
        A.simulate(pd.Series([1.0] * 5), A.EXAMPLES["example_50k_eod"])


def test_daily_extremes_and_trade_file(tmp_path):
    from futures_workbench import engine, strategies, synth
    from futures_workbench.strategies import examples
    bars = synth.generate("SYNES", "2022-01-03", "2022-03-31", 7)
    result = strategies.run(examples.OpeningRangeBreakout(), bars)
    ex = A.daily_extremes(result)
    assert np.allclose(ex["net"], result.daily) and (ex["low"] <= ex[["net"]].min(axis=1).clip(upper=0)).all() and (ex["high"] >= ex["net"].clip(lower=0)).all()
    assert (ex["low"] < ex["net"]).any()
    path = tmp_path / "trades.csv"
    result.trades.to_csv(path, index=False)
    days_ = A.from_trades(str(path))
    assert abs(days_["net"].sum() - result.trades["net"].sum()) < 1e-6 and len(days_) >= len(ex[ex["net"] != 0])
    plain = tmp_path / "plain.csv"
    result.trades[["exit_ts", "net"]].to_csv(plain, index=False)
    p = A.from_trades(str(plain))
    assert abs(p["net"].sum() - days_["net"].sum()) < 1e-6 and (p["low"] == p["net"].clip(upper=0)).all()
