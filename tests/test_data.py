import datetime as dt

import numpy as np
import pandas as pd
import pytest

from futures_workbench import cli, data, synth


@pytest.fixture(scope="module")
def front():
    return synth.generate("SYNES", "2023-01-02", "2023-07-31")


@pytest.fixture(scope="module")
def chain():
    return synth.generate("SYNES", "2023-01-02", "2023-07-31", contracts="all")


def names(findings, level=None):
    return {x.check for x in findings if level is None or x.level == level}


def test_round_trip(front, tmp_path):
    part = front.head(5000)
    pytest.importorskip("pyarrow")
    for name in ("a.csv", "b.csv.gz", "c.parquet"):
        back = data.load(data.save(part, str(tmp_path / name)))
        pd.testing.assert_frame_equal(back, part, check_dtype=False)
    with pytest.raises(ValueError):
        (tmp_path / "x.csv").write_text("ts,open\n2024-01-01T00:00:00Z,1\n")
        data.load(str(tmp_path / "x.csv"))


def test_session_date():
    ts = pd.Series(pd.to_datetime(["2024-03-08 22:59", "2024-03-08 23:00", "2024-03-10 22:00", "2024-03-11 20:59", "2024-03-11 22:00"], utc=True))
    # Friday 17:59 ET, Friday 18:00 ET (never trades), Sunday 18:00 EDT, Monday 16:59 EDT, Monday 18:00 EDT
    assert list(data.session_date(ts)) == [dt.date(2024, 3, 8), dt.date(2024, 3, 9), dt.date(2024, 3, 11), dt.date(2024, 3, 11), dt.date(2024, 3, 12)]


def test_import_csv_variants(front, tmp_path):
    part = front[front["session"] == dt.date(2023, 3, 13)].reset_index(drop=True)   # the first session after the clocks change
    # 1. Chicago wall-clock times, stamped at the bar end, odd column names, a tab separator
    local_end = (part["ts"] + pd.Timedelta(minutes=1)).dt.tz_convert("America/Chicago").dt.tz_localize(None)
    a = pd.DataFrame({"DateTime": local_end.dt.strftime("%m/%d/%Y %H:%M"), "O": part["open"], "H": part["high"], "L": part["low"], "C": part["close"], "Vol": part["volume"]})
    a.to_csv(tmp_path / "a.txt", sep="\t", index=False)
    got = data.import_csv(str(tmp_path / "a.txt"), "SYNES", tz="America/Chicago", stamp="end", contract="H23")
    pd.testing.assert_frame_equal(got, part.assign(contract="H23"), check_dtype=False)
    # 2. separate Date and Time columns, UTC, bar start, no volume
    b = pd.DataFrame({"Date": part["ts"].dt.strftime("%Y-%m-%d"), "Time": part["ts"].dt.strftime("%H:%M:%S"), "Open": part["open"], "High": part["high"], "Low": part["low"], "Close": part["close"]})
    b.to_csv(tmp_path / "b.csv", index=False)
    got = data.import_csv(str(tmp_path / "b.csv"), "SYNES")
    assert (got["ts"] == part["ts"]).all() and (got["volume"] == 0).all() and (got["close"] == part["close"]).all()
    # 3. ISO times with an offset ignore tz
    c = part.assign(timestamp=part["ts"].dt.tz_convert("Europe/Berlin").map(lambda t: t.isoformat()))[["timestamp", "open", "high", "low", "close", "volume"]]
    c.to_csv(tmp_path / "c.csv", index=False)
    got = data.import_csv(str(tmp_path / "c.csv"), "SYNES", tz="Asia/Tokyo")
    assert (got["ts"] == part["ts"]).all()
    with pytest.raises(ValueError):
        pd.DataFrame({"when": [1], "open": [1]}).to_csv(tmp_path / "d.csv", index=False)
        data.import_csv(str(tmp_path / "d.csv"), "X")


def test_import_ninjatrader(front, tmp_path):
    part = front[front["session"] == dt.date(2023, 2, 1)].reset_index(drop=True)
    end = part["ts"] + pd.Timedelta(minutes=1)
    lines = [f"{t:%Y%m%d %H%M%S};{o};{h};{l};{c};{v}" for t, o, h, l, c, v in zip(end, part["open"], part["high"], part["low"], part["close"], part["volume"])]
    path = tmp_path / "SYNES 03-23.Last.txt"
    path.write_text("\n".join(lines) + "\n")
    got = data.import_ninjatrader(str(path))
    pd.testing.assert_frame_equal(got, part.assign(contract="03-23"), check_dtype=False)


def test_import_databento_csv(front, tmp_path):
    part = front[front["session"] == dt.date(2023, 2, 1)].reset_index(drop=True)
    raw = pd.DataFrame({"ts_event": part["ts"].astype("int64"), "rtype": 33, "publisher_id": 1, "instrument_id": 5,
                        "open": (part["open"] * 1e9).round().astype("int64"), "high": (part["high"] * 1e9).round().astype("int64"),
                        "low": (part["low"] * 1e9).round().astype("int64"), "close": (part["close"] * 1e9).round().astype("int64"),
                        "volume": part["volume"], "symbol": "SYNESH3"})
    raw.to_csv(tmp_path / "d.csv", index=False)
    got = data.import_databento(str(tmp_path / "d.csv"))
    pd.testing.assert_frame_equal(got, part.assign(contract="SYNESH3", symbol="SYNES"), check_dtype=False)
    iso = raw.assign(ts_event=part["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), open=part["open"], high=part["high"], low=part["low"], close=part["close"])
    iso.to_csv(tmp_path / "e.csv", index=False)
    assert (data.import_databento(str(tmp_path / "e.csv"), "ES")["close"] == part["close"]).all()


def test_front_by_volume_is_causal(chain):
    f = data.front_by_volume(chain)
    per = f.groupby("session")["contract"].nunique()
    assert (per == 1).all()
    daily = f.groupby("session")["contract"].first()
    assert list(daily.unique()) == ["H23", "M23", "U23"]
    # the choice for a session depends only on earlier sessions: cutting the future off does not change the past
    cut = data.front_by_volume(chain[chain["session"] <= dt.date(2023, 3, 20)])
    pd.testing.assert_frame_equal(cut, f[f["session"] <= dt.date(2023, 3, 20)].reset_index(drop=True))
    # it rolls one session after the volume crosses, never before
    vol = chain.groupby(["session", "contract"])["volume"].sum().unstack(fill_value=0)
    first_m = daily[daily == "M23"].index[0]
    prev = vol.index[vol.index.get_loc(first_m) - 1]
    assert vol.at[prev, "M23"] > vol.at[prev, "H23"]
    assert chain["session"].min() not in set(f["session"])


def test_back_adjust(chain):
    f = data.front_by_volume(chain)
    rolls = data.roll_table(f, chain)
    assert len(rolls) == 2 and (rolls["method"] == "same_session_closes").all()
    assert (rolls["gap"] > 0).all()                                    # positive carry: the later contract is dearer
    rough = data.roll_table(f)
    assert (rough["method"] == "open_minus_close").all()
    for method in ("difference", "ratio"):
        adj = data.back_adjust(f, chain, method)
        last = f["contract"].iloc[-1]
        same = adj["contract"] == last
        assert (adj.loc[same, "close"] == f.loc[same, "close"]).all()   # the newest contract is untouched
        # across each roll the adjusted series moves exactly as the NEW contract did
        for r in rolls.itertuples():
            prev = f[f["session"] < r.session]["session"].max()
            new_prev_close = chain[(chain["session"] == prev) & (chain["contract"] == r.to)]["close"].iloc[-1]
            new_open = f[f["session"] == r.session]["open"].iloc[0]
            a_prev = adj[adj["session"] == prev]["close"].iloc[-1]
            a_open = adj[adj["session"] == r.session]["open"].iloc[0]
            if method == "difference":
                assert a_open - a_prev == pytest.approx(new_open - new_prev_close, abs=1e-9)
            else:
                assert a_open / a_prev == pytest.approx(new_open / new_prev_close, rel=1e-12)
        assert (adj["high"] >= adj["low"]).all()
    with pytest.raises(ValueError):
        data.back_adjust(f, method="panama")


def test_checks_clean_data(front, chain):
    found = data.check(front, tick=0.25)
    assert not data.has_errors(found) and names(found, "warning") == set()
    assert {"rolls", "summary"} <= names(found)
    assert "overlapping_contracts" in names(data.check(chain), "warning")
    assert names(data.check(front.iloc[0:0])) == {"empty"}


def test_checks_catch_problems(front):
    # times shifted by 6 hours: a file in another time zone read as UTC
    shifted = front.assign(ts=front["ts"] + pd.Timedelta(hours=6))
    shifted["session"] = data.session_date(shifted["ts"])
    got = names(data.check(shifted), "warning")
    assert "closed_hours" in got and "time_zone" in got
    # end-stamped bars read as start-stamped: every session spills one bar into the break
    late = front.assign(ts=front["ts"] + pd.Timedelta(minutes=1))
    assert "closed_hours" in names(data.check(late), "warning")
    # duplicates, broken bars, off-grid prices
    dup = pd.concat([front, front.head(50)], ignore_index=True)
    assert "duplicates" in names(data.check(dup), "error")
    broken = front.copy()
    broken.loc[10, "high"] = broken.loc[10, "low"] - 1
    assert "ohlc" in names(data.check(broken), "error")
    assert "tick_grid" in names(data.check(front.assign(close=front["close"] + 0.1), tick=0.25), "warning")
    # a missing week and a half-day
    holes = front[~front["session"].between(dt.date(2023, 2, 6), dt.date(2023, 2, 10))]
    assert "missing_sessions" in names(data.check(holes))
    day = front["session"] == dt.date(2023, 4, 5)
    half = front[~(day & (front.groupby("session").cumcount() > 600))]
    assert "short_sessions" in names(data.check(half))
    # day-session-only data and data without volume are described, not flagged as errors
    local = front["ts"].dt.tz_convert("America/New_York")
    rth = front[(local.dt.hour * 60 + local.dt.minute).between(570, 959)]
    got = data.check(rth)
    assert "partial_sessions" in names(got, "info") and not data.has_errors(got)
    assert "no_volume" in names(data.check(front.assign(volume=0)), "info")
    # a stitched series with unmarked rolls
    unmarked = front.assign(contract="")
    unmarked.loc[unmarked["session"] >= dt.date(2023, 5, 1), ["open", "high", "low", "close"]] *= 1.06
    assert "unexplained_jumps" in names(data.check(unmarked), "warning")


def test_cli_import_and_check(front, tmp_path, capsys):
    part = front[front["session"] <= dt.date(2023, 1, 6)]
    end = part["ts"] + pd.Timedelta(minutes=1)
    src = tmp_path / "SYNES 03-23.Last.txt"
    src.write_text("\n".join(f"{t:%Y%m%d %H%M%S};{o};{h};{l};{c};{v}" for t, o, h, l, c, v in zip(end, part["open"], part["high"], part["low"], part["close"], part["volume"])))
    out = tmp_path / "out" / "synes.csv.gz"
    assert cli.main(["import", str(src), "--format", "ninjatrader", "--out", str(out), "--tick", "0.25"]) == 0
    assert cli.main(["check", str(out)]) == 0
    text = capsys.readouterr().out
    assert "6,900 bars" in text and "summary" in text
    bad = tmp_path / "bad.csv"
    data.save(pd.concat([part, part.head(3)]), str(bad))
    assert cli.main(["check", str(bad)]) == 1


def test_csv_times_written_as_hhmm(tmp_path):
    split = tmp_path / "split.csv"
    split.write_text("Date,Time,Open,High,Low,Close,Volume\n03/08/2024,0930,1,2,1,2,5\n03/08/2024,1000,1,2,1,2,5\n")
    both = tmp_path / "both.csv"                       # a full time column wins over the separate ones
    both.write_text("datetime,Date,Time,Open,High,Low,Close,Volume\n2024-03-08 09:30:00,03/08/2024,0930,1,2,1,2,5\n"
                    "2024-03-08 10:00:00,03/08/2024,1000,1,2,1,2,5\n")
    event = tmp_path / "event.csv"
    event.write_text(both.read_text().replace("datetime,", "ts_event,"))
    for path in (split, both, event):
        bars = data.import_csv(str(path), "QQQ", tz="America/New_York")
        assert bars["ts"].dt.strftime("%Y-%m-%d %H:%M").tolist() == ["2024-03-08 14:30", "2024-03-08 15:00"]
