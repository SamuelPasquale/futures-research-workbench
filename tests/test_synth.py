import datetime as dt

import numpy as np
import pandas as pd
import pytest

from futures_workbench import synth

START, END = "2023-01-02", "2023-12-29"


@pytest.fixture(scope="module")
def es():
    return synth.generate("SYNES", START, END, seed=7)


@pytest.fixture(scope="module")
def nq():
    return synth.generate("SYNNQ", START, END, seed=7)


def test_shape_and_calendar(es):
    assert list(es.columns) == synth.COLUMNS
    per_session = es.groupby("session").size()
    assert (per_session == synth.BARS_PER_SESSION).all()
    assert len(per_session) == len(pd.bdate_range(START, END))
    assert es["ts"].is_monotonic_increasing and es["ts"].is_unique
    local = es["ts"].dt.tz_convert("America/New_York")
    assert set(local.dt.day_of_week.unique()) <= {6, 0, 1, 2, 3, 4}          # Sunday evening to Friday
    assert not ((local.dt.hour == 17)).any()                                # the daily break
    first = local.groupby(es["session"]).first()
    assert (first.dt.hour == 18).all() and (first.dt.minute == 0).all()     # also across daylight saving changes
    assert (es["session"].map(lambda d: d.weekday()) < 5).all()


def test_bars_are_valid(es):
    assert (es["high"] >= es[["open", "close"]].max(axis=1)).all()
    assert (es["low"] <= es[["open", "close"]].min(axis=1)).all()
    assert (es["low"] > 0).all() and (es["volume"] >= 1).all()
    for col in ("open", "high", "low", "close"):
        assert np.allclose(es[col] / 0.25, np.round(es[col] / 0.25))
    # inside a session each bar opens at the previous close
    same = es["session"].eq(es["session"].shift())
    assert (es["open"][same] == es["close"].shift()[same]).all()


def test_deterministic_and_sliceable(es):
    again = synth.generate("SYNES", START, END, seed=7)
    pd.testing.assert_frame_equal(es, again)
    part = synth.generate("SYNES", "2023-06-01", "2023-06-30", seed=7)
    whole = es[(es["session"] >= dt.date(2023, 6, 1)) & (es["session"] <= dt.date(2023, 6, 30))].reset_index(drop=True)
    pd.testing.assert_frame_equal(part, whole)
    longer = synth.generate("SYNES", "2023-06-01", "2024-03-29", seed=7)
    pd.testing.assert_frame_equal(part, longer[longer["session"] <= dt.date(2023, 6, 30)].reset_index(drop=True))
    other = synth.generate("SYNES", "2023-06-01", "2023-06-30", seed=8)
    assert not other["close"].equals(part["close"])


def test_rolls(es):
    assert synth.third_friday(2023, 3) == dt.date(2023, 3, 17)
    assert synth.front_contract(dt.date(2023, 3, 8))[0] == "H23"
    assert synth.front_contract(dt.date(2023, 3, 9))[0] == "M23"
    assert synth.front_contract(dt.date(2023, 12, 29))[0] == "H24"
    daily = es.groupby("session").agg(contract=("contract", "first"), open=("open", "first"), close=("close", "last"))
    assert list(daily["contract"].unique()) == ["H23", "M23", "U23", "Z23", "H24"]
    # the new contract carries about three more months of basis: an upward jump of roughly CARRY / 4 at each roll
    changed = daily["contract"].ne(daily["contract"].shift()).iloc[1:]
    jump = np.log(daily["open"] / daily["close"].shift()).iloc[1:]
    assert len(jump[changed]) == 4
    assert jump[changed].mean() == pytest.approx(synth.CARRY * 91 / 365, abs=0.004)
    assert abs(jump[~changed].mean()) < 0.001


def test_statistics_look_like_a_futures_market(es, nq):
    d_es, d_nq = synth.describe(es), synth.describe(nq)
    assert 0.07 < d_es["annual_vol"] < 0.35
    assert d_nq["annual_vol"] > d_es["annual_vol"] * 0.9
    assert d_es["minute_kurtosis"] > 3                                       # fat tails
    assert 2000 < d_es["last_close"] < 12000 and 4000 < d_nq["last_close"] < 60000
    # the cash session carries most of the variance, in far fewer minutes
    local = es["ts"].dt.tz_convert("America/New_York")
    mins = local.dt.hour * 60 + local.dt.minute
    r2 = np.log(es["close"] / es["open"]) ** 2
    rth = (mins >= 570) & (mins < 960)
    assert r2[rth].mean() > 3 * r2[~rth].mean()
    assert es["volume"][rth].mean() > 2 * es["volume"][~rth].mean()
    # the two instruments share a market factor
    a = np.log(es["close"] / es["open"]).groupby(es["session"]).sum()
    b = np.log(nq["close"] / nq["open"]).groupby(nq["session"]).sum()
    assert 0.6 < np.corrcoef(a, b)[0, 1] < 0.99
    # volatility clusters
    absr = a.abs()
    assert np.corrcoef(absr[1:], absr[:-1])[0, 1] > 0.05


def test_no_predictable_drift_in_minute_returns(es):
    r = np.log(es["close"] / es["open"])
    assert abs(np.corrcoef(r[1:], r[:-1])[0, 1]) < 0.01


def test_errors():
    with pytest.raises(ValueError):
        synth.generate("ES")
    with pytest.raises(ValueError):
        synth.generate("SYNES", "1999-01-01", "1999-02-01")
    with pytest.raises(ValueError):
        synth.generate("SYNES", "2023-02-01", "2023-01-01")


def test_cli(tmp_path, capsys):
    from futures_workbench import cli
    assert cli.main(["synth", "--symbol", "SYNES", "--start", "2024-01-02", "--end", "2024-01-05", "--out", str(tmp_path), "--format", "csv"]) == 0
    back = pd.read_csv(tmp_path / "SYNES_1m.csv")
    assert len(back) == 4 * synth.BARS_PER_SESSION and back["ts"].iloc[0] == "2024-01-01T23:00:00Z"
    assert '"synthetic": true' in (tmp_path / "SYNTHETIC_MANIFEST.json").read_text()
