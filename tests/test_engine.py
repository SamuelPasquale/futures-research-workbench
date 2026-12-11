import datetime as dt

import numpy as np
import pandas as pd
import pytest

from futures_workbench import engine
from futures_workbench.engine import CostModel, Instrument, make_orders, simulate

INST = Instrument("TEST", 0.25, 50.0)
FREE = CostModel(0.0, 0.0, 0.0, 1.0)
COST = CostModel(2.0, 1.0, 2.0, 1.0)


def bars(rows, start="2024-01-03 14:30", contract="H24", session=None):
    """rows: (open, high, low, close). One-minute bars from 09:30 ET on 2024-01-03 unless start is given (UTC)."""
    ts = pd.date_range(start, periods=len(rows), freq="1min", tz="UTC")
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
    df.insert(0, "ts", ts)
    df["session"] = session or (ts.tz_convert("America/New_York") + pd.Timedelta(hours=6)).date
    df["symbol"], df["contract"], df["volume"] = "TEST", contract, 100
    return df


FLAT = (100.0, 100.5, 99.5, 100.0)


def one(result):
    assert len(result.trades) == 1
    return result.trades.iloc[0]


def test_market_entry_fills_next_open_with_costs():
    b = bars([FLAT, (101, 101.5, 100.5, 101), (101, 103.5, 100.75, 103), FLAT])
    r = simulate(b, [{"bar": 0, "side": 1, "stop_ticks": 8, "target_ticks": 8}], INST, COST)
    t = one(r)
    assert (t.entry_bar, t.entry_raw, t.entry_price) == (1, 101.0, 101.25)       # next bar's open, 1 tick worse
    assert (t.exit_bar, t.reason, t.exit_raw, t.exit_price) == (2, "target", 103.0, 103.0)   # target: no slippage
    assert t.gross == 2.0 * 50 and t.slippage == 1 * 0.25 * 50 and t.commission == 4.0
    assert t.net == t.gross - t.slippage - t.commission
    assert r.daily.sum() == t.net


def test_nothing_fills_on_the_signal_bar_or_without_a_next_bar():
    b = bars([FLAT, FLAT])
    r = simulate(b, [{"bar": 1, "side": 1}], INST, FREE)
    assert len(r.trades) == 0 and r.orders["status"].iat[0] == "no_data"


def test_stop_entry_fills_at_price_or_worse_open():
    b = bars([FLAT, (100, 100.5, 99.5, 100.25), (100.25, 102, 100, 101.5), FLAT, FLAT])
    r = simulate(b, [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "valid_bars": 3, "max_bars": 1}], INST, COST)
    t = one(r)
    assert (t.entry_bar, t.entry_raw, t.entry_price) == (2, 101.0, 101.25)
    assert (t.reason, t.exit_bar, t.exit_raw, t.exit_price) == ("time", 3, 100.0, 99.75)   # forced exit at the open, 1 tick worse
    gap = bars([FLAT, (102, 102.5, 101.5, 102), FLAT, FLAT])
    t = one(simulate(gap, [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "max_bars": 1}], INST, FREE))
    assert t.entry_raw == 102.0                                                   # opened beyond the stop: filled at the open
    short = bars([FLAT, (100, 100.25, 98.5, 99), FLAT, FLAT])
    t = one(simulate(short, [{"bar": 0, "side": -1, "type": "stop", "price": 99.0, "max_bars": 1}], INST, FREE))
    assert (t.entry_raw, t.side) == (99.0, -1)
    r = simulate(b, [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "valid_bars": 1}], INST, FREE)
    assert len(r.trades) == 0 and r.orders["status"].iat[0] == "expired"          # the order had expired before price got there


def test_limit_needs_a_trade_through():
    touch = bars([FLAT, (100, 100.25, 99.0, 99.5), (99.5, 99.75, 98.75, 99), FLAT, FLAT])
    order = {"bar": 0, "side": 1, "type": "limit", "price": 99.0, "valid_bars": 1, "max_bars": 1}
    assert len(simulate(touch, [order], INST, FREE).trades) == 0                  # bar 1 only touches 99.00
    t = one(simulate(touch, [{**order, "valid_bars": 2}], INST, COST))
    assert (t.entry_bar, t.entry_raw, t.entry_price) == (2, 99.0, 99.0)           # bar 2 trades through; no slippage on a limit
    t = one(simulate(touch, [order], INST, CostModel(0, 0, 0, 0)))
    assert t.entry_bar == 1                                                       # with trade-through switched off a touch fills
    gap = bars([FLAT, (98, 98.5, 97.5, 98), FLAT, FLAT])
    t = one(simulate(gap, [order], INST, FREE))
    assert t.entry_raw == 98.0                                                    # a better open is the fill


def test_stop_beats_target_and_gaps_fill_at_the_open():
    both = bars([FLAT, (100, 100, 100, 100), (100, 103, 97, 100), FLAT])
    t = one(simulate(both, [{"bar": 0, "side": 1, "stop": 98.0, "target": 102.0}], INST, COST))
    assert (t.reason, t.exit_raw, t.exit_price) == ("stop", 98.0, 97.5)           # 2 ticks of stop slippage
    gap = bars([FLAT, (100, 100, 100, 100), (96, 96.5, 95.5, 96), FLAT])
    t = one(simulate(gap, [{"bar": 0, "side": 1, "stop": 98.0}], INST, FREE))
    assert (t.reason, t.exit_raw) == ("stop", 96.0)                               # opened through the stop
    lucky = bars([FLAT, (100, 100, 100, 100), (104, 104.5, 103.5, 104), FLAT])
    t = one(simulate(lucky, [{"bar": 0, "side": 1, "target": 102.0}], INST, FREE))
    assert (t.reason, t.exit_raw) == ("target", 104.0)                            # opened beyond the target
    short = bars([FLAT, (100, 100, 100, 100), (100, 102.5, 99, 100), FLAT])
    t = one(simulate(short, [{"bar": 0, "side": -1, "stop": 102.0, "target": 98.0}], INST, FREE))
    assert (t.reason, t.exit_raw, t.gross) == ("stop", 102.0, -100.0)
    almost = bars([FLAT, (100, 100, 100, 100), (100, 102.0, 100, 101), FLAT, FLAT])
    r = simulate(almost, [{"bar": 0, "side": 1, "target": 102.0, "max_bars": 2}], INST, FREE)
    assert one(r).reason == "time"                                                # the target was touched, not traded through


def test_entry_bar_is_treated_conservatively():
    # a stop entry at 101 on a bar that also trades 103 (the target) and 99 (the stop): only the stop is believed
    b = bars([FLAT, (100, 103.5, 98.5, 100), FLAT, FLAT])
    t = one(simulate(b, [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "stop": 99.0, "target": 103.0}], INST, FREE))
    assert (t.entry_bar, t.exit_bar, t.reason) == (1, 1, "stop")
    b = bars([FLAT, (100, 103.5, 99.5, 103), (103, 103, 102.5, 102.75), FLAT, FLAT])
    t = one(simulate(b, [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "stop": 99.0, "target": 103.0, "max_bars": 2}], INST, FREE))
    assert (t.reason, t.exit_bar) == ("time", 3)                                  # the entry bar's 103.50 is not credited
    # a market entry fills at the open, so its first bar counts in full
    b = bars([FLAT, (100, 103.5, 99.5, 103), FLAT])
    t = one(simulate(b, [{"bar": 0, "side": 1, "stop": 99.0, "target": 103.0}], INST, FREE))
    assert (t.reason, t.exit_bar) == ("target", 1)


def test_flat_time_and_session_end():
    late = bars([FLAT] * 6, start="2024-01-03 21:52")                             # 16:52 to 16:57 ET
    r = simulate(late, [{"bar": 0, "side": 1}, {"bar": 3, "side": 1}], INST, FREE)
    t = one(r)
    assert (t.entry_bar, t.exit_bar, t.reason) == (1, 3, "flat")                  # out at the 16:55 open
    assert list(r.orders["status"]) == ["filled", "after_flat_time"]              # no entries from 16:55
    r = simulate(late, [{"bar": 0, "side": 1}], INST, FREE, flat_time=None)
    assert len(r.trades) == 0 and r.open_at_end == 1 and r.orders["status"].iat[0] == "open_at_end"
    # a day that ends early: the position is closed at the next session's first bar
    two = pd.concat([bars([FLAT] * 3, start="2024-01-03 14:30"), bars([(105, 105.5, 104.5, 105)] * 3, start="2024-01-03 23:00")], ignore_index=True)
    t = one(simulate(two, [{"bar": 0, "side": 1}], INST, FREE))
    assert (t.reason, t.exit_bar, t.exit_raw) == ("flat", 3, 105.0)
    assert t.entry_session == dt.date(2024, 1, 3) and t.exit_session == dt.date(2024, 1, 4)


def test_exit_before_a_contract_change():
    a = bars([FLAT] * 3, start="2024-03-07 14:30", contract="H24")
    b = bars([(110, 110.5, 109.5, 110)] * 3, start="2024-03-07 14:33", contract="M24")
    both = pd.concat([a, b], ignore_index=True)
    t = one(simulate(both, [{"bar": 0, "side": 1}], INST, FREE, flat_time=None))
    assert (t.reason, t.exit_bar, t.exit_raw) == ("roll", 2, 100.0)               # the old contract's last close, not the new price


def test_one_position_at_a_time_and_oco():
    b = bars([FLAT] * 3 + [(100, 102.5, 100, 102)] + [FLAT] * 4)
    orders = [{"bar": 0, "side": 1, "target": 102.0}, {"bar": 1, "side": -1, "max_bars": 1}, {"bar": 4, "side": -1, "max_bars": 1}]
    r = simulate(b, orders, INST, FREE)
    assert list(r.orders["status"]) == ["filled", "skipped_busy", "filled"]
    assert len(simulate(b, orders, INST, FREE, allow_overlap=True).trades) == 3
    # a working order blocks later ones even if it never fills
    r = simulate(b, [{"bar": 0, "side": 1, "type": "stop", "price": 110.0, "valid_bars": 3}, {"bar": 1, "side": 1, "max_bars": 1}, {"bar": 4, "side": 1, "max_bars": 1}], INST, FREE)
    assert list(r.orders["status"]) == ["expired", "skipped_busy", "filled"]
    # OCO: the alternative that fills first wins, the other is cancelled
    b = bars([FLAT, FLAT, (100, 100.25, 98.5, 99), (99, 102, 99, 101.5), FLAT, FLAT])
    pair = [{"bar": 0, "side": 1, "type": "stop", "price": 101.0, "valid_bars": 4, "oco": 7, "max_bars": 1},
            {"bar": 0, "side": -1, "type": "stop", "price": 99.0, "valid_bars": 4, "oco": 7, "max_bars": 1}]
    r = simulate(b, pair, INST, FREE)
    assert one(r).side == -1 and list(r.orders["status"]) == ["cancelled_oco", "filled"]
    # both in one bar: the price nearer the open is taken first
    b = bars([FLAT, (100.5, 101.5, 98.5, 100), FLAT, FLAT])
    assert one(simulate(b, pair, INST, FREE)).side == 1


def test_mae_mfe_and_metrics():
    b = bars([FLAT, (100, 101, 99, 100), (100, 100.5, 97.5, 98), (98, 103, 98, 102.5), FLAT, FLAT])
    r = simulate(b, [{"bar": 0, "side": 1, "max_bars": 3}], INST, FREE)
    t = one(r)
    assert (t.mae, t.mfe) == (2.5 * 50, 3.0 * 50) and t.bars_held == 3
    m = r.metrics()
    assert m["trades"] == 1 and m["net"] == t.net and m["win_rate"] == 0.0 and m["max_drawdown"] == 0.0
    assert simulate(b, [], INST, FREE).metrics() == {"trades": 0, "sessions": 1, "net": 0.0}
    daily = pd.Series([100.0, -300.0, 50.0, 200.0])
    trades = pd.DataFrame({"net": [100.0, -300.0, 50.0, 200.0], "gross": 0.0, "slippage": 0.0, "commission": 0.0})
    m = engine.metrics(trades, daily)
    assert m["max_drawdown"] == 300.0 and m["profit_factor"] == pytest.approx(350 / 300) and m["win_rate"] == 0.75


def test_order_validation():
    for bad in ([{"bar": 0}], [{"bar": 0, "side": 2}], [{"bar": 0, "side": 1, "type": "stop"}], [{"bar": 0, "side": 1, "type": "iceberg"}],
                [{"bar": 0, "side": 1, "qty": 0}], [{"bar": 0, "side": 1, "colour": "red"}]):
        with pytest.raises(ValueError):
            make_orders(bad)
    assert len(make_orders([])) == 0
    with pytest.raises(ValueError):
        simulate(bars([FLAT, FLAT]).iloc[::-1], [], INST)
    assert CostModel(2, 1, 2, 1).stressed(1.5) == CostModel(2, 2.5, 3.5, 1)
    t = one(simulate(bars([FLAT, FLAT, FLAT, FLAT]), [{"bar": 0, "side": -1, "qty": 3, "max_bars": 1}], INST, COST))
    assert t.commission == 12.0 and t.slippage == 2 * 0.25 * 50 * 3
