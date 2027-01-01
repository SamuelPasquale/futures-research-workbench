# futures-research-workbench

The Futures Research Workbench is an open source application for backtesting and validating futures trading strategies. It measures historical
performance, evaluates whether the results are statistically reliable, and estimates how a strategy would perform in a prop firm account.
I designed the software to run on a personal computer, where all data and strategies remain private.

![The portfolio page, with sample results](docs/ui_portfolio.png)

## Features

- **Strategy testing:** The application runs a strategy on historical data, deducts commissions and slippage, and records every trade. Sample
  prices, three textbook examples and four strategies based on published research are included.
- **Strategy development:** A strategy can be assembled from menus, written in Python or uploaded as a file. Many variations can be tested at
  once to determine whether the result depends on one exact setting.
- **Validation:** The application records the number of variations tested and adjusts the performance statistics accordingly. It also tests for
  lookahead bias, which occurs when a strategy uses information that would not have been available at the time, and can reserve a final period of data
  for one out-of-sample test.
- **Portfolio construction:** Backtests and trade lists from NinjaTrader or other programs can be combined and evaluated as one portfolio. Each
  figure is updated as the size of a strategy is changed.
- **Prop firm account simulation:** A strategy or portfolio is simulated many times under the published rules of an account. The results include the
  probability of passing the evaluation, the probability of receiving a payout, the time that both take, and the amount remaining after fees. The published
  rules of 29 accounts from six firms are included, and others can be entered.
- **Several accounts:** A plan can add copied accounts over time. The application estimates how much of the trader's own money is needed, how much
  each payout adds to a reserve for fees, and whether another account is worth its cost.
- **Portfolio search:** For a selected account, the application searches for the strategies and sizes with the highest average amount
  remaining after fees, within limits on the probability of a net loss and the time to the first payout. Part of the history is excluded from the search and
  reserved for out-of-sample validation.
- **Live results:** Actual trades can be imported and displayed in a calendar with the profit of each day, week and month. The page also tracks the
  distance of the account from its profit target and its maximum loss.
- **Monitor:** The actual results are compared with the range expected from the backtest, for the whole account and for each strategy.
- **Performance reports:** Any strategy, trade list or portfolio can be saved as a tear sheet, a single HTML file that opens without the software.

The same features are available as commands and as a Python package.

**[Demo on sample data](https://sampasquale.com/demo/)** · [Writing a strategy](docs/writing-a-strategy.md) · [Rule sets](docs/rule-sets.md) · [Changelog](CHANGELOG.md)

> **Status: 0.6.** All features described below are working and tested. Review the fill assumptions before relying on a result, and
> compare it with an established tool.

## Install

Requires Python 3.10 or newer. The only dependencies are numpy and pandas.

```bash
pip install git+https://github.com/SamuelPasquale/futures-research-workbench
```

For development:

```bash
git clone https://github.com/SamuelPasquale/futures-research-workbench
cd futures-research-workbench
pip install -e ".[dev]"
```

Optional extras include `[parquet]` for Parquet bar tables and `[databento]` for DBN files from your own Databento account.

## Getting started

```bash
fwb ui    # opens http://127.0.0.1:8765/ in your browser
```

1. **Look around:** On the Portfolio page, select **Use sample results** to load simulated results and a portfolio of them. Change the
   sizes, then open the performance report.
2. **Create a strategy:** On the Strategies page, select **Build from menus**, or **Upload a file** if you already have one.
   [Writing a strategy](docs/writing-a-strategy.md) explains the format of a strategy file, which is a short Python class.
3. **Run a backtest:** On the Backtest page, select your strategy and price data. **Make sample prices** generates two years of
   random prices when no other data is available. Save the result to use it in a portfolio.
4. **Test it in an account:** On the Prop accounts page, select a firm and an account size. To have the software choose the strategies
   and sizes, use **Find one for an account** on the Portfolio page.

![Tear sheet of an example strategy on synthetic data](docs/tearsheet_orb.png)

This is the tear sheet of the opening range breakout example, saved with its **Save PNG** button. The price data is random and has no edge, so
the strategy loses money after costs, which is the expected result.

## Command line tour

```bash
fwb synth                                                     # synthetic 1-minute bars: no market data needed
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy orb --check-causal --trades orb.csv --tearsheet orb.html
fwb sweep --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross --grid fast=10,20,30 --grid slow=90,180 --ledger trials.jsonl
fwb account --trades orb.csv --rules "LucidFlex 50K"           # the rules of an included account
fwb ui                                                        # the same in a browser, on this machine only
python examples/custom_strategy.py                            # a strategy of your own, start to finish
```

The synthetic data contains no edge, so none of the strategies in this tour should show one after correction. If one does, there is an
error in the workbench.

| Part | What it does | Command |
|---|---|---|
| Data | Generates synthetic bars, imports bars you already have, handles rolls and checks the data for problems | `fwb synth`, `fwb import`, `fwb check` |
| Engine | Converts orders to trades under one set of fill and cost assumptions, and tests a strategy for lookahead bias | `fwb backtest` |
| Overfitting checks | Logs every trial, keeps a holdout period separate, and calculates the deflated Sharpe, PBO and other statistics | `fwb sweep`, `fwb ledger` |
| Portfolio | Combines trade lists, calculates correlations and writes HTML tear sheets | `fwb portfolio` |
| Prop account | Simulates the evaluation and funded stages at different position sizes, using the included accounts or custom account rules | `fwb account` |
| Browser UI | Loads files, creates strategies, runs backtests, builds portfolios and simulates accounts from a local web page, and can write a static demo | `fwb ui`, `fwb demo` |

## Guide

### Synthetic 1-minute futures data

```bash
fwb synth --start 2021-01-04 --end 2024-12-31
```

```
SYNES: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 16.6% -> data/synthetic/SYNES_1m.csv.gz
SYNNQ: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 22.2% -> data/synthetic/SYNNQ_1m.csv.gz
```

This generates two instruments, `SYNES`, which is modeled on an equity index future, and `SYNNQ`, a more volatile version. The data is
**synthetic**. It is not market data and is not derived from market data. It includes the features that make intraday futures research
difficult:

- a 23-hour session (18:00 to 17:00 US Eastern), a daily break, weekends and daylight saving changes;
- an intraday volatility pattern with a quiet overnight, bursts at 03:00, 08:30 and 10:00, and a U shape over the cash session;
- volatility that clusters and rises after down days, and fat-tailed minute returns;
- session-open gaps, larger after a weekend;
- quarterly contracts with a carry basis, so the front-contract series jumps at each roll and has to be adjusted;
- two instruments that share a market factor;
- prices on a tick grid, and volume that follows the volatility pattern;
- highs and lows drawn as the extremes of a continuous path between the open and the close, so that resting orders fill at a fair
  price (tests confirm that market, stop and limit entries make nothing before costs).

Returns do not depend on any information available in advance. Any strategy that appears to work on this data is overfitted, which makes
it a useful control for the other parts of the workbench.

The generator is deterministic. The same seed and symbol produce the same bar for the same minute, regardless of the date range.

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

Exchange holidays, early closes, the bid and ask, the order book, and the price history of real markets are not modeled.

### Get your own data

The workbench needs 1-minute price bars. None are included, because most data licenses do not allow sharing them, but any of these sources works:

| Source | What it has | Cost | What to download |
|---|---|---|---|
| [NinjaTrader 8](https://static.ninjatrader.com/support/helpGuides/nt8/exporting.htm) | Futures, as far back as your data connection provides | Depends on your data connection | Tools > Historical Data > Export, interval Minute, data type Last. Each contract is saved as a `.txt` file |
| [Databento](https://databento.com/docs/portal/batch-download) | CME futures and other markets | By the amount of data, with [$125 of free credit](https://databento.com/docs/faqs/usage-pricing-and-data-credits) for new accounts | Dataset `GLBX.MDP3`, schema `ohlcv-1m`, encoding CSV with the symbol field on. `NQ.FUT` covers every NQ contract |
| [FirstRate Data](https://firstratedata.com/) | Futures, stocks and ETFs | Paid, with two-week samples | 1-minute files, in US Eastern time and stamped at the start of the bar |
| [HF Data Library](https://hfdatalibrary.com/) | US stocks and ETFs from March 2022, regular hours only | Free with an account, for academic and educational research | 1-minute CSV files, in US Eastern time |

Check the provider's current price and its license terms on sharing the data, which can also cover results calculated from it.

#### File types

Load files from the Library page in the browser or with `fwb import`:

| File | `--format` | What the workbench expects |
|---|---|---|
| `.txt` from NinjaTrader 8 | `ninjatrader` | The export as it is, in UTC and stamped at the end of the bar. The symbol and contract come from the file name |
| `.csv` from Databento | `databento` | The columns `ts_event`, `open`, `high`, `low`, `close`, `volume` and `symbol` |
| `.dbn` or `.dbn.zst` from Databento | `databento` | The same data in Databento's own format, which also needs `pip install databento` |
| `.csv` or `.txt` from anywhere else | `csv` | A header row with a time column (or separate date and time columns), open, high, low and close. Volume and contract are optional, although `noise_area_momentum` needs volume |

Column names are matched loosely, so `timestamp`, `Date` + `Time`, `o/h/l/c` and `Vol` all work. For a `csv` file you also state the time zone
and whether each time marks the start or the end of the bar.

```bash
fwb import "ES 03-24.Last.txt" --format ninjatrader --out data/es.parquet --tick 0.25
fwb import glbx-ohlcv-1m.csv --format databento --symbol NQ --front --out data/nq.parquet --tick 0.25
fwb import bars.csv --format csv --symbol ES --tz America/New_York --stamp start --out data/es.csv.gz
fwb check data/es.parquet --tick 0.25
```

`--front` keeps the most active contract of each session when a file holds several, as the Databento download does. Saving to `.parquet`
needs the `[parquet]` extra, while `.csv.gz` works without it.

Every import produces one bar table with UTC bar-start times, a `session` trade date (18:00 ET starts the next day's session), the
contract, OHLC and volume. All other parts of the workbench read this table.

The import then runs a set of data checks for the most common problems in bar files:

```
WARNING closed_hours: 151 bars in the 17:00 to 18:00 ET break and 30 on the weekend: the time zone or the bar stamp (start or end) is probably wrong
WARNING time_zone: the busiest 8 hours start at 14:00 ET; for CME futures they normally start between 07:00 and 09:00 ET (the US day session), so the times may be in another zone
ERROR   duplicates: 50 bars repeat a time within one contract
INFO    rolls: 4 contract changes, mean absolute gap 26.31; prices are unadjusted, so use back_adjust() before computing indicators across a roll
```

Other checks include broken bars (such as a high below the close), prices off the tick grid, missing weekdays, short sessions, sessions
with several contracts, and "continuous" files with unmarked roll jumps.

### Rolls without lookahead

```python
from futures_workbench import data, synth
chain = synth.generate("SYNES", "2023-01-02", "2023-12-29", contracts="all")   # every listed contract, as vendors deliver it
front = data.front_by_volume(chain)             # per session: the contract with the most volume in the PREVIOUS session
adjusted = data.back_adjust(front, chain)       # roll gaps removed; the newest contract keeps its traded prices
```

`front_by_volume` selects the contract for each session using the previous day's volume, so roll dates are never known in advance.
`back_adjust` measures the gap between contracts from their closes in the last session before the roll, and adjusts the earlier bars by
the difference or the ratio. An `adjustment` column is kept so that fills can use the prices actually traded.

A download command for vendor data and holiday calendars for the session checks are not included yet.

### Backtest with one set of fill assumptions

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

This is an opening range breakout on two years of synthetic data. The gross profit is noise, which costs turn into a small loss, as expected on random data.

Strategies only generate **orders**. A single simulator converts all orders to trades, so every strategy is measured under the same
assumptions. The main assumptions are below, and the full version is in [`engine.py`](src/futures_workbench/engine.py):

- An order placed on a bar becomes active on the next bar, so nothing can fill on the bar that produced the signal.
- Market and stop entries pay slippage. A stop fills at its price, or at the open if the bar opens past it.
- Limit orders and profit targets only fill when the price trades **through** them by a tick. A touch is not counted as a fill.
- If one bar reaches both the stop and the target, the stop is assumed to be hit first.
- On the bar where a stop or limit entry fills, the stop is active but the target is not.
- Positions are closed at a set flat time (16:55 ET by default) and before a contract change.
- If a trade is still open when the data ends, it is excluded from the results and reported separately.

Costs include commission per side and slippage in ticks for each type of fill. `CostModel().stressed(1)` adds one tick to every market and
stop fill, and should be used to test how sensitive a result is to costs.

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

Each order is one row with a `bar` (the signal bar), a `side`, and optionally a `type` (market, stop, limit), `price`, `valid_bars`,
`stop` / `target` (prices) or `stop_ticks` / `target_ticks`, `max_bars`, `exit_bar` for an exit signal, and `oco` for alternatives.

#### The lookahead test

`check_causal` takes orders placed by the strategy, hides every bar after the signal bar, and runs the strategy again. An order that
changes or disappears was using data that was not available at the time. The test suite includes two strategies with deliberate
lookahead, one that reads the day's close and one that uses a centered moving average, and both are detected. The test catches most
lookahead errors, but not all of them.

#### Strategies based on published research

These are a few of the many strategies I have researched and tested. All four were profitable after costs in my own backtests on NQ
from 2010 to 2026, but they did not meet the stricter requirements for my own portfolio, so I am sharing them here. Each one is my
implementation of a strategy from a trading book or paper. The complete logic is in [`shared.py`](src/futures_workbench/strategies/shared.py), and every setting can be changed.

| Name | Market | Logic |
|---|---|---|
| `raschke_80_20` | NQ, MNQ | After a wide day that opens at one end of its range and closes at the other, fades a failed break of that day's low or high the next morning |
| `noise_area_momentum` | NQ, MNQ | Every 30 minutes, joins a move from the open that is larger than normal for that time of day, and leaves when price returns |
| `volatility_breakout` | NQ, MNQ | Enters on a move of half the prior day's range away from the open, and holds into the close |
| `first_hour_trend_day` | NQ, MNQ | After a quiet day, joins a first hour that opens at one end of its range and closes at the other, and holds into the close |

The results below are backtests of one NQ contract from January 2010 to September 2026, run on QuantConnect with CME futures data by AlgoSeek.
They include $2.25 per side in fees and slippage of 1 tick on entries and timed exits and 2 ticks on stops.

| Strategy | Trades | Net | Sharpe | Profit factor | Max drawdown | Tear sheet |
|---|---|---|---|---|---|---|
| `volatility_breakout` | 3,071 | $337,410 | 0.84 | 1.25 | $46,171 | [View](https://sampasquale.com/sheets/volatility_breakout.html) |
| `noise_area_momentum` | 3,890 | $226,630 | 0.69 | 1.20 | $37,404 | [View](https://sampasquale.com/sheets/noise_area_momentum.html) |
| `raschke_80_20` | 292 | $69,056 | 0.55 | 1.55 | $15,197 | [View](https://sampasquale.com/sheets/raschke_80_20.html) |
| `first_hour_trend_day` | 892 | $82,841 | 0.43 | 1.21 | $18,292 | [View](https://sampasquale.com/sheets/first_hour_trend_day.html) |

![Tear sheet of the volatility breakout, 2010 to 2026](docs/results/volatility_breakout.png)

- **Results:** All four lost money over 2010 to 2015, and the profit comes from 2016 onward. I developed and chose them on
  2016 to 2024 (2016 to 2026 for `raschke_80_20`, whose setting is the best of 108), so future results are likely to be weaker.
- **Data:** All four need 1-minute bars, including the overnight session for `raschke_80_20`. The synthetic data contains no edge, so results
  on it do not describe any of these strategies. Load your own NQ or MNQ data to evaluate them
  (see [Get your own data](#get-your-own-data)).
- **Sources:** `raschke_80_20` is my variant of the 80-20 setup in *Street Smarts* by Linda Raschke and Laurence Connors (1995).
  `noise_area_momentum` implements *Beat the Market* by Carlo Zarattini, Andrew Aziz and Andrea Barbon (2024) with one contract per trade.
  `volatility_breakout` is my variant of the breakout in *Long-Term Secrets to Short-Term Trading* by Larry Williams.
  `first_hour_trend_day` is my implementation of the trend day described by Linda Raschke.
- **Limits:** All four skip US holidays and early closes using a calendar calculation that does not include Good Friday or unscheduled closures.
  They are shared for research and are not trading advice.

#### Example strategies

| Name | What it shows |
|---|---|
| `orb` | Opening range breakout: stop entries, an OCO pair, order expiry |
| `sma_cross` | Moving-average crossover: market entries, tick stops and targets, indicators across rolls |
| `donchian` | Daily channel breakout: levels carried across sessions and rolls, volatility-sized stops |

These are textbook strategies included to demonstrate the interface. None of them are expected to be profitable.

### Sweeps and the trial ledger

The example below tests 32 variations of a moving-average crossover on data with no edge, with costs turned off, and selects the best one:

```bash
fwb sweep --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross \
  --grid fast=10,20,30,45 --grid slow=90,120,180,240 --grid target_ticks=40,80 \
  --commission 0 --slip 0 --ledger data/study.jsonl --holdout-start 2024-01-01
```

```
 fast  slow  target_ticks  trades        net  sharpe  profit_factor  max_drawdown
   10   180            40    1641  37,275.00    1.06           1.10     10,125.00
   45    90            80    1699  34,712.50    0.69           1.07     20,750.00
   45   120            40    1757  24,437.50    0.66           1.06     15,462.50
  ...

Best variant, judged against every trial in the ledger:
sma_cross {'fast': 10, 'slow': 180, 'stop_ticks': 40, 'target_ticks': 40, 'entry_from': '09:45', 'entry_until': '15:00'}  [research window]
  sessions 780   trades 1,641   net 37,275.00
  Sharpe (annual)                 1.06
  trials recorded for 'sma_cross'      33
  Sharpe expected from luck alone 1.02
  probabilistic Sharpe (vs 0)     0.967
  deflated Sharpe                 0.526
  Newey-West t                    1.82
  sign-flip p-value               0.037
  track record needed (days)      627
  ! 3.1 years of data, but the best of 33 unskilled trials is expected to show this Sharpe within 4.0 years
  ! deflated Sharpe 0.53 is below 0.95: not distinguishable from the best of 33 lucky tries
  probability of backtest overfitting (CSCV, 252 splits): 0.49
ledger: data/study.jsonl (33 entries)
```

The best variation has a Sharpe ratio of 1.06 over three years and 1,641 trades, with a p-value of 0.04. However, it is the best of 33 trials
on random data, where chance alone should produce a Sharpe ratio of about 1.02. After correction, the deflated Sharpe is 0.53, well below the
0.95 required for significance.

How it works:

- **Trial ledger:** `Study.run` and `Study.sweep` record each backtest in a ledger file, including the strategy, parameters, a fingerprint of
  the data, costs and result. Repeating a sweep doubles the count.
- **Hash chain:** Each entry includes the hash of the previous one. If a result is edited or deleted, `fwb ledger study.jsonl` reports where
  the chain breaks. This protects against accidental or selective changes, but not against rewriting the whole file.
- **Report card:** The deflated Sharpe (Bailey and Lopez de Prado 2014) compares the result to the best one expected from the same number of
  trials with no skill. The report also includes the probabilistic Sharpe, Newey-West t-statistic, sign-flip p-value, required track
  record, and minimum backtest length for the number of trials.
- **PBO:** The probability of backtest overfitting (Bailey, Borwein, Lopez de Prado and Zhu 2017) divides the data in half in many different
  ways and measures how often the best variation in one half finishes below the median in the other.
- **Holdout:** With `holdout_start` set, research runs never include data from that date on. `open_holdout` runs a finalized strategy on the
  holdout and records it in the ledger. Any additional use is counted and shown on every later report. `preregister` records the
  hypothesis and pass criteria, and the ledger shows whether this was done before or after the holdout was opened.

```python
from futures_workbench import data, research
from futures_workbench.strategies import examples

bars = data.load("data/synthetic/SYNES_1m.csv.gz")
study = research.Study("data/study.jsonl", holdout_start="2024-01-01")
sweep = study.sweep(examples.OpeningRangeBreakout, {"range_minutes": [5, 15, 30], "target_r": [1.0, 2.0]}, bars)
chosen = examples.OpeningRangeBreakout(**sweep.best_params())
print(research.card_text(study.report(study.run(chosen, bars))))
print(sweep.pbo()["pbo"])

study.preregister("orb", "the chosen variant, unchanged", criteria="holdout Sharpe above 0.5 after costs")
final = study.open_holdout(chosen, bars)
```

The deflated Sharpe depends on an accurate trial count. Variations tested in other tools are not in the ledger.

### Portfolios and tear sheets

Strategies traded in the same account are evaluated together, using the combined daily P&L of the book.

```bash
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy orb --trades orb.csv --tearsheet orb.html
fwb portfolio orb=orb.csv sma_cross=sma_cross.csv@2 donchian=donchian.csv --out book.html
```

```
3 components, 780 sessions
  net                         -154,893.25
  Sharpe (daily, annualised)  -1.37
  max drawdown                201,335.25
  sum of component drawdowns  224,655.75
  worst day                   -7,056.50
  mean pairwise correlation   0.02
component  size        net  sharpe  max_drawdown  share_of_net  corr_to_rest  net_on_worst_days  book_sharpe_without
      orb  1.00 -20,491.75   -0.40     57,515.75          0.13          0.10         -31,987.25                -1.40
sma_cross  2.00 -94,654.00   -0.99    124,983.00          0.61         -0.02        -147,572.00                -0.96
 donchian  1.00 -39,747.50   -1.27     42,157.00          0.26         -0.06         -10,073.50                -1.04
tear sheet -> book.html
```

(These are the three example strategies on data with no edge, after costs, so all of them lose money.)

For each strategy, the report includes its correlation to the rest of the book, its profit on the book's worst 5% of days, and the book's
Sharpe ratio without it. A strategy with an average Sharpe ratio can still improve the book if it makes money when the others lose, and a
strong standalone strategy may add little if it loses on the same days.

Trade lists from other tools can be included as well. `load_trades` reads a NinjaTrader Strategy Analyzer export (Trades tab, right click,
Export) or any CSV with an exit time and a profit column. These trades keep the fills from the original tool.

Tear sheets are single HTML files with no outside scripts, fonts or data. They work offline and can be opened from
the browser UI, or written with `--tearsheet` and `--out` as shown above. The **Save PNG** button saves the sheet as one image, for a chat or a
document.

| Tear sheet | Contents |
|---|---|
| All | Equity curve, drawdown, a table of results by period, and net by year. **More detail** opens the monthly results, the largest drawdowns, the rolling Sharpe ratio, the distribution of daily results and the results by weekday |
| Backtest | Adds the logic and settings, and under **More detail** the costs, exits, long and short trades, results by entry hour, and the report card with the overfitting statistics |
| Portfolio | Adds the headline figures, the size, result and contribution of each strategy, the monthly results, and the correlations between the strategies |

In Python, `render` and `render_portfolio` also accept `periods`, which sets the columns of the table and shades those parts of the equity
curve, including a holdout. `tearsheet.render_summary` draws the same sheet from results calculated in another program.

![Tear sheet of a portfolio of sample results](docs/tearsheet_book.png)

(The portfolio in this image is made of the included sample results, which are randomly generated trades with a built-in profit.)

### Prop account simulator

The outcome of a prop firm account depends as much on the rules as on the strategy, including the profit target, loss limits, payout
conditions and fees. The simulator resamples the strategy's daily history into many possible years and runs
each one through the full process: buying an evaluation, buying another after a failure, trading the funded account, taking payouts when
allowed, and starting over if the account is lost.

```bash
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross \
  --param fast=10 --param slow=180 --param target_ticks=40 --commission 0 --slip 0 --trades lucky.csv
fwb account --trades lucky.csv --rules "LucidFlex 50K" --sizes 1,2,3,5,8
```

```
rules: LucidFlex 50K (as of 2026-12-30; https://support.lucidtrading.com/en/articles/12945790)
history: 1,042 trading days, 800 with trades; 1,000 resampled paths of 12 months, blocks of 5 days
size pass rate days to pass funded lost P(payout) days to 1st payout mean cash median cash 10th pct cash P(net loss) mean fees 95th pct own money
   1       27%           11         93%       91%                 71     1,967       1,198        -1,818         36%     2,007              2,234
   2       17%            7         95%       77%                 92       757        -414        -3,887         55%     3,377              4,247
   3       15%            8         92%       70%                100       616      -1,093        -4,299         56%     3,507              4,656
   5       11%           10         93%       39%                126    -1,657      -3,175        -4,885         76%     3,620              5,254
   8        7%           15         93%       22%                141    -2,457      -3,363        -4,934         86%     3,497              5,345
```

(The input is the best variation from the sweep above, run without costs on data with no edge. The cash columns demonstrate the output and
are not a forecast.)

How to read it:

- **Position size:** Mean cash is highest at 1 contract and then declines, while the probability of a net loss for the year increases
  from 36% to 86%. The goal is a range of sizes where cash stays near its maximum and the probability of loss stays low, because a
  single good size between two bad ones is not reliable.
- **Funded lost:** The share of funded accounts lost during the simulation, which is high at every size. The more useful question is
  whether payouts occur first, and how many evaluations are needed to get there (mean fees).
- **Cash:** Net of fees and the profit split. The 10th percentile represents a bad year.
- **Own money:** The most money put in at one time before payouts cover it. The last column is exceeded in 5% of the simulated years.
- **Mean and median:** Mean cash can be positive with no edge, since a small number of favorable paths can offset the cost of a cheap evaluation.
  The median and the probability of a net loss are more reliable.

The published rules of 29 accounts from Lucid Trading, Tradeify, Topstep, Apex Trader Funding, MyFundedFutures and FundedNext are included.
Each one lists the date it was read and the firm's own pages it came from. Firms change their rules and prices often, so check those pages before
you rely on a result. I have no arrangement with any of these firms. [Rule sets](docs/rule-sets.md) lists the accounts and what could not be confirmed.
To change a rule or add an account:

```bash
fwb account --rules "LucidFlex 50K" --show-rules > my_firm.json    # edit the fields, set name, as_of and source
fwb account --trades lucky.csv --rules my_firm.json
```

| Modeled | Options |
|---|---|
| Maximum loss | static, trailing on end-of-day balance, or trailing on the intraday peak; optional lock level |
| Daily loss limit | loses the account, or stops trading for the day |
| Evaluation | profit target, minimum trading days, consistency rule, time limit, one-off or monthly fee, reset price, activation fee |
| Payouts | minimum profit, buffer left in the account, winning days, waiting period, consistency rule, share of the profit, caps that change with each payout, number of payouts, a loss limit that moves after a payout, profit split |

Trade lists written by `fwb backtest --trades` include the best and worst open profit of each trade, so intraday limits are tested against
intraday swings. Lists from other tools usually include closed P&L only, which understates the effect of intraday rules. If the order of
a day's high and low is unknown, the worse order is assumed.

News rules, position size and holding time rules, scaling plans, taxes, and anything a firm decides case by case are not modeled.
Resampling also assumes that future results follow the same distribution as the backtest, so a strategy that has stopped working will
still look good here.

### Browser UI

The same engine, statistics, portfolio reports and account simulator are available from a local web page.

```bash
fwb ui    # opens http://127.0.0.1:8765/
```

![Creating a strategy from menus](docs/ui_strategies.png)

- **Strategies:** Creates a strategy from menus, from code or from an uploaded file, shows the code of the included ones, and keeps notes on ideas and
  on the status of each strategy.
- **Backtest:** Runs a strategy with the selected settings and costs, tests it for lookahead bias, and saves the result. **Test variations** runs up to 60
  variations at once and evaluates whether the best result is statistically significant.
- **Portfolio:** Combines strategies at selected sizes, and updates the equity curve, monthly results, correlations and contributions immediately.
  The page can also search for a portfolio that suits an account, and compare up to four portfolios side by side. Portfolios can be
  compared to holding the market, have notes, and can be exported to a file.
- **Prop accounts:** Runs the portfolio or a single result through the rules of an account, compares evaluation and funded sizes, and follows one
  account day by day through the historical results. **Several accounts over time** tests a plan that adds copied accounts from the payouts.
- **Live results:** Displays actual trades in a calendar, with the trades of each day, totals by month and by strategy, and the progress of the
  account under its rules.
- **Monitor:** Compares actual trades with the range expected from the backtest, for the whole account and for each strategy.
- **Library:** Loads price data (CSV, NinjaTrader, Databento) and trade lists. Each file is checked before it is added. The page
  also lists every backtest that was run, because the number of variations tested affects the statistical significance of a result.

- **Pages of your own:** A folder in the workspace can add a page to the menu. [Pages of your own](docs/your-own-pages.md) explains the format.

![Portfolios found for one account, with sample results](docs/ui_find.png)

The portfolio search tests many combinations, so its best result is partly due to chance. It uses only the first 70% of the history, shows how each portfolio did in
the remaining 30%, and states how many combinations were tested.

![The Prop accounts page, with sample results](docs/ui_account.png)

The portfolio in the images of the page is made of the sample results included with the software. They are randomly generated trades with a
built-in profit, and are not backtests of any strategy.

Everything that is loaded or saved goes into one folder, `workspace` by default (`--workspace` selects another one). It contains your
data, strategies, results, rule sets, portfolios and trial ledger, separate from the package, so the software can be updated without changing
them. Removed files are moved to the `removed` folder inside it.

- **Strategy files:** A strategy file is a Python program and runs with your permissions. The page displays the file before it is run for
  the first time. Only add files that you wrote or have read.
- **Holdout:** With `--holdout-start 2024-01-01`, backtests from the page never use data from that date on.
- **Privacy:** The server only listens on 127.0.0.1, refuses requests from other sites, uses the Python standard library, loads no outside
  scripts or fonts, and does not send any data.

`fwb demo --out docs/demo` writes a read-only copy of the page as static files, with the sample portfolio and each example strategy
precomputed on synthetic data. The current copy is in [`docs/demo`](docs/demo) and can be opened from `docs/demo/index.html`.

## Roadmap

| Phase | Part | State |
|---|---|---|
| 1 | Repository, private-material scan in CI, synthetic data generator | done |
| 2 | Data layer: importers for your own CSV, NinjaTrader and Databento files, roll adjustment, data checks | done (vendor download command still to come) |
| 3 | Strategy interface, fill simulator and cost model, three textbook example strategies | done |
| 4 | Trial ledger, pre-registration, sealed holdout, overfitting checks (deflated Sharpe, PBO, Newey-West, sign-flip) | done (SPA and random-entry nulls still to come) |
| 5 | Portfolio builder and tear sheets | done |
| 6 | Prop account simulator: rule sets as data, evaluation and funded stages, size sweep | done (ships published rules of 29 accounts, and your own) |
| 7 | Browser UI on the engine, and a read-only demo on sample data | done |
| 8 | Docs, install guide, worked example, version 0.1.0 | done |

Planned additions include a download command for vendors that allow it (using your own key), the SPA test and random-entry nulls, and exchange
holiday calendars.

## Data policy

This repository contains no market data, since most data licenses do not allow redistribution. A synthetic data generator and importers for
your own data are included instead.

## Development

```bash
pip install -e ".[dev]"
pytest
python scripts/scan_private.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Disclaimer

This is research software and not trading or investment advice. No strategy with an edge is included. Futures trading carries
substantial risk of loss.
Released under the MIT License with no warranty. The pages and the tear sheets use the Archivo font, which has its own
[license](src/futures_workbench/ui/static/ARCHIVO-LICENSE.txt).
