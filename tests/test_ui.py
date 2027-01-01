import io
import json
import threading
import urllib.error
import urllib.request

import pytest

from futures_workbench import firms, synth, ui
from tests.test_workspace import STRATEGY


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    d = tmp_path_factory.mktemp("ui")
    synth.write(synth.generate("SYNES", "2022-01-03", "2022-04-29", 7), str(d / "SYNES_1m.csv.gz"))
    (d / "notes.txt").write_text("not a bar table")
    return ui.Workbench(str(d / "ws"), str(d), paths=50)


def send(bench, name, content: bytes):
    return bench.upload(name, io.BytesIO(content), len(content))["token"]


def test_info_lists_what_the_workspace_holds(bench):
    info = bench.info()
    assert "SYNES_1m.csv.gz" in info["datasets"] and "notes.txt" not in info["datasets"] and {"orb", "sma_cross", "donchian"} <= set(info["strategies"])
    assert all(info["rules"][r]["firm"] and info["rules"][r]["links"] for r in info["included_rules"])
    assert "tick" not in [p["name"] for p in info["strategies"]["orb"]["params"]]
    json.dumps(info)


def test_every_run_from_the_page_is_a_trial_in_the_ledger(bench):
    before = bench.ledger()["entries"]
    a = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"range_minutes": "30", "target_r": "2"}, "check_causal": True})
    b = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "orb"})
    led = bench.ledger()
    assert led["entries"] == before + 2 and led["intact"] and led["trials_by_family"]["orb"] >= 2
    assert a["params"]["range_minutes"] == 30 and a["params"]["target_r"] == 2.0 and b["trial"] == a["trial"] + 1
    assert a["tearsheet"].startswith("<!DOCTYPE html>") and "Report card" in a["tearsheet"]
    assert a["lookahead"] == [] and b["lookahead"] is None
    json.loads(json.dumps(a, allow_nan=False))                               # strict JSON: no NaN or infinity


def test_run_to_saved_result_to_portfolio_to_account(bench):
    out = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "sma_cross"})
    key = bench.save_run({"trial": out["trial"], "name": "sma SYNES"})["key"]
    d = bench.daily({"key": key})
    assert sum(d["net"]) == pytest.approx(out["metrics"]["net"], abs=1) and len(d["dates"]) == out["metrics"]["sessions"]
    items = [{"key": key, "size": 1}]
    # one result at size 1 is the same account problem as the run itself
    run = bench.simulate_account({"trial": out["trial"], "rules": "LucidFlex 50K", "sizes": "2,1", "months": 6})
    book = bench.simulate_account({"items": items, "rules": "LucidFlex 50K", "sizes": "1,2", "months": 6})
    assert [r["size"] for r in run["rows"]] == [1.0, 2.0] and run["rows"] == book["rows"]
    # doubling the portfolio's size and simulating at 1 is the same as simulating at 2
    double = bench.simulate_account({"items": [{"key": key, "size": 2}], "rules": "LucidFlex 50K", "sizes": "1", "months": 6})["rows"][0]
    assert {**double, "size": 2.0} == book["rows"][1]
    assert "sma SYNES" in bench.report({"items": items, "title": "<b>"})["html"] and "<title><b>" not in bench.report({"items": items, "title": "<b>"})["html"]
    assert "random trades" not in bench.report({"items": items})["html"]
    bench.make_sample({"kind": "results"})
    assert "Includes sample results" in bench.report({"items": items + [{"key": "Sample trend", "size": 1}]})["html"]
    sheet = bench.tearsheet({"key": "sma SYNES"})["html"]
    assert "Monthly net" in sheet and "Strategy sma_cross, trial" in sheet
    with pytest.raises(ValueError):
        bench.tearsheet({"key": "../trials"})
    with pytest.raises(ValueError, match="already exists"):
        bench.save_run({"trial": out["trial"], "name": "sma SYNES"})


@pytest.mark.parametrize("req", [
    {"data": "../secrets.csv", "strategy": "orb"}, {"data": "notes.txt", "strategy": "orb"}, {"data": "SYNES_1m.csv.gz", "strategy": "nope"},
    {"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"__class__": 1}}, {"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"range_minutes": "7.5"}},
])
def test_bad_runs_are_refused(bench, req):
    with pytest.raises(ValueError):
        bench.run(req)


def test_bar_file_is_checked_then_added(bench):
    bars = synth.generate("SYNES", "2023-01-02", "2023-01-20", 7)
    table = bars.assign(time=bars["ts"].dt.strftime("%Y-%m-%d %H:%M:%S"))[["time", "open", "high", "low", "close", "volume"]]
    token = send(bench, "my bars.csv", table.to_csv(index=False).encode())
    ask = lambda **o: {"token": token, "kind": "data", "options": {"format": "csv", "name": "mine", **o}}
    with pytest.raises(ValueError, match="symbol"):
        bench.preview(ask())
    seen = bench.preview(ask(symbol="ES"))
    assert seen["bars"] == len(bars) and seen["ok"] and not seen["needs_spec"] and seen["first"] == "2023-01-02"
    assert any(f["level"] == "warning" for f in bench.preview(ask(symbol="ES", tz="Asia/Tokyo"))["findings"])       # wrong time zone is caught
    assert bench.preview(ask(symbol="QQTEST"))["needs_spec"]
    assert bench.add(ask(symbol="ES"))["added"] == ["mine.csv.gz"] and "mine.csv.gz" in bench.info()["own_datasets"]
    assert bench.run({"data": "mine.csv.gz", "strategy": "orb"})["trial"]
    with pytest.raises(ValueError, match="again"):
        bench.add(ask(symbol="ES"))                                          # an upload is used once


def test_bar_file_with_errors_needs_a_second_yes(bench):
    bars = synth.generate("SYNES", "2023-01-02", "2023-01-06", 7)
    token = send(bench, "bad.csv", bars.assign(high=bars["low"] - 1).to_csv(index=False).encode())
    ask = {"token": token, "kind": "data", "options": {"format": "csv", "symbol": "ES", "name": "bad"}}
    assert not bench.preview(ask)["ok"]
    with pytest.raises(ValueError, match="errors"):
        bench.add(ask)
    ask["options"]["anyway"] = True
    assert bench.add(ask)["added"] == ["bad.csv.gz"]


def test_strategy_file_trade_list_and_rules_from_the_page(bench):
    token = send(bench, "mine.py", STRATEGY.encode())
    seen = bench.preview({"token": token, "kind": "strategies"})
    assert seen["classes"] == ["EveryDay"] and "every_day" not in bench.info()["strategies"]
    assert bench.add({"token": token, "kind": "strategies"})["added"] == ["every_day"]
    assert bench.run({"data": "SYNES_1m.csv.gz", "strategy": "every_day", "params": {"stop_ticks": "20"}})["metrics"]["trades"] > 10

    rows = "".join(f"2023-01-{d:02d} 15:00,{'$100.00' if d % 2 else '($40.00)'}\n" for d in range(3, 29))
    ask = {"token": send(bench, "nt.csv", ("Exit time,Profit\n" + rows).encode()), "kind": "results", "options": {"name": "from NT"}}
    seen = bench.preview(ask)
    assert seen["trades"] == 26 and seen["net"] == 13 * 100 - 13 * 40 and "closed profit only" in seen["findings"][0]["message"]
    assert bench.add(ask)["added"] == ["from NT"]

    raw = {**json.loads(firms.RULES["LucidFlex 50K"].to_json()), "name": "mine", "as_of": "2026-01-02", "source": "test"}
    assert bench.add({"token": send(bench, "r.json", json.dumps(raw).encode()), "kind": "rules"})["added"] == ["mine"]
    with pytest.raises(ValueError, match="JSON"):
        bench.preview({"token": send(bench, "r.json", b"{"), "kind": "rules"})


def test_strategy_made_from_choices_then_edited(bench):
    choices = {"entry": "new high or low", "minutes": "60", "stop": 8, "target_r": 1.5, "direction": "long"}
    seen = bench.build_strategy({"name": "hour high", "choices": choices, "preview": True})
    assert "last 60 minutes" in seen["about"] and "hour high" not in bench.info()["strategies"]
    assert bench.build_strategy({"name": "hour high", "choices": choices})["added"] == ["hour high"]
    info = bench.info()["strategies"]["hour high"]
    assert info["built"] and bench.run({"data": "SYNES_1m.csv.gz", "strategy": "hour high", "check_causal": True})["lookahead"] == []
    with pytest.raises(ValueError, match="already"):
        bench.build_strategy({"name": "hour high", "choices": choices})
    assert bench.build_strategy({"name": "hour high", "choices": {**choices, "minutes": 90}, "replace": True})["added"] == ["hour high"]
    code = bench.strategy_source({"name": "hour high"})
    assert "minutes: int = 90" in code["source"]
    bench.write_strategy({"file": code["file"], "source": code["source"].replace("= 90", "= 45"), "replace": True})
    assert bench.run({"data": "SYNES_1m.csv.gz", "strategy": "hour high"})["params"]["minutes"] == 45
    for bad in ("../outside", "a/b", ""):
        with pytest.raises(ValueError):
            bench.write_strategy({"file": bad, "source": STRATEGY})
    assert "class OpeningRangeBreakout" in bench.strategy_source({"name": "orb"})["source"]
    with pytest.raises(ValueError):
        bench.strategy_source({"file": "../../notes.txt"})


def test_every_variation_is_counted_as_a_trial(bench):
    before = bench.ledger()["entries"]
    out = bench.vary({"data": "SYNES_1m.csv.gz", "strategy": "orb", "vary": {"range_minutes": "15, 30", "target_r": "1, 2, 3"}})
    assert bench.ledger()["entries"] == before + 6 and len(out["rows"]) == 6
    json.dumps(out, allow_nan=False)
    with pytest.raises(ValueError):
        bench.vary({"data": "SYNES_1m.csv.gz", "strategy": "orb", "vary": {"range_minutes": ",".join(str(i) for i in range(1, 200))}})


def test_rules_and_notes_entered_on_the_page(bench):
    raw = {**json.loads(firms.RULES["Topstep Standard 50K"].to_json()), "name": "My account", "eval_fee": 60}
    assert bench.save_rules({"rules": raw})["added"] == ["My account"] and bench.info()["rules"]["My account"]["eval_fee"] == 60
    bench.save_note({"name": "Night idea", "status": "Idea", "note": "x"})
    assert "Night idea" in bench.info()["notes"]
    bench.save_note({"name": "Night idea", "remove": True})
    assert "Night idea" not in bench.info()["notes"]


def test_an_error_inside_a_strategy_names_the_file(bench):
    token = send(bench, "breaks.py", STRATEGY.replace('"every_day"', '"breaks"').replace("return engine.make_orders(", "return undefined_name(").encode())
    bench.add({"token": token, "kind": "strategies"})
    with pytest.raises(ValueError, match="breaks.py failed: NameError"):
        bench.run({"data": "SYNES_1m.csv.gz", "strategy": "breaks"})


def test_server_answers_this_page_only(bench):
    server = ui.make_server(bench, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    js = {"Content-Type": "application/json"}

    def call(path, body=None, headers=None):
        req = urllib.request.Request(base + path, data=body, headers=headers or {})
        try:
            with opener.open(req, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    try:
        status, body = call("/")
        assert status == 200 and b"Futures Research Workbench" in body and not any(m in body for m in (b"/*DEMO*/", b"/*CSS*/", b"/*FONT*/", b"/*CORE*/", b"/*APP*/", b"{{VERSION}}"))
        assert json.loads(call("/api/info")[1])["mode"] == "local"
        assert call("/api/info", headers={"Host": "example.com"})[0] == 403
        assert call("/api/info", headers={"Origin": "https://example.com"})[0] == 403
        assert call("/api/run", b"{}", {**js, "Origin": "https://example.com"})[0] == 403
        assert call("/api/run", b"data=x", {"Content-Type": "application/x-www-form-urlencoded"})[0] == 403
        assert call("/api/upload?name=x.py", b"x", {"Content-Type": "text/plain"})[0] == 403          # the types a foreign page may send
        assert call("/api/run", json.dumps({"data": "nope", "strategy": "orb"}).encode(), js)[0] == 400
        assert call("/api/run", b"not json", js)[0] == 400
        assert call("/api/nothing", b"{}", js)[0] == 404
        status, body = call("/api/upload?name=..%2F..%2Fevil.py", STRATEGY.encode(), {"Content-Type": "application/octet-stream", "Origin": base})
        assert status == 200 and json.loads(body)["filename"] == "evil.py"
        assert call("/../../etc/passwd")[0] == 404
    finally:
        server.shutdown()
        server.server_close()


def test_demo_is_static_synthetic_and_self_contained(tmp_path):
    files = ui.build_demo(str(tmp_path), start="2022-01-03", end="2022-02-28", paths=5)
    assert "index.html" in files and len(files) == 23     # the page, 14 backtests, 6 sample results, 2 portfolios
    assert all("These prices were randomly generated" in (tmp_path / f).read_text(encoding="utf-8") for f in files if f.endswith(("_SYNES.html", "_SYNNQ.html")))
    page = (tmp_path / "index.html").read_text()
    assert "simulated sample data" in page and '"mode":"demo"' in page and str(tmp_path) not in page
    assert '"trades":{"Actual trades (sample)":[{"day":"2025-01-02"' in page and 'href="#monitor"' in page     # the calendar and the Monitor page need the trade list
    assert page.replace("http://www.w3.org/2000/svg", "").count("http://") == 0
    for name in files:
        text = (tmp_path / name).read_text()
        assert "<script src" not in text and "<link" not in text


def test_demo_payload_cannot_close_the_script_tag():
    assert "</script><b>" not in ui.page({"note": "</script><b>"})


def test_trades_paths_position_and_own_pages(bench):
    out = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "orb"})
    key = bench.save_run({"trial": out["trial"], "name": "orb paths"})["key"]
    rows = bench.trades({"key": key})["trades"]
    assert len(rows) == out["metrics"]["trades"] and sum(r["net"] for r in rows) == pytest.approx(out["metrics"]["net"], abs=1)
    path = bench.day_paths({"key": key})
    assert path["days"] and all(len(v) == 5 for v in path["days"].values())
    assert bench.position({"items": [{"key": key, "size": 2}]})["most"] == pytest.approx(2.0)
    page = bench.ws.path("pages", "mine")
    import os
    os.makedirs(page)
    with open(os.path.join(page, "index.html"), "w") as f:
        f.write("<title>Mine</title>")
    with open(os.path.join(page, "page.py"), "w") as f:
        f.write("def answer(ws, call, args):\n    return call + str(args.get('n'))\n")
    assert bench.info()["pages"] == [{"id": "mine", "title": "Mine"}] and bench.page_call({"page": "mine", "call": "a", "args": {"n": 1}}) == {"answer": "a1"}
    server = ui.make_server(bench, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        opener, base = urllib.request.build_opener(urllib.request.ProxyHandler({})), f"http://127.0.0.1:{server.server_address[1]}"
        with opener.open(base + "/pages/mine/index.html") as r:
            assert b"Mine" in r.read() and r.headers["X-Frame-Options"] == "SAMEORIGIN"
        for bad in ("/pages/mine/page.py", "/pages/../index.html", "/pages/mine/..%2Fpage.py"):
            with pytest.raises(urllib.error.HTTPError):
                opener.open(base + bad)
    finally:
        server.shutdown()
        server.server_close()
