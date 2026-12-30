import datetime as dt

import numpy as np
import pandas as pd
import pytest

from futures_workbench import engine, strategies, synth
from futures_workbench.strategies import shared


@pytest.fixture(scope="module")
def bars():
    return synth.generate("SYNNQ", "2022-01-03", "2023-12-29")


@pytest.mark.parametrize("name", sorted(shared.REGISTRY))
def test_shared_strategies_run_flat_by_the_close_and_are_causal(bars, name):
    # looser settings than the defaults, so that the synthetic data gives enough trades to test
    loose = {"raschke_80_20": {"edge": 0.4, "min_range_atr": 0.5}}
    strat = shared.REGISTRY[name](**loose.get(name, {}))
    result = strategies.run(strat, bars)
    t = result.trades
    assert len(t) > 20 and result.open_at_end == 0 and strat.name == name
    assert (t["entry_session"] == t["exit_session"]).all()
    out = t["exit_ts"].dt.tz_convert("America/New_York")
    assert ((out.dt.hour * 60 + out.dt.minute) <= shared._hhmm(strat.flat_at)).all()
    assert strategies.check_causal(strat, bars) == []


def _day(date, path):
    """One 18:00 to 17:00 session of flat 1-minute bars, following (minute of the ET day, price) steps."""
    start = pd.Timestamp(f"{date} 18:00", tz="America/New_York") - pd.Timedelta(days=1)
    ts = pd.date_range(start, periods=1380, freq="min")
    minute = np.asarray(ts.hour * 60 + ts.minute)
    order = (minute - 1080) % 1440
    price = np.full(1380, float(path[0][1]))
    for at, level in path:
        price[order >= (at - 1080) % 1440] = level
    return pd.DataFrame({"ts": ts.tz_convert("UTC"), "session": dt.date.fromisoformat(date), "symbol": "NQ", "contract": "H23",
                         "open": price, "high": price + 1, "low": price - 1, "close": price, "volume": 10})


def test_raschke_buys_the_failed_break_of_a_wide_down_day():
    quiet = [str(d.date()) for d in pd.bdate_range("2023-01-23", periods=14)]
    days = [_day(d, [(1080, 10000), (600, 10020), (700, 10000)]) for d in quiet]
    days.append(_day("2023-02-10", [(1080, 10000), (900, 9900)]))                        # opens at its high, closes at its low
    days.append(_day("2023-02-13", [(1080, 9950), (600, 9890), (610, 9910)]))            # breaks that low, then recovers
    bars = pd.concat(days, ignore_index=True)
    orders = shared.Raschke8020().orders(bars)
    assert len(orders) == 1 and orders["side"].iat[0] == 1
    signal = bars["ts"].iat[orders["bar"].iat[0]].tz_convert("America/New_York")
    assert (signal.hour, signal.minute) == (10, 10)
    assert orders["target_ticks"].iat[0] == pytest.approx(1.5 * orders["stop_ticks"].iat[0])
    assert shared.Raschke8020(entry_until="10:05").orders(bars).empty


def _bars(day_path, quiet=25):
    """`quiet` alternating days (0 to 20 points of movement), then one day following `day_path`."""
    dates = [str(d.date()) for d in pd.bdate_range("2023-02-22", periods=quiet + 1)]
    days = [_day(d, [(1080, 10000), (600, 10020 if k % 2 else 10010), (700, 10000)]) for k, d in enumerate(dates[:-1])]
    return pd.concat(days + [_day(dates[-1], day_path)], ignore_index=True)


def _last_day(strat, bars):
    t = strategies.run(strat, bars, costs=engine.CostModel(0, 0, 0)).trades
    t = t[t["entry_session"] == bars["session"].iat[-1]]
    clock = [t[x].dt.tz_convert("America/New_York").dt.strftime("%H:%M").tolist() for x in ("entry_ts", "exit_ts")]
    return t["side"].tolist(), *clock, t["reason"].tolist()


def test_volatility_breakout_enters_half_a_range_from_the_open_and_leaves_at_the_flat_time():
    bars = _bars([(1080, 10000), (660, 10040)])
    assert _last_day(shared.VolatilityBreakout(), bars) == ([1], ["11:00"], ["15:55"], ["signal"])
    assert _last_day(shared.VolatilityBreakout(entry_until="10:30"), bars)[0] == []


def test_first_hour_trend_day_needs_a_quiet_prior_day_and_an_hour_that_closes_at_its_end():
    bars = _bars([(1080, 10000), (600, 10030)], quiet=25)                 # the prior day is one of the narrower ones
    assert _last_day(shared.FirstHourTrendDay(), bars) == ([1], ["10:30"], ["15:59"], ["time"])
    assert _last_day(shared.FirstHourTrendDay(), _bars([(1080, 10000), (600, 10030)], quiet=26))[0] == []      # a wider one
    assert _last_day(shared.FirstHourTrendDay(), _bars([(1080, 10000), (600, 10030), (620, 10015)]))[0] == []


def test_noise_area_leaves_and_reverses_on_the_half_hour_checks():
    path = [(1080, 10000), (590, 10100), (700, 9900), (890, 10000)]
    sides, entered, left, why = _last_day(shared.NoiseAreaMomentum(), _bars(path))
    assert (sides, entered, left, why) == ([1, -1], ["10:00", "12:00"], ["12:00", "15:00"], ["signal", "signal"])


def test_an_exit_signal_cancels_an_unfilled_entry_and_fills_at_the_next_open():
    bars = _day("2023-02-13", [(1080, 100), (600, 110), (660, 105)])
    rows = [{"bar": 10, "side": 1, "exit_bar": 20}, {"bar": 30, "side": 1, "type": "stop", "price": 109, "valid_bars": 1300, "exit_bar": 50}]
    out = engine.simulate(bars, rows, engine.INSTRUMENTS["NQ"], engine.CostModel(0, 0, 0))
    assert out.trades["exit_bar"].tolist() == [21] and out.trades["reason"].tolist() == ["signal"]
    assert out.orders["status"].tolist() == ["filled", "expired"]
    with pytest.raises(ValueError, match="exit_bar"):
        engine.make_orders([{"bar": 10, "side": 1, "exit_bar": 10}])


def test_the_lookahead_check_still_catches_an_early_exit_signal(bars):
    class Peeks(shared.NoiseAreaMomentum):
        def orders(self, b):
            out = super().orders(b)
            return out.assign(exit_bar=-1, max_bars=np.where(out["exit_bar"] > 0, out["exit_bar"] - out["bar"], out["max_bars"]))
    assert strategies.check_causal(Peeks(), bars) != []


def test_short_days():
    short = ["2022-01-17", "2022-11-24", "2022-11-25", "2022-07-04", "2023-07-03", "2021-07-05", "2021-12-24", "2023-06-19", "2023-01-02"]
    assert all(shared.short_day(dt.date.fromisoformat(d)) for d in short)
    assert not any(shared.short_day(dt.date.fromisoformat(d)) for d in ["2022-11-23", "2021-12-31", "2021-06-18", "2023-03-15"])


def test_an_unknown_symbol_needs_a_tick(bars):
    with pytest.raises(ValueError, match="tick"):
        shared.FirstHourTrendDay().orders(bars.assign(symbol="XYZ"))
