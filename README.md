# futures-research-workbench

A local research workbench for systematic futures strategies. The goal is one tool that makes it hard to fool yourself:
backtests with explicit fill and cost models, a ledger that counts every variant you try, overfitting statistics that use
that count, and a prop account simulator that judges the result against an account's real rules.

It runs on your own machine. Nothing leaves it.

> **Status: early.** This repository is being built in the open, phase by phase. What is listed under "Works today"
> is tested and usable. Everything else is a plan, not a promise.

## Works today

### Synthetic 1-minute futures data

```bash
pip install -e .
fwb synth --start 2021-01-04 --end 2024-12-31
```

```
SYNES: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 16.6% -> data/synthetic/SYNES_1m.csv.gz
SYNNQ: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 22.2% -> data/synthetic/SYNNQ_1m.csv.gz
```

Two instruments, `SYNES` and `SYNNQ`, shaped like an equity index future and a more volatile cousin. The tape is
**synthetic**: it is not market data and is not derived from market data. It has the features that make intraday futures
research easy to get wrong:

- a 23-hour session (18:00 to 17:00 US Eastern), a daily break, weekends and daylight saving changes;
- an intraday volatility pattern with a quiet overnight, bursts at 03:00, 08:30 and 10:00, and a U shape over the cash session;
- volatility that clusters and rises after down days, and fat-tailed minute returns;
- session-open gaps, larger after a weekend;
- quarterly contracts with a carry basis, so the front-contract series jumps at each roll and has to be adjusted;
- two instruments that share a market factor;
- prices on a tick grid, and volume that follows the volatility pattern;
- highs and lows drawn as the extremes of a continuous path between open and close, so a resting order that is touched
  inside a bar is filled at a fair price (tested: market, stop and limit entries all earn nothing before costs).

It has no edge by construction: returns do not depend on anything a strategy could know in advance. A strategy that
"works" on it is overfitted, which makes it a useful negative control for every check in this workbench.

Generation is deterministic. The same seed and symbol give the same bar for the same minute whatever range you ask for.

From Python:

```python
from futures_workbench import synth
bars = synth.generate("SYNES", "2023-01-02", "2023-12-29", seed=7)
print(synth.describe(bars))
```

| Column | Meaning |
|---|---|
| `ts` | Bar start, UTC |
| `session` | The date the session ends on (a session opens at 18:00 ET the evening before) |
| `symbol`, `contract` | `SYNES` or `SYNNQ`, and the front contract, for example `H24` |
| `open`, `high`, `low`, `close`, `volume` | The bar |

Not modelled: exchange holidays and early closes, bid and ask, the order book, and anything about a real market's level
or history.

### Import and check your own data

```bash
fwb import "ES 03-24.Last.txt" --format ninjatrader --out data/es.parquet --tick 0.25
fwb import bars.csv --format csv --symbol ES --tz America/Chicago --stamp end --out data/es.csv.gz
fwb import glbx-ohlcv-1m.csv --format databento --front --out data/es.parquet
fwb check data/es.parquet --tick 0.25
```

| Format | Reads |
|---|---|
| `ninjatrader` | NinjaTrader 8 minute-bar export (Tools > Historical Data > Export): UTC, stamped at the bar end |
| `databento` | OHLCV-1m files from your own Databento account: CSV, or DBN with `pip install databento` |
| `csv` | Any delimited file with a header. Column names are matched loosely (`timestamp`, `Date` + `Time`, `o/h/l/c`, `Vol`). You say which time zone the times are in and whether they mark the bar's start or end |

Everything becomes one bar table: UTC bar-start times, a `session` trade date (18:00 ET starts the next day's session),
the contract, OHLC and volume. Every later part of the workbench reads only that.

The import ends with the data checks. They look for the usual ways a bar file is wrong before a backtest quietly
inherits the problem:

```
WARNING closed_hours: 151 bars in the 17:00 to 18:00 ET break and 30 on the weekend: the time zone or the bar stamp (start or end) is probably wrong
WARNING time_zone: the busiest 8 hours start at 14:00 ET; for CME futures they normally start between 07:00 and 09:00 ET (the US day session), so the times may be in another zone
ERROR   duplicates: 50 bars repeat a time within one contract
INFO    rolls: 4 contract changes, mean absolute gap 26.31; prices are unadjusted, so use back_adjust() before computing indicators across a roll
```

Also checked: broken bars (high below the close), prices off the tick grid, missing weekdays, short sessions,
sessions holding several contracts, and a "continuous" file with unmarked roll jumps.

### Rolls without lookahead

```python
from futures_workbench import data, synth
chain = synth.generate("SYNES", "2023-01-02", "2023-12-29", contracts="all")   # every listed contract, as vendors deliver it
front = data.front_by_volume(chain)             # per session: the contract with the most volume in the PREVIOUS session
adjusted = data.back_adjust(front, chain)       # roll gaps removed; the newest contract keeps its traded prices
```

`front_by_volume` picks each session's contract from the day before, so a backtest never knows a roll date in advance.
`back_adjust` measures each gap where both contracts traded (the two closes of the last session before the roll) and
shifts earlier bars by difference or by ratio. It keeps an `adjustment` column so fills can still use traded prices.

Not yet: a download command for your own vendor key, and holiday calendars in the session checks.

### Backtest with one set of fill rules

```bash
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy orb --check-causal
```

```
orb {'range_minutes': 15, 'entry_until': '11:00', 'target_r': 1.5, 'min_range_ticks': 8, 'tick': None}
costs: 2 per side, 1 tick(s) on market and stop-entry fills, 1 on stop exits
  trades                      509
  sessions                    520
  net                         -3,298.50
  gross                       9,112.50
  slippage                    10,375.00
  commission                  2,036.00
  win rate                    43.6%
  average trade               -6.48
  profit factor               0.99
  Sharpe (daily, annualised)  -0.10
  max drawdown                39,936.75
  exits: stop 271, target 188, flat 50
  lookahead test: passed
```

That is an opening range breakout on two years of the synthetic tape, which has no edge: the gross figure is noise and
the costs are real. A result like this is what an honest engine should show on random data.

A strategy only turns bars into **orders**. One simulator turns orders into trades, so every strategy is measured the
same way and the optimistic assumptions have one place to hide. The rules, in full in
[`engine.py`](src/futures_workbench/engine.py):

- An order placed on a bar is live from the next bar. Nothing fills on the bar that produced the signal.
- Market and stop entries pay slippage. A stop fills at its price, or at the open when a bar opens beyond it.
- A limit, and a profit target, fills only when price trades **through** it by a tick. A touch is not a fill.
- When one bar reaches both the stop and the target, the stop is taken.
- On the bar where a stop or limit entry fills, the stop counts and the target is never credited.
- Positions are closed by a flat time (default 16:55 ET) and before a contract change.
- A trade still open when the data ends is dropped and reported, not marked to market.

Costs are separate and explicit: commission per side, and slippage in ticks by fill type. `CostModel().stressed(1)` adds a
tick to every market and stop fill; rerun a result with it before believing it.

#### Write a strategy

```python
from dataclasses import dataclass
import numpy as np
from futures_workbench import data, engine, strategies

@dataclass
class FadeTheOpen:
    """Example only: at 10:00 ET, trade against the move since 09:30."""
    stop_ticks: int = 30
    name: str = "fade_the_open"

    @property
    def params(self):
        return {"stop_ticks": self.stop_ticks}

    def orders(self, bars):
        minute = strategies.et_minute(bars)                 # 09:30 = 570
        day = bars["session"].to_numpy()
        open_ = bars["open"].to_numpy()
        rows = []
        for b in np.flatnonzero(minute == 599):             # the bar that closes at 10:00
            first = b - 29
            if first < 0 or day[first] != day[b] or minute[first] != 570:
                continue
            move = bars["close"].iat[b] - open_[first]
            if move:
                rows.append({"bar": int(b), "side": -int(np.sign(move)), "stop_ticks": float(self.stop_ticks), "target_ticks": 60.0})
        return engine.make_orders(rows)

bars = data.load("data/synthetic/SYNES_1m.csv.gz")
result = strategies.run(FadeTheOpen(), bars)
print(result.metrics())
print(strategies.check_causal(FadeTheOpen(), bars))        # [] = no lookahead found
```

An order is a row: `bar` (the signal bar), `side`, and optionally `type` (market, stop, limit), `price`, `valid_bars`,
`stop` / `target` (prices) or `stop_ticks` / `target_ticks`, `max_bars`, and `oco` for alternatives.

#### The lookahead test

`check_causal` picks orders the strategy placed, hides every bar after each order's signal bar, and runs the strategy
again. An order that changes or disappears was using data it could not have had. The test suite includes two cheating
strategies, one obvious (it reads the day's close) and one subtle (a centred moving average), and both are caught.
Passing does not prove a strategy is clean. Failing proves it is not.

#### Example strategies

| Name | What it shows |
|---|---|
| `orb` | Opening range breakout: stop entries, an OCO pair, order expiry |
| `sma_cross` | Moving-average crossover: market entries, tick stops and targets, indicators across rolls |
| `donchian` | Daily channel breakout: levels carried across sessions and rolls, volatility-sized stops |

They are textbook examples of the interface. None is claimed to be profitable.

## Roadmap

| Phase | Part | State |
|---|---|---|
| 1 | Repository, private-material scan in CI, synthetic data generator | done |
| 2 | Data layer: importers for your own CSV, NinjaTrader and Databento files, roll adjustment, data checks | done (vendor download command still to come) |
| 3 | Strategy interface, fill simulator and cost model, three textbook example strategies | done |
| 4 | Trial ledger, pre-registration, sealed holdout, overfitting checks (deflated Sharpe, PBO, SPA, permutation nulls) | next |
| 5 | Portfolio builder and tear sheets | planned |
| 6 | Prop account simulator with dated, sourced rule sets and a size sweep | planned |
| 7 | Browser UI on the engine, and a read-only demo on synthetic data | planned |
| 8 | Docs, install guides, first release | planned |

## Data policy

This repository contains no market data and never will. Market data is licensed, and most licences forbid passing it on.
The workbench ships a synthetic generator and importers for data you already hold.

## Development

```bash
pip install -e ".[dev]"
pytest
python scripts/scan_private.py
```

## Disclaimer

Research software. Not trading or investment advice. No strategy with an edge is included. Futures trading carries
substantial risk of loss. MIT License, no warranty.
