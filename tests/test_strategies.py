import numpy as np
import pandas as pd
import pytest

from futures_workbench import engine, strategies, synth
from futures_workbench.strategies import examples


@pytest.fixture(scope="module")
def bars():
    return synth.generate("SYNES", "2023-01-02", "2023-09-29")


@pytest.mark.parametrize("name", sorted(examples.REGISTRY))
def test_examples_run_and_are_causal(bars, name):
    strat = examples.REGISTRY[name]()
    result = strategies.run(strat, bars)
    t = result.trades
    assert len(t) > 20 and result.open_at_end == 0
    assert result.meta["strategy"] == name and result.meta["params"] == strat.params
    assert (t["exit_bar"] >= t["entry_bar"]).all() and (t["entry_session"] == t["exit_session"]).all()
    assert (t["entry_bar"].to_numpy()[1:] >= t["exit_bar"].to_numpy()[:-1]).all()          # never two positions at once
    assert np.allclose(t["net"], t["gross"] - t["slippage"] - t["commission"])
    assert result.daily.sum() == pytest.approx(t["net"].sum())
    local = t["entry_ts"].dt.tz_convert("America/New_York")
    assert ((local.dt.hour * 60 + local.dt.minute) >= 570).all()                             # cash session only
    assert strategies.check_causal(strat, bars) == []


def test_costs_only_ever_hurt(bars):
    strat = examples.MovingAverageCross()
    free = strategies.run(strat, bars, costs=engine.CostModel(0, 0, 0, 1))
    base = strategies.run(strat, bars)
    hard = strategies.run(strat, bars, costs=engine.CostModel().stressed(2))
    assert free.metrics()["net"] > base.metrics()["net"] > hard.metrics()["net"]
    assert base.metrics()["gross"] == pytest.approx(free.metrics()["net"])


def test_orb_orders(bars):
    orders = examples.OpeningRangeBreakout(range_minutes=15, target_r=2.0).orders(bars)
    assert (orders.groupby("oco").size() == 2).all()
    first = orders.iloc[0]
    day = bars[bars["session"] == bars["session"].iat[first.bar]]
    minute = strategies.et_minute(day)
    rng = day[(minute >= 570) & (minute < 585)]
    assert first.bar == rng.index[-1] and first.price == rng["high"].max() + 0.25 and first.stop == rng["low"].min()
    assert first.target == pytest.approx(first.price + 2.0 * (rng["high"].max() - rng["low"].min()))


def test_donchian_levels_survive_a_roll(bars):
    strat = examples.DonchianBreakout(lookback=5)
    orders = strat.orders(bars)
    adj = strategies.signal_prices(bars)
    k = orders[orders["side"] == 1].iloc[30]
    session = bars["session"].iat[k.bar]
    sessions = list(pd.unique(bars["session"]))
    prior = sessions[sessions.index(session) - 5: sessions.index(session)]
    minute = strategies.et_minute(bars)
    window = adj[bars["session"].isin(prior) & (minute >= 570) & (minute < 960)]
    level = window["high"].max() - adj["adjustment"].iat[k.bar]
    assert k.price == pytest.approx(np.ceil(level / 0.25) * 0.25 + 0.25)


class Cheat:
    """Buys at the start of a session whose close it has already seen."""
    name, params = "cheat", {}

    def orders(self, bars):
        day = bars.groupby("session").agg(first=("open", "first"), last=("close", "last"))
        minute = strategies.et_minute(bars)
        rows = []
        for pos in np.flatnonzero(minute == 9 * 60 + 29):
            s = bars["session"].iat[pos]
            rows.append({"bar": int(pos), "side": 1 if day.at[s, "last"] > bars["close"].iat[pos] else -1})
        return engine.make_orders(rows)


class SubtleCheat(examples.MovingAverageCross):
    """A moving average centred on the bar: half of its window is in the future."""
    name = "subtle_cheat"

    def orders(self, bars):
        close = bars["close"]
        diff = (close.rolling(30, center=True).mean() - close.rolling(120).mean()).to_numpy()
        prev = np.concatenate(([np.nan], diff[:-1]))
        minute = strategies.et_minute(bars)
        ok = (minute >= 585) & (minute < 900)
        pos = np.flatnonzero(ok & (diff > 0) & (prev <= 0))
        return engine.make_orders({"bar": pos, "side": 1, "stop_ticks": 40.0, "target_ticks": 80.0})


def test_lookahead_is_caught(bars):
    cheat = strategies.run(Cheat(), bars)
    assert cheat.metrics()["sharpe"] > 5                       # it looks wonderful
    assert strategies.check_causal(Cheat(), bars)              # and is caught
    problems = strategies.check_causal(SubtleCheat(), bars)
    assert problems and "hidden" in problems[0]


def test_unknown_symbol_needs_an_instrument(bars):
    other = bars.assign(symbol="XYZ")
    with pytest.raises(ValueError):
        strategies.run(examples.MovingAverageCross(), other)
    r = strategies.run(examples.MovingAverageCross(), other, instrument=engine.Instrument("XYZ", 0.25, 10.0))
    assert len(r.trades) > 0
    with pytest.raises(ValueError):
        examples.OpeningRangeBreakout().orders(other)
    with pytest.raises(ValueError):
        examples.MovingAverageCross(fast=50, slow=20).orders(bars)


def test_the_synthetic_tape_has_no_edge():
    """Negative control: before costs, stop, limit and market entries all earn nothing on the synthetic data."""
    rng = np.random.default_rng(3)
    ticks = []
    for seed in (1, 2):
        b = synth.generate("SYNES", "2022-01-03", "2022-12-30", seed=seed).reset_index(drop=True)
        minute = strategies.et_minute(b)
        pos = np.flatnonzero((minute >= 600) & (minute < 900) & (minute % 20 == 0))
        side = rng.choice([1, -1], len(pos))
        close = b["close"].to_numpy()[pos]
        for kind, offset in (("market", 0.0), ("stop", 3.0), ("limit", -3.0)):
            orders = engine.make_orders({"bar": pos, "side": side, "type": kind, "price": close + side * offset,
                                         "valid_bars": 15, "stop_ticks": 24.0, "target_ticks": 24.0, "max_bars": 60})
            t = engine.simulate(b, orders, engine.INSTRUMENTS["SYNES"], engine.CostModel(0, 0, 0, 0)).trades
            ticks.append(((kind, seed), t["gross"] / 12.5))
    for kind in ("market", "stop", "limit"):
        g = pd.concat([v for (k, _), v in ticks if k == kind])
        assert len(g) > 1500
        assert abs(g.mean() / g.std() * np.sqrt(len(g))) < 3.5, kind


def test_cli_backtest(tmp_path, capsys):
    from futures_workbench import cli, data
    path = str(tmp_path / "bars.csv.gz")
    data.save(synth.generate("SYNES", "2023-01-02", "2023-03-31"), path)
    out = str(tmp_path / "trades.csv")
    assert cli.main(["backtest", "--data", path, "--strategy", "orb", "--param", "range_minutes=30", "--param", "target_r=1", "--trades", out, "--check-causal"]) == 0
    text = capsys.readouterr().out
    assert "'range_minutes': 30" in text and "lookahead test: passed" in text and "profit factor" in text
    assert len(pd.read_csv(out)) > 10
