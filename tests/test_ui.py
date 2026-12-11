import json
import threading
import urllib.error
import urllib.request

import pytest

from futures_workbench import synth, ui


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    d = tmp_path_factory.mktemp("ui")
    synth.write(synth.generate("SYNES", "2022-01-03", "2022-04-29", 7), str(d / "SYNES_1m.csv.gz"))
    (d / "notes.txt").write_text("not a bar table")
    return ui.Workbench(str(d), str(d / "trials.jsonl"), paths=50)


def test_info_lists_bar_tables_strategies_and_rule_sets(bench):
    info = bench.info()
    assert info["datasets"] == ["SYNES_1m.csv.gz"] and set(info["strategies"]) == {"orb", "sma_cross", "donchian"}
    assert all("not the rules of any firm" in r["source"] for r in info["rules"].values())
    assert "tick" not in [p["name"] for p in info["strategies"]["orb"]["params"]]
    json.dumps(info)


def test_every_run_from_the_page_is_a_trial_in_the_ledger(bench):
    before = bench.ledger()["entries"]
    a = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"range_minutes": "30", "target_r": "2"}, "rules": "example_50k_eod", "sizes": "1,2", "months": 6})
    b = bench.run({"data": "SYNES_1m.csv.gz", "strategy": "orb"})
    led = bench.ledger()
    assert led["entries"] == before + 2 and led["intact"] and led["trials_by_family"]["orb"] >= 2
    assert a["params"]["range_minutes"] == 30 and a["params"]["target_r"] == 2.0 and b["trial"] == a["trial"] + 1
    assert a["tearsheet"].startswith("<!DOCTYPE html>") and "Report card" in a["tearsheet"]
    assert [r["size"] for r in a["account"]["rows"]] == [1.0, 2.0] and b["account"] is None
    json.loads(json.dumps(a, allow_nan=False))                               # strict JSON: no NaN or infinity


@pytest.mark.parametrize("req", [
    {"data": "../secrets.csv", "strategy": "orb"}, {"data": "notes.txt", "strategy": "orb"}, {"data": "SYNES_1m.csv.gz", "strategy": "nope"},
    {"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"__class__": 1}}, {"data": "SYNES_1m.csv.gz", "strategy": "orb", "params": {"range_minutes": "7.5"}},
    {"data": "SYNES_1m.csv.gz", "strategy": "orb", "rules": "my_firm"},
])
def test_bad_requests_are_refused(bench, req):
    with pytest.raises(ValueError):
        bench.run(req)


def test_server_answers_local_json_only(bench):
    server = ui.make_server(bench, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path, body=None, headers=None):
        req = urllib.request.Request(base + path, data=body, headers=headers or {})
        try:
            with opener.open(req, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    try:
        status, body = call("/")
        assert status == 200 and b"futures-workbench" in body and b"/*DEMO*/" not in body
        assert json.loads(call("/api/info")[1])["mode"] == "local"
        assert call("/api/info", headers={"Host": "example.com"})[0] == 403
        assert call("/api/run", b"data=x", {"Content-Type": "application/x-www-form-urlencoded"})[0] == 403
        assert call("/api/run", json.dumps({"data": "nope", "strategy": "orb"}).encode(), {"Content-Type": "application/json"})[0] == 400
        status, body = call("/api/run", json.dumps({"data": "SYNES_1m.csv.gz", "strategy": "donchian"}).encode(), {"Content-Type": "application/json"})
        assert status == 200 and json.loads(body)["strategy"] == "donchian"
        assert call("/../../etc/passwd")[0] == 404
    finally:
        server.shutdown()
        server.server_close()


def test_demo_is_static_synthetic_and_self_contained(tmp_path):
    files = ui.build_demo(str(tmp_path), start="2022-01-03", end="2022-03-31", paths=20)
    assert "index.html" in files and len(files) == 7
    page = (tmp_path / "index.html").read_text()
    assert "SYNTHETIC" in page and '"mode": "demo"' in page and "http://" not in page and "https://" not in page
    for name in files:
        text = (tmp_path / name).read_text()
        assert "<script src" not in text and "<link" not in text


def test_demo_payload_cannot_close_the_script_tag():
    assert "</script><b>" not in ui.page({"note": "</script><b>"})
