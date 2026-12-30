import itertools
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from futures_workbench import strategies, synth
from futures_workbench.strategies import builder as B


@pytest.fixture(scope="module")
def bars():
    return synth.generate("SYNES", "2022-01-03", "2022-03-31", 7)


@pytest.mark.parametrize("entry", list(B.ENTRIES))
def test_every_entry_trades_inside_its_hours_and_uses_the_past_only(bars, entry):
    s = B.from_choices("t", {"entry": entry, "minutes": 30, "stop_unit": "percent", "stop": 25, "trades_a_day": 2, "start": "10:00", "entry_until": "14:00", "exit_at": "15:00"})
    r = strategies.run(s, bars)
    assert r.metrics()["trades"] > 10
    entry_at, exit_at = (r.trades[k].dt.tz_convert("America/New_York") for k in ("entry_ts", "exit_ts"))
    minute = lambda t: t.dt.hour * 60 + t.dt.minute
    assert minute(entry_at).min() >= 600 and minute(entry_at).max() <= 840 and minute(exit_at).max() <= 900
    assert r.trades.groupby(entry_at.dt.date).size().max() <= 2
    assert strategies.check_causal(s, bars) == []


def test_direction_days_and_trend(bars):
    base = {"entry": "new high or low", "minutes": 60}
    long = strategies.run(B.from_choices("t", {**base, "direction": "long", "days": "Mon Wed"}), bars).trades
    assert set(long["side"]) == {1} and set(long["entry_ts"].dt.tz_convert("America/New_York").dt.dayofweek) == {0, 2}
    every, trend = (len(strategies.run(B.from_choices("t", {**base, "trend_days": n}), bars).trades) for n in (0, 10))
    assert 0 < trend < every


@pytest.mark.parametrize("bad", [{"entry": "magic"}, {"stop": 0}, {"minutes": "many"}, {"start": "25:00"}, {"start": "12:00", "entry_until": "11:00"}, {"exit_at": "17:30"},
                                 {"days": ""}, {"entry": "average cross", "minutes": 10, "fast_minutes": 10}, {"direction": "up"}, {"color": "red"}])
def test_choices_that_make_no_sense_are_refused(bad):
    with pytest.raises(ValueError):
        B.from_choices("t", bad)


def test_the_file_it_writes_is_the_same_strategy(bars):
    s = B.from_choices('A "quoted" \\ name', {"entry": "stretched price", "minutes": 45, "stretch": 1.5})
    space = {}
    exec(B.source(s), {"__name__": "made"}, space)
    made = next(v for k, v in space.items() if isinstance(v, type) and k != "BuiltStrategy")()
    assert made.name == s.name and made.params == s.params and made.orders(bars).equals(s.orders(bars))


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_page_describes_a_strategy_in_the_same_words(tmp_path):
    app = (Path(B.__file__).parents[1] / "ui" / "static" / "app.js").read_text(encoding="utf-8")
    fn = re.search(r"^function describe\(s\).*?^}", app, re.S | re.M).group(0)
    made = [B.from_choices("t", {"entry": e, "direction": d, "stop_unit": u, "stop": 12.5, "target_r": t, "max_minutes": m, "trades_a_day": 1 + bool(m), "trend_days": m, "days": "Mon Fri" if m else "Mon Tue Wed Thu Fri"})
            for e, d, u, t, m in itertools.product(B.ENTRIES, ("both", "long", "short"), ("points", "percent"), (0, 1.5), (0, 20))]
    (tmp_path / "in.json").write_text(json.dumps([s.params for s in made]))
    (tmp_path / "run.js").write_text(fn + "\nconsole.log(JSON.stringify(JSON.parse(require('fs').readFileSync(process.argv[2])).map(describe)))")
    out = json.loads(subprocess.run(["node", str(tmp_path / "run.js"), str(tmp_path / "in.json")], capture_output=True, text=True, check=True).stdout)
    assert out == [B.describe(s) for s in made]
