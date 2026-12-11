import json

import numpy as np
import pytest

from futures_workbench import research, strategies, synth
from futures_workbench.strategies import examples

GRID = {"range_minutes": [5, 15, 30], "target_r": [1.0, 2.0], "entry_until": ["10:30", "12:00"]}


@pytest.fixture(scope="module")
def bars():
    return synth.generate("SYNES", "2022-01-03", "2023-12-29")


def test_ledger_chain(tmp_path):
    led = research.Ledger(str(tmp_path / "sub" / "l.jsonl"))
    assert led.entries() == [] and led.verify() == []
    for i in range(4):
        led.record("trial", {"family": "a" if i % 2 else "b", "n": i})
    assert led.verify() == [] and [e["seq"] for e in led.entries()] == [1, 2, 3, 4]
    assert len(led.of("trial", "a")) == 2 and len(led.of("holdout")) == 0
    lines = open(led.path).read().splitlines()
    edited = json.loads(lines[1])
    edited["n"] = 99                                                       # improve a result after the fact
    open(led.path, "w").write("\n".join([lines[0], json.dumps(edited), lines[2], lines[3]]) + "\n")
    assert any("entry 2: content was changed" in p for p in led.verify())
    open(led.path, "w").write("\n".join([lines[0], lines[2], lines[3]]) + "\n")   # delete a bad trial
    problems = led.verify()
    assert any("removed" in p for p in problems) and any("does not follow" in p for p in problems)


def test_fingerprint(bars):
    a = bars.head(5000)
    assert research.fingerprint(a) == research.fingerprint(a.copy())
    b = a.copy()
    b.loc[17, "close"] += 0.25
    assert research.fingerprint(a) != research.fingerprint(b) and len(research.fingerprint(a)) == 16


def test_research_window_never_reaches_the_holdout(bars, tmp_path):
    study = research.Study(str(tmp_path / "s.jsonl"), holdout_start="2023-07-01")
    r = study.run(examples.OpeningRangeBreakout(), bars)
    assert str(r.trades["exit_session"].max()) < "2023-07-01" and r.meta["window"] == "research"
    e = study.ledger.entries()[-1]
    assert e["kind"] == "trial" and e["family"] == "orb" and e["last_session"] == "2023-06-30" and e["params"]["range_minutes"] == 15
    assert e["trades"] == len(r.trades) and e["costs"] == [2.0, 1.0, 1.0, 1.0]
    with pytest.raises(ValueError):
        research.Study(str(tmp_path / "t.jsonl")).open_holdout(examples.OpeningRangeBreakout(), bars)


def test_selection_on_noise_is_caught(bars, tmp_path):
    """The point of the workbench: a sweep on data with no edge produces a 'best' variant, and the report card refuses it."""
    study = research.Study(str(tmp_path / "s.jsonl"), holdout_start="2023-07-01")
    sweep = study.sweep(examples.OpeningRangeBreakout, GRID, bars)
    assert len(sweep.table) == 12 and study.n_trials("orb") == 12 and sweep.daily.shape[1] == 12
    best = sweep.table.loc[sweep.best()]
    assert best["sharpe"] == sweep.table["sharpe"].max()
    params = sweep.best_params()
    assert set(params) == set(GRID) and isinstance(params["range_minutes"], int)
    strat = examples.OpeningRangeBreakout(**params)
    result = study.run(strat, bars)                                        # the rerun is a 13th trial
    card = study.report(result)
    assert card["n_trials"] == 13 and card["window"] == "research"
    assert card["dsr"] < 0.95 and card["dsr"] <= card["psr"]
    assert card["luck_sharpe_annual"] > 0
    assert any("deflated Sharpe" in f for f in card["flags"])
    assert 0.0 <= sweep.pbo(8)["pbo"] <= 1.0
    text = research.card_text(card)
    assert "trials recorded for 'orb'      13" in text and "! deflated Sharpe" in text
    # a result that never went through the study is flagged
    loose = strategies.run(strat, study.research_bars(bars))
    assert any("not in the ledger" in f for f in study.report(loose, "orb")["flags"])


def test_holdout_is_counted(bars, tmp_path):
    study = research.Study(str(tmp_path / "s.jsonl"), holdout_start="2023-07-01")
    strat = examples.MovingAverageCross()
    study.run(strat, bars)
    first = study.open_holdout(strat, bars, note="first look")
    assert first.meta["look"] == 1 and first.meta["preregistered"] is False
    assert str(first.trades["entry_session"].min()) >= "2023-07-01"
    study.preregister("sma_cross", "30/120 cross, 40 tick stop", criteria="holdout Sharpe above 0.5", params=strat.params)
    second = study.open_holdout(strat, bars)
    assert second.meta["look"] == 2 and second.meta["preregistered"] is True
    kinds = [e["kind"] for e in study.ledger.entries()]
    assert kinds == ["trial", "holdout", "preregistration", "holdout"]
    assert study.ledger.entries()[1]["research_trials"] == 1
    card = study.report(study.run(strat, bars))
    assert any("holdout has been opened 2 time(s)" in f for f in card["flags"])
    assert study.ledger.verify() == []


def test_report_handles_thin_results(bars, tmp_path):
    study = research.Study(str(tmp_path / "s.jsonl"))
    few = bars[bars["session"] <= bars["session"].iat[0]]
    r = study.run(examples.MovingAverageCross(), few)
    card = study.report(r)
    assert card["psr"] is None and card["dsr"] is None and any("trades" in f for f in card["flags"])
    assert "n/a" in research.card_text(card)


def test_cli_sweep_and_ledger(tmp_path, capsys):
    from futures_workbench import cli, data
    path, led = str(tmp_path / "bars.csv.gz"), str(tmp_path / "study.jsonl")
    data.save(synth.generate("SYNES", "2023-01-02", "2023-06-30"), path)
    args = ["sweep", "--data", path, "--strategy", "orb", "--grid", "range_minutes=5,15", "--grid", "target_r=1,2", "--ledger", led, "--holdout-start", "2023-05-01", "--pbo-splits", "4"]
    assert cli.main(args) == 0
    text = capsys.readouterr().out
    assert "trials recorded for 'orb'      5" in text and "probability of backtest overfitting" in text
    assert cli.main(args) == 0                                             # running it again is ten trials, not five
    assert "trials recorded for 'orb'      10" in capsys.readouterr().out
    assert cli.main(["ledger", led]) == 0
    assert "10 entries; chain intact" in capsys.readouterr().out
    lines = open(led).read().splitlines()
    open(led, "w").write("\n".join(lines[1:]) + "\n")
    assert cli.main(["ledger", led]) == 1
