"""Own money, payout choices, several copied accounts, and strategies added up minute by minute."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from futures_workbench import account as A
from futures_workbench import engine, firms, synth
from futures_workbench.strategies import shared
from tests.test_account import EOD, _history, rules

NEVER = {"own_limit": 1e12, "own_again": True}


def frame(rows, start="2026-01-05"):
    return pd.DataFrame(rows, columns=["net", "low", "high"], index=pd.bdate_range(start, periods=len(rows)).date, dtype=float)


def test_own_money_is_the_deepest_point_before_payouts_cover_the_fees():
    lose = A.simulate(frame([(-1000, -1000, 0)] * 30), rules(eval_fee=100), months=1, paths=5)
    assert lose["own_median"] == lose["mean_fees"] == 1100 and lose["p_own_over"] == 1.0                 # ten failures in 21 days, and the eleventh evaluation
    assert A.simulate(frame([(-1000, -1000, 0)] * 30), rules(eval_fee=100), months=1, paths=5, own_limit=1100)["p_own_over"] == 0
    win = A.simulate(frame([(3000, 0, 3000)] * 30), rules(eval_fee=100, drawdown_type="static"), months=6, paths=5)
    assert win["own_p95"] == 100 and win["cash_mean"] > 0


def test_waiting_for_the_largest_payout_and_stopping_after_the_last():
    r = rules(drawdown_type="static", payout_cap=1000, max_payouts=2)
    days = np.array([[600, 0, 600]] * 8, float)
    soon, full = A.funded(days, r), A.funded(days, r, full_payouts=True)
    assert soon["paid"] == 1200 and soon["days"] == 2 and full["paid"] == 2000 and full["days"] == 4
    h = frame([(1500, 0, 1500)] * 30)
    once, on = A.simulate(h, r, months=6, paths=5, stop_after_last=True), A.simulate(h, r, months=6, paths=5)
    assert once["mean_payouts"] == 2 and on["mean_payouts"] > 10


def test_an_own_stop_and_a_worse_future():
    h = frame([(500, -200, 600), (-900, -1200, 0)] * 15)
    d = A._prepare(h, 2, own_stop=1000)
    assert d[1].tolist() == [-1000, -1000, 0] and d[0].tolist() == [1000, -400, 1200]
    good = frame([(300, 0, 300), (-100, -100, 0)] * 15)
    assert A._prepare(good, 1, haircut=0.5)[:, 0].mean() == pytest.approx(50)


@pytest.mark.parametrize("name", ["LucidFlex 50K", "EOD"])
def test_one_account_without_money_limits_is_the_account_simulator(name):
    r = EOD if name == "EOD" else A.RuleSet(**{**firms.RULES[name].__dict__, "max_payouts": None})
    r = A.RuleSet(**{**r.__dict__, "activation_fee": 50.0, "eval_fee": 120.0, "reset_fee": 80.0})
    h = _history(mean=150, sd=500)
    single = A.simulate(h, r, size=2, funded_size=1, months=12, paths=60)
    one = A.plan(h, r, size=2, funded_size=1, months=12, paths=60, accounts=1, share=0.0, kept=0, **NEVER)
    assert one["cash_mean"] == pytest.approx(single["cash_mean"]) and one["p_payout"] == single["p_payout"] and one["p_waited"] == 0


def test_accounts_are_added_from_the_reserve_only():
    r = rules(drawdown_type="static", eval_fee=100, payout_cap=1000)
    days = np.array([[1000, 0, 1000]] * 42, float)
    out = A.plan_path(days, days, r, accounts=3, share=0.5, kept=2, own_limit=100)
    assert out["own"] == 100 and len(out["added"]) == 2 and not out["waited"] and out["months"][-1][2] == 3
    assert out["yours"] + out["reserve"] - out["own"] == pytest.approx(out["paid"] - out["fees"])
    assert A.plan_path(days, days, r, accounts=3, share=0.0, kept=2, own_limit=100)["added"] == []        # nothing is set aside
    bad = np.array([[-1000, -1000, 0]] * 42, float)
    stuck = A.plan_path(bad, bad, r, accounts=3, own_limit=250)
    assert stuck["own"] == 200 and stuck["waited"] and stuck["stuck"] and stuck["paid"] == 0


def test_two_strategies_are_added_up_through_the_day():
    day = pd.Timestamp("2026-01-05").date()
    a, b = frame([(100, -300, 100)]), frame([(50, -400, 50)])
    pa = {"minutes": 1, "days": {str(day): [900, 0, 100, 100, [-300, 400]]}}                              # -300, then +100
    pb = {"minutes": 1, "days": {str(day): [901, 0, 50, 50, [-400, 450]]}}                                # -400 one minute later
    assert A.combined_low([(1, a, pa), (1, b, pb)], [day]).tolist() == [-300]                             # -300, then 100 - 400
    assert A.combined_low([(1, a, None), (1, b, pb)], [day]).tolist() == [-700]                           # without minutes: its low all day
    assert A.combined_low([(2, a, pa), (1, b, pb)], [day]).tolist() == [-600]


@pytest.fixture(scope="module")
def result():
    bars = synth.generate("SYNES", "2022-01-03", "2022-03-31", 7)
    s = shared.BUILT_IN["sma_cross"]()
    return engine.simulate(bars, s.orders(bars), engine.INSTRUMENTS["SYNES"]), bars


def test_minutes_of_a_backtest_agree_with_its_daily_low(result):
    res, bars = result
    daily, paths = A.daily_extremes(res), A.day_paths(res, bars, 1)
    traded = daily[(daily != 0).any(axis=1)]
    assert len(paths["days"]) == len(traded) > 20
    low = A.combined_low([(1, daily, paths)], traded.index)
    assert (low >= traded["low"].to_numpy() - 1.01).all() and np.abs(low - traded["low"].to_numpy()).max() < 2     # whole dollars, rounded down
    assert all(abs(row[3] - daily["net"][pd.Timestamp(d).date()]) <= 1 for d, row in paths["days"].items())


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_page_gives_the_same_plan_and_the_same_lows(tmp_path):
    rng = np.random.default_rng(8)
    n = 399
    net = rng.normal(180, 600, n).round(2)
    d = np.column_stack([net, np.minimum(net, 0) - rng.exponential(150, n).round(2), np.maximum(net, 0) + 50])
    sets = [r if r.eval_fee is not None else A.RuleSet(**{**r.__dict__, "eval_fee": 100.0}) for r in firms.RULES.values()] + [EOD, rules(eval_fee=100, eval_fee_monthly=True, reset_fee=40, activation_fee=30)]
    plans = [dict(accounts=3, share=0.5, kept=2, own_limit=600, own_again=False, refill=False, full_payouts=True), dict(accounts=2, share=1.0, kept=1, own_limit=1500, own_again=True, refill=True, full_payouts=False)]
    dates = [str(x) for x in pd.bdate_range("2024-01-01", periods=60).date]
    parts = []
    for k in range(3):
        low = -rng.exponential(200, 60).round(2)
        paths = None if k == 2 else {"minutes": 5 - 4 * k, "days": {x: [int(rng.integers(0, 200)), 0, 30, 30, [int(v) for v in rng.integers(-60, 60, 30)]] for x in dates[: 50 + k]}}
        parts.append({"size": k + 1, "data": {"dates": dates, "low": low.tolist()}, "paths": paths})
    (tmp_path / "in.json").write_text(json.dumps({"rules": [json.loads(r.to_json()) for r in sets], "d": d.T.tolist(), "plans": plans, "parts": parts, "dates": dates}))
    (tmp_path / "run.js").write_text("""const F=require(process.argv[2]),x=JSON.parse(require('fs').readFileSync(process.argv[3])),d={net:x.d[0],low:x.d[1],high:x.d[2]},p=[...Array(d.net.length).keys()];
const out=[];for(const r of x.rules)for(const o of x.plans){const q={accounts:o.accounts,share:o.share,kept:o.kept,ownLimit:o.own_limit,ownAgain:o.own_again,refill:o.refill,full:o.full_payouts,ownStop:900,haircut:0.1};
out.push(F.planPath(F.prepare(d,2,q),F.prepare(d,1,q),p,r,q));}
const s=x.rules.map(r=>F.simulate(d,r,[p],2,1,false,{ownStop:900,haircut:0.1,full:true,stop:true})).concat(x.rules.map(r=>F.simulate(d,r,[p],2,1,false,{tries:2})));console.log(JSON.stringify([out,F.combinedLow(x.parts,x.dates),s]));""")
    core = Path(A.__file__).parent / "ui" / "static" / "core.js"
    got, low, single = json.loads(subprocess.run(["node", str(tmp_path / "run.js"), str(core), str(tmp_path / "in.json")], capture_output=True, text=True, check=True).stdout)
    f = pd.DataFrame(d, columns=["net", "low", "high"])
    ev, fu, i = A._prepare(f, 2, 900, 0.1), A._prepare(f, 1, 900, 0.1), 0
    for r in sets:
        for o in plans:
            want = A.plan_path(ev, fu, r, **o)
            want["months"] = [pytest.approx(list(m)) for m in want["months"]]
            for k, v in want.items():
                assert got[i][k] == (pytest.approx(v) if isinstance(v, float) else v), (r.name, k)
            i += 1
    assert sum(g["paid"] > 0 for g in got) > 20 and any(g["added"] for g in got) and any(g["stuck"] for g in got)
    index = [pd.Timestamp(x).date() for x in dates]
    assert low == pytest.approx(A.combined_low([(p["size"], pd.DataFrame({"low": p["data"]["low"]}, index=index), p["paths"]) for p in parts], index).tolist())
    A_resample, A._resample = A._resample, lambda days, *a: days[:n]
    try:
        some = dict(own_stop=900, haircut=0.1, full_payouts=True, stop_after_last=True)
        for r, s, how in [(r, s, some) for r, s in zip(sets, single)] + [(r, s, dict(max_evaluations=2)) for r, s in zip(sets, single[len(sets):])]:
            w = A.simulate(f, r, size=2, funded_size=1, months=19, paths=1, **how)
            assert s["own"] == pytest.approx(w["own_median"]) and s["mean"] == pytest.approx(w["cash_mean"])
    finally:
        A._resample = A_resample


def test_a_limit_on_the_number_of_evaluations():
    lose = frame([(-1000, -1000, 0)] * 30)
    assert A.simulate(lose, rules(eval_fee=100), months=1, paths=5, max_evaluations=1)["mean_fees"] == 100
    assert A.simulate(lose, rules(eval_fee=100), months=1, paths=5, max_evaluations=3)["mean_fees"] == 300


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_search_keeps_to_its_limits(tmp_path):
    core = Path(A.__file__).parent / "ui" / "static" / "core.js"
    rng = np.random.default_rng(4)
    items = [{"key": str(k), "net": n.tolist(), "low": np.minimum(n, 0).tolist(), "high": np.maximum(n, 0).tolist()} for k, n in enumerate(rng.normal(140, 450, (3, 700)))]
    (tmp_path / "in.json").write_text(json.dumps({"items": items, "rules": json.loads(firms.RULES["LucidFlex 50K"].to_json())}))
    (tmp_path / "run.js").write_text("""const F=require(process.argv[2]),x=JSON.parse(require('fs').readFileSync(process.argv[3])),out=[];
for(const [months,tries,loss] of [[6,0,.4],[24,0,.4],[12,1,.6]]){const s=F.search(x.items,x.rules,{loss,pay:.3,days:200,own:1500,sizes:[1,2],most:3,months,tries});let r;do r=s(500);while(!r.done);out.push(r.best.map(b=>[b.inside,b.early.pLoss,b.early.pPayout,b.early.ownHigh,b.early.fees,b.early.attempts]));}
console.log(JSON.stringify(out));""")
    short, long_, once = json.loads(subprocess.run(["node", str(tmp_path / "run.js"), str(core), str(tmp_path / "in.json")], capture_output=True, text=True, check=True).stdout)
    for best, loss in ((short, 0.4), (long_, 0.4), (once, 0.6)):
        assert best and all((b[1] <= loss and b[2] >= 0.3 and b[3] <= 1500) or not b[0] for b in best)
    assert max(b[4] for b in once) == firms.RULES["LucidFlex 50K"].eval_fee and max(b[5] for b in once) <= 1 < min(b[5] for b in long_)
