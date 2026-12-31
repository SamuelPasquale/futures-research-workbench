import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from futures_workbench import account, data, engine, firms, portfolio, sample, stats, synth, workspace as W

STRATEGY = '''
from __future__ import annotations
from dataclasses import dataclass
from futures_workbench import engine

@dataclass
class EveryDay:
    """Buys at a fixed bar."""
    every: int = 1380
    stop_ticks: float = 40.0
    reverse: bool = False
    name: str = "every_day"

    @property
    def params(self):
        return {"every": self.every, "stop_ticks": self.stop_ticks, "reverse": self.reverse}

    def orders(self, bars):
        return engine.make_orders([{"bar": b, "side": -1 if self.reverse else 1, "stop_ticks": self.stop_ticks} for b in range(100, len(bars), self.every)])
'''


@pytest.fixture
def ws(tmp_path):
    return W.Workspace(str(tmp_path / "ws"))


@pytest.mark.parametrize("name", ["../x", "a/b", "a\\b", ".hidden", "", "x" * 90, "a:b", "a\nb", "x."])
def test_names_that_could_leave_the_folder_are_refused(name):
    with pytest.raises(ValueError):
        W.safe_name(name)


def test_strategy_file_is_outlined_without_running_it(tmp_path, ws):
    marker = tmp_path / "ran"
    source = STRATEGY + f"\nopen({str(marker)!r}, 'w').close()\n"
    assert W.outline(source) == ["EveryDay"] and not marker.exists()
    assert ws.add_strategy(source, "mine.py") == ["every_day"] and marker.exists()
    found, files = ws.strategies()
    assert found["every_day"]["file"] == "mine.py" and files == [{"file": "mine.py", "strategies": ["every_day"], "error": None}]
    assert {"orb", "sma_cross", "donchian"} <= set(found)
    with pytest.raises(ValueError, match="already exists"):
        ws.add_strategy(source, "mine.py")


def test_strategy_that_does_not_load_is_not_added_and_a_broken_edit_is_reported(ws):
    with pytest.raises(ValueError, match="line 1"):
        ws.add_strategy("class X(:\n", "bad.py")
    with pytest.raises(ValueError, match="ZeroDivisionError"):
        ws.add_strategy(STRATEGY + "\n1/0\n", "bad.py")
    with pytest.raises(ValueError, match="default"):
        ws.add_strategy(STRATEGY.replace("every: int = 1380", "every: int").replace("    every: int\n", "    every: int\n"), "bad.py")
    assert ws.strategies()[1] == []
    ws.add_strategy(STRATEGY, "good.py")
    Path(ws.path("strategies", "good.py")).write_text(STRATEGY + "\nraise RuntimeError('edited')\n")
    found, files = ws.strategies()
    assert "every_day" not in found and "orb" in found and "edited" in files[0]["error"]


def test_parameters_take_the_type_of_their_default(ws):
    ws.add_strategy(STRATEGY, "mine.py")
    cls = ws.strategies()[0]["every_day"]["cls"]
    assert W.coerce_params(cls, {"every": "60", "stop_ticks": "12", "reverse": "false"}) == {"every": 60, "stop_ticks": 12.0, "reverse": False}
    for bad in ({"every": "1.5"}, {"reverse": "maybe"}, {"other": 1}, {"name": "x"}):
        with pytest.raises(ValueError):
            W.coerce_params(cls, bad)


def test_a_symbol_without_a_specification_needs_one_and_it_is_remembered(ws):
    bars = synth.generate("SYNES", "2024-01-02", "2024-01-05", 7).assign(symbol="ZZTEST")
    try:
        with pytest.raises(ValueError, match="tick size"):
            ws.add_bars(bars, "zz", {})
        assert ws.add_bars(bars, "zz", {"tick": "0.25", "point_value": "50"}) == "zz.csv.gz"
        del engine.INSTRUMENTS["ZZTEST"]
        W.Workspace(ws.root)
        assert engine.INSTRUMENTS["ZZTEST"].point_value == 50.0
        Path(ws.path("data", "instruments.json")).write_text(json.dumps({"ES": {"tick": 1, "point_value": 1}}))
        W.Workspace(ws.root)
        assert engine.INSTRUMENTS["ES"].point_value == 50.0                  # a built-in one is never replaced
    finally:
        engine.INSTRUMENTS.pop("ZZTEST", None)


def _fill(ws):
    for name, (frame, n) in sample.generate("2023-01-02", "2023-12-29").items():
        ws.add_result(name, frame, {"kind": "sample", "source": sample.NOTE, "trades": n, "intraday": True})


def test_portfolio_round_trip_and_protected_results(ws):
    _fill(ws)
    ws.save_portfolio("A", [{"key": "Sample trend", "size": 2}, {"key": "Sample reversal", "size": 0.5}])
    ws.save_portfolio("A", [{"key": "Sample trend", "size": 3}])             # same name: replaced
    assert ws.portfolios() == [{"name": "A", "items": [{"key": "Sample trend", "size": 3.0}]}]
    for items in ([], [{"key": "nope", "size": 1}], [{"key": "Sample trend", "size": 0}], [{"key": "Sample trend", "size": float("nan")}]):
        with pytest.raises(ValueError):
            ws.save_portfolio("B", items)
    with pytest.raises(ValueError, match="used by the portfolio"):
        ws.remove("results", "Sample trend")
    ws.delete_portfolio("A")
    ws.remove("results", "Sample trend")
    assert "Sample trend" not in [r["key"] for r in ws.results()]
    assert len(list(Path(ws.path("removed")).rglob("Sample trend*"))) == 2    # moved, not deleted


def test_saved_result_keeps_the_daily_figures(ws):
    frame, _ = sample.generate("2023-01-02", "2023-03-31")["Sample trend"]
    ws.add_result("x", frame, {"kind": "sample", "trades": 1})
    pd.testing.assert_frame_equal(ws.daily("x"), frame, check_names=False)
    frames, sizes = ws.book([{"key": "x", "size": 2}], "2023-02-01", "2023-02-28")
    assert str(frames["x"].index[0]) == "2023-02-01" and str(frames["x"].index[-1]) == "2023-02-28" and sizes == {"x": 2.0}


def test_book_days_adds_sizes_and_is_cautious_about_the_low():
    a = pd.DataFrame({"net": [100.0, -50], "low": [-20.0, -60], "high": [110.0, 5]}, index=[1, 2])
    b = pd.DataFrame({"net": [-10.0, 30], "low": [-15.0, -5], "high": [0.0, 40]}, index=[2, 3])
    d = W.book_days({"a": a, "b": b}, {"a": 2, "b": 1})
    assert d.loc[1].tolist() == [200, -40, 220] and d.loc[2].tolist() == [-110, -135, 10] and d.loc[3].tolist() == [30, -5, 40]


def test_rule_sets_from_files(ws):
    raw = json.loads(firms.RULES["LucidFlex 50K"].to_json())
    with pytest.raises(ValueError, match="included account"):
        ws.add_rules(raw)
    assert ws.add_rules({**raw, "name": "mine", "as_of": "2026-01-02", "source": "test"}) == "mine"
    assert ws.rules()["mine"].as_of == "2026-01-02"
    with pytest.raises(ValueError):
        ws.add_rules({**raw, "name": "mine2", "nonsense": 1})


def test_sample_results_are_repeatable_and_consistent():
    a, b = sample.generate(), sample.generate()
    for name in sample.SPECS:
        frame = a[name][0]
        pd.testing.assert_frame_equal(frame, b[name][0])
        assert (frame["low"] <= np.minimum(frame["net"], 0)).all() and (frame["high"] >= np.maximum(frame["net"], 0)).all()


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_page_computes_the_same_portfolio_figures_as_the_package(tmp_path):
    """core.js repeats portfolio.py so that changing a size is instant. Here both get the same book, with uneven periods."""
    frames = {k: v[0]["net"] for k, v in sample.generate("2022-01-03", "2023-12-29").items()}
    frames["Sample trend"] = frames["Sample trend"].iloc[100:]
    frames["Sample late day"] = frames["Sample late day"].iloc[:-60]
    sizes = dict(zip(frames, (2, 1, 0.5, 3, 1.25)))
    book = portfolio.combine(frames, sizes)
    core = Path(W.__file__).parent / "ui" / "static" / "core.js"
    items = [{"key": k, "size": sizes[k], "data": {"dates": [str(d) for d in s.index], "net": s.tolist()}} for k, s in frames.items()]
    (tmp_path / "in.json").write_text(json.dumps(items))
    (tmp_path / "run.js").write_text("const F=require(process.argv[2]),b=F.book(JSON.parse(require('fs').readFileSync(process.argv[3])));"
                                     "console.log(JSON.stringify({s:F.summary(b),c:F.components(b),r:F.correlation(b),m:F.monthly(b.dates,b.total),h:F.histogram(b.total)}))")
    out = json.loads(subprocess.run(["node", str(tmp_path / "run.js"), str(core), str(tmp_path / "in.json")], capture_output=True, text=True, check=True).stdout)
    s, close = book.summary(), lambda x, y: x == pytest.approx(y, rel=1e-9, abs=1e-6)
    for js, py in (("net", "net"), ("sharpe", "sharpe"), ("maxDrawdown", "max_drawdown"), ("worstDay", "worst_day"), ("bestDay", "best_day"),
                   ("sessions", "sessions"), ("sumOfDrawdowns", "sum_of_component_drawdowns"), ("meanCorrelation", "mean_pairwise_correlation")):
        assert close(out["s"][js], s[py]), js
    for got, (_, want) in zip(out["c"], book.components().iterrows()):
        assert got["key"] == want["component"]
        for js, py in (("net", "net"), ("sharpe", "sharpe"), ("maxDrawdown", "max_drawdown"), ("share", "share_of_net"), ("corrToRest", "corr_to_rest"),
                       ("onWorstDays", "net_on_worst_days"), ("sharpeWithout", "book_sharpe_without")):
            assert close(got[js], want[py]), (got["key"], js)
    assert np.allclose(np.array(out["r"]), book.correlation().to_numpy(), atol=1e-9)
    assert close(sum(m["net"] for m in out["m"]), s["net"]) and len(out["m"]) == 24
    assert sum(b["count"] for b in out["h"]) == s["sessions"]
    assert stats.sharpe(book.total) != 0


def test_files_saved_on_windows(tmp_path, ws):
    source = STRATEGY.replace("return engine", "x = 1 + \\\n            1\n        return engine").replace("\n", "\r\n")
    assert ws.add_strategy(source, "win.py") == ["every_day"]
    assert Path(ws.path("strategies", "win.py")).read_bytes() == source.encode()       # line endings kept, not doubled
    trades, bars, other = tmp_path / "t.csv", tmp_path / "b.csv", tmp_path / "utf16.csv"
    text = "Exit time,Profit\r\n2024-01-02 15:00,$100.00\r\n2024-01-03 15:00,($50.00)\r\n"
    trades.write_bytes(text.encode("utf-8-sig"))                                       # "CSV UTF-8" as a spreadsheet saves it
    assert portfolio.load_trades(str(trades)).sum() == 50 and account.from_trades(str(trades))["net"].sum() == 50
    bars.write_bytes("ts,open,high,low,close\r\n2024-01-02 15:00,1,2,0,1\r\n".encode("utf-8-sig"))
    assert len(data.import_csv(str(bars), "ES")) == 1
    other.write_bytes(text.encode("utf-16"))
    with pytest.raises(ValueError, match="UTF-8") as e:
        portfolio.load_trades(str(other))
    assert str(tmp_path) not in str(e.value)


def test_a_changed_strategy_replaces_the_old_file_only_when_it_works(ws):
    ws.add_strategy(STRATEGY, "mine.py")
    with pytest.raises((ValueError, SyntaxError)):
        ws.save_strategy(STRATEGY.replace("def orders", "def order_list"), "mine.py")
    assert Path(ws.path("strategies", "mine.py")).read_text() == STRATEGY and "every_day" in ws.strategies()[0]
    assert ws.save_strategy(STRATEGY.replace("1380", "690"), "mine.py") == ["every_day"]
    assert ws.strategies()[0]["every_day"]["cls"]().every == 690


def test_notes_keep_ideas_and_the_status_of_a_strategy(ws):
    ws.save_note("Gap idea", "Idea", "Look at large gaps.")
    ws.save_note("orb", "Testing", "")
    assert ws.notes()["Gap idea"]["note"] == "Look at large gaps." and ws.notes()["orb"]["status"] == "Testing"
    with pytest.raises(ValueError):
        ws.save_note("orb", "Winning", "")
    ws.drop_note("Gap idea")
    assert set(ws.notes()) == {"orb"}


def test_day_paths_make_the_low_of_a_portfolio_exact(ws):
    bars = synth.generate("SYNES", "2022-01-03", "2022-01-28", 7)
    fn = {}
    exec(STRATEGY, fn)
    from futures_workbench import strategies
    runs = [strategies.run(fn["EveryDay"](every=e, reverse=v), bars) for e, v in ((700, False), (900, True))]
    frames, paths = {}, {}
    for i, r in enumerate(runs):
        d = account.daily_extremes(r)
        ws.add_result(f"r{i}", d, {"kind": "backtest", "data": "SYNES_1m.csv.gz", "trades": len(r.trades)}, r.trades, paths=account.day_paths(r, bars))
        frames[f"r{i}"], paths[f"r{i}"] = ws.daily(f"r{i}"), ws.day_paths(f"r{i}")
    sizes = {"r0": 1, "r1": 2}
    apart, exact = W.book_days(frames, sizes), W.book_days(frames, sizes, paths)
    assert all(r["path"] for r in ws.results())
    assert (exact["low"] >= apart["low"] - 1e-6).all() and (exact["low"] <= np.minimum(exact["net"], 0) + 1e-6).all() and (exact["low"] > apart["low"] + 1).any()
    assert ws.day_paths("r0")["minutes"] == 5
    ws.remove("results", "r0")
    assert not (Path(ws.root) / "results" / "r0.path").exists()


def test_trades_and_the_largest_position(ws):
    day = pd.DataFrame({"net": [10.0, 5.0], "low": [0.0, 0.0], "high": [10.0, 5.0]}, index=pd.to_datetime(["2024-01-02", "2024-01-03"]).date)
    a = pd.DataFrame({"session": ["2024-01-02", "2024-01-03"], "side": ["long", "short"], "qty": [1, 2], "entry_time": ["2024-01-02 15:00:00", "2024-01-03 15:00:00"],
                      "exit_time": ["2024-01-02 16:00:00", "2024-01-03 16:00:00"], "net": [10, 5]})
    b = a.assign(entry_time=["2024-01-02 16:00:00", "2024-01-03 15:30:00"], exit_time=["2024-01-02 17:00:00", None])
    ws.add_result("big", day, {"kind": "import", "trades": 2}, a)
    ws.add_result("small", day, {"kind": "import", "trades": 2, "contract": 0.1}, b)
    rows = ws.trades("small")
    assert rows[0]["side"] == "long" and rows[1]["exit_time"] is None and rows[1]["net"] == 5
    # the first day the second trade starts when the first one ends; the second day they overlap
    assert ws.largest_position([{"key": "big", "size": 1}, {"key": "small", "size": 3}])["most"] == pytest.approx(2.6)
    assert ws.trades("big")[0]["day"] == "2024-01-02"


def test_portfolio_notes_and_a_market_comparison(ws):
    ws.add_bars(synth.generate("SYNES", "2022-02-28", "2022-03-31", 7), "bars", {})
    key = ws.add_benchmark("bars.csv.gz")
    d, bars = ws.daily(key), data.load(ws.datasets()["bars.csv.gz"])
    jumps = bars.groupby("session")["contract"].first().ne(bars.groupby("session")["contract"].first().shift()).sum() - 1
    assert jumps == 1 and ws.results()[0]["role"] == "benchmark"
    whole = (bars["close"].iat[-1] - bars["open"].iat[0]) * engine.INSTRUMENTS["SYNES"].point_value
    assert d["net"].sum() != pytest.approx(whole, abs=1)                     # the gap between the two contracts is not a profit
    ws.save_portfolio("p", [{"key": key, "size": 1}], "why")
    assert ws.portfolios()[0]["note"] == "why"
    with pytest.raises(ValueError):
        ws.save_portfolio("p", [{"key": key, "size": 1}], "x" * 5001)


def test_pages_of_your_own(ws):
    folder = Path(ws.root) / "pages" / "my-report"
    folder.mkdir(parents=True)
    assert ws.pages() == []
    (folder / "index.html").write_text("<title>My &amp; report</title>")
    assert ws.pages() == [{"id": "my-report", "title": "My & report"}]
    with pytest.raises(ValueError):
        ws.page_call("my-report", "x", {})
    (folder / "page.py").write_text("def answer(ws, call, args):\n    return [call, args['n'], len(ws.results())]\n")
    assert ws.page_call("my-report", "x", {"n": 2}) == ["x", 2, 0]
    for page, name in (("..", "index.html"), ("my-report", "../notes.json"), ("my-report", "page.py"), ("My", "index.html")):
        with pytest.raises(ValueError):
            ws.page_file(page, name)


def test_the_sample_of_actual_trades_adds_up_to_its_days(tmp_path):
    name, frame, trades, follows = sample.live()
    ws = W.Workspace(str(tmp_path))
    ws.add_result(name, frame, {"kind": "import", "source": "made up", "trades": len(trades), "role": "live", "tracks": follows}, trades)
    by_day = {}
    for t in ws.trades(name):
        by_day[t["day"]] = by_day.get(t["day"], 0.0) + t["net"]
    assert {str(d): round(v, 2) for d, v in frame["net"].items() if v} == {d: round(v, 2) for d, v in by_day.items() if round(v, 2)}
    assert {t["strategy"] for t in ws.trades(name)} == set(sample.SPECS) and follows == "p:Sample portfolio"
