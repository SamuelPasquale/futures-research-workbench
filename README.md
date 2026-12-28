# futures-research-workbench

A local research workbench for systematic futures strategies. The goal is one tool that makes it hard to fool yourself:
backtests with explicit fill and cost models, a ledger that counts every variant you try, overfitting statistics that use
that count, and a prop account simulator that judges the result against an account's real rules.

It runs on your own machine. Nothing leaves it.

> **Status: 0.1, early.** Everything described below is tested and usable. It is young software: read the fill rules
> before trusting a number, and check results against a tool you already trust.

**[Demo on synthetic data](https://samuelpasquale.github.io/demo/)** · [Writing a strategy](docs/writing-a-strategy.md) · [Rule sets](docs/rule-sets.md) · [Changelog](CHANGELOG.md)

Two short notes explain the ideas behind it, each with a script that reproduces its numbers:

- [The best of 32 backtests on noise](https://samuelpasquale.github.io/notes/best-of-n/): why the trial count belongs in
  the statistics, run with this package.
- [Where was the high?](https://samuelpasquale.github.io/notes/bar-extremes/): how the synthetic generator draws a bar's
  high and low without inventing an edge.

## Install

Python 3.10 or newer. The only dependencies are numpy and pandas.

```bash
pip install git+https://github.com/SamuelPasquale/futures-research-workbench
```

or, to work on it:

```bash
git clone https://github.com/SamuelPasquale/futures-research-workbench
cd futures-research-workbench
pip install -e ".[dev]"
```

Optional extras: `[parquet]` for Parquet bar tables, `[databento]` to read DBN files from your own Databento account.

## Five-minute tour

```bash
fwb synth                                                     # synthetic 1-minute bars: no market data needed
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy orb --check-causal --trades orb.csv --tearsheet orb.html
fwb sweep --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross --grid fast=10,20,30 --grid slow=90,180 --ledger trials.jsonl
fwb account --trades orb.csv --rules example_50k_eod          # an illustrative rule set, not any firm's
fwb ui                                                        # the same in a browser, on this machine only
python examples/custom_strategy.py                            # a strategy of your own, start to finish
```

Nothing in the tour makes money: the synthetic data has no edge by construction, and the tools say so. That is the
point. A workbench that reports an edge on noise is broken.

| Part | What it does | Command |
|---|---|---|
| Data | Synthetic tape, importers for bars you hold, roll handling, data checks | `fwb synth`, `fwb import`, `fwb check` |
| Engine | Orders to trades under explicit fill rules and costs; a lookahead test | `fwb backtest` |
| Research integrity | Trial ledger, sealed holdout, deflated Sharpe, PBO and friends | `fwb sweep`, `fwb ledger` |
| Portfolio | Combine trade lists, correlations, self-contained tear sheets | `fwb portfolio` |
| Prop account | Rule sets as data, evaluation and funded stages, size sweep | `fwb account` |
| Browser UI | One local page over all of it; static demo | `fwb ui`, `fwb demo` |

## Guide

### Synthetic 1-minute futures data

```bash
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

### Count every trial, then judge the winner

This is the reason the workbench exists. Take data with no edge at all, try 32 variants of a moving-average crossover
with costs switched off, and keep the best:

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

Read alone, the winner looks fine: a Sharpe of 1.06 over three years, 1,641 trades, a probabilistic Sharpe of 0.97, a
p-value of 0.04. But it is the best of 33 tries on random data, and the report card says so. Luck alone was expected to
produce a Sharpe of 1.02, the deflated Sharpe is 0.53, and the probability of backtest overfitting is a coin toss.

How it works:

- **Every run is a trial.** `Study.run` and `Study.sweep` append each backtest to a ledger file: strategy, parameters,
  a fingerprint of the data, costs and result. Rerunning a sweep doubles the count, because you looked twice.
- **The ledger is hash-chained.** Each entry carries the hash of the one before. Edit a result or delete a bad trial and
  `fwb ledger study.jsonl` reports where the chain breaks. It guards against self-deception and accidents, not against
  someone who rewrites the whole file.
- **The report card uses the count.** Deflated Sharpe (Bailey and Lopez de Prado 2014) asks whether the result beats the
  best that many unskilled tries would show. Also reported: probabilistic Sharpe, a Newey-West t-statistic, a sign-flip
  p-value, the track record needed, and the minimum backtest length for that many trials.
- **PBO** (Bailey, Borwein, Lopez de Prado and Zhu 2017) checks whether the in-sample winner of a sweep stays above the
  median out of sample across every half-and-half split of the data.
- **The holdout is sealed.** With `holdout_start` set, research runs never see later sessions. `open_holdout` runs a
  frozen strategy on them and records the look. A second look is counted and shown on every later report card.
  `preregister` writes down the hypothesis and the pass criteria first, and the ledger shows whether that happened
  before or after the holdout was opened.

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

Statistics do not replace judgement. A deflated Sharpe depends on an honest trial count, and trials you ran elsewhere
or in your head are not in the ledger.

### Portfolios and tear sheets

A strategy is judged by what it does to the account, so the unit is the book's daily P&L.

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

(Three example strategies on data with no edge, after costs: a book of losers is a bigger loser. The numbers that
matter here are the ones in the right-hand columns.)

For each component the book reports what a standalone backtest cannot: its correlation to the rest of the book, what it
earned on the book's worst 5% of days, and the book's Sharpe without it. A component with a mediocre Sharpe that makes
money on the book's worst days is worth more than its own curve suggests, and a good-looking one that loses on those
days is worth less.

Trade lists from elsewhere join the same book. `load_trades` reads a NinjaTrader Strategy Analyzer export (Trades tab,
right click, Export) or any CSV with an exit time and a profit column, so strategies backtested in another tool can be
weighed against ones tested here. Their fills are that tool's fills, not this engine's.

Tear sheets are single HTML files with no external scripts, fonts or data. They open offline, follow light and dark
mode, and can be attached to an email.

![Tear sheet of one strategy](docs/tearsheet_orb.png)

![Tear sheet of a portfolio](docs/tearsheet_book.png)

### Prop account simulator

A funded-account programme pays on its own rules, not on your Sharpe ratio: a profit target, a loss limit that may
trail your balance, a daily limit, payout conditions and fees. The simulator resamples the strategy's own daily history
into many possible years and runs each one through the whole business: buy an evaluation, buy another after a failure,
trade the funded account after a pass, take payouts when allowed, start over when the account is lost.

```bash
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross \
  --param fast=10 --param slow=180 --param target_ticks=40 --commission 0 --slip 0 --trades lucky.csv
fwb account --trades lucky.csv --rules example_50k_eod --sizes 1,2,3,5,8
```

```
rules: example_50k_eod (as of 2026-01-01; illustrative example, not the rules of any firm)
history: 1,042 trading days, 800 with trades; 1,000 resampled paths of 12 months, blocks of 5 days
size pass rate days to pass funded lost P(payout) days to 1st payout mean cash median cash 10th pct cash P(net loss) mean fees
   1       31%           10         94%       90%                 73     3,582       2,412        -1,900         29%     1,860
   2       24%            4         96%       95%                 63     6,415       4,300        -3,900         30%     4,256
   3       21%            3         96%       92%                 67     6,372       3,500        -6,310         38%     5,459
   5       15%            3         96%       85%                 81     2,901      -1,656       -10,900         54%     7,941
   8       11%            3         97%       64%                 97    -3,442      -9,200       -14,200         72%    10,783
```

(The input is the luckiest variant of the sweep above, run without costs on data that has no edge. It is here to show
the mechanics. Do not read the cash column as a forecast of anything.)

How to read it:

- **Size is the decision.** Mean cash peaks at 2 to 3 contracts and then falls, while the chance of ending the year
  out of pocket climbs from 29% to 72%. Look for a range of sizes where cash stays near its best and the loss
  probability stays low. A single peak next to a cliff is a sizing accident.
- **Most funded accounts are lost eventually.** "Funded lost" is the share of funded accounts lost inside the horizon.
  What matters is whether payouts arrive first, and how many evaluations it costs to get there (mean fees).
- **Cash is after fees and after the profit split.** The 10th percentile is the bad year you should plan for.
- **Mean cash can be positive with no edge.** A cheap evaluation is a lottery ticket, and a few lucky paths can pay
  for the average. Read the median and the chance of a net loss before the mean.

Rule sets are data. The three built in (`example_50k_eod`, `example_50k_static`, `example_100k_intraday`) are
illustrative and are **not the rules of any firm**. Firms change their rules often, so enter your own firm's current
rules, with the date you read them and the page you read them on:

```bash
fwb account --rules example_50k_eod --show-rules > my_firm.json    # a template: edit every field, set as_of and source
fwb account --trades lucky.csv --rules my_firm.json
```

| Modelled | Options |
|---|---|
| Maximum loss | static, trailing on end-of-day balance, or trailing on the intraday peak; optional lock level |
| Daily loss limit | loses the account, or stops trading for the day |
| Evaluation | profit target, minimum trading days, consistency rule, time limit, one-off or monthly fee, activation fee |
| Payouts | minimum profit, buffer left in the account, winning days, waiting period, cap, profit split |

A trade list written by `fwb backtest --trades` carries each trade's worst and best open profit, so intraday limits are
tested against intraday swings. A list from another tool gives closed P&L only, which flatters intraday rules.
When the order of a day's high and low is unknown, the cautious order is assumed.

Not modelled: news and position-size rules, holding-time rules, scaling plans, taxes, and anything a firm decides case
by case. Resampling assumes next year is drawn from the same distribution as the backtest, which is the generous
assumption: a strategy that only worked in the past will look fine here.

### Browser UI

The same engine, statistics and account simulator behind one local page.

```bash
fwb synth                       # or fwb import ... for your own bars
fwb ui --data data/synthetic    # opens http://127.0.0.1:8765/
```

![The browser UI](docs/ui.png)

- **Every run from the page is a trial in the ledger** (`trials.jsonl` by default), exactly as `fwb sweep` records its
  variants. Clicking through parameters in a browser is still a search, and the report card at the foot of each tear
  sheet counts it.
- Pass `--holdout-start 2024-01-01` and the page never sees the sealed sessions.
- The prop account tab runs the result through a rule set at several sizes.
- The server listens on 127.0.0.1 only, uses the Python standard library, loads no outside scripts or fonts, and sends
  nothing anywhere.

`fwb demo --out docs/demo` writes a read-only copy of the page as static files, with each example strategy precomputed
on synthetic data. The copy in [`docs/demo`](docs/demo) is that output; open `docs/demo/index.html` in a browser.

## Roadmap

| Phase | Part | State |
|---|---|---|
| 1 | Repository, private-material scan in CI, synthetic data generator | done |
| 2 | Data layer: importers for your own CSV, NinjaTrader and Databento files, roll adjustment, data checks | done (vendor download command still to come) |
| 3 | Strategy interface, fill simulator and cost model, three textbook example strategies | done |
| 4 | Trial ledger, pre-registration, sealed holdout, overfitting checks (deflated Sharpe, PBO, Newey-West, sign-flip) | done (SPA and random-entry nulls still to come) |
| 5 | Portfolio builder and tear sheets | done |
| 6 | Prop account simulator: rule sets as data, evaluation and funded stages, size sweep | done (ships illustrative rule sets only; you enter your firm's) |
| 7 | Browser UI on the engine, and a read-only demo on synthetic data | done (the page runs single backtests; sweeps and portfolios are still command line only) |
| 8 | Docs, install guide, worked example, version 0.1.0 | done |

Still to come: a download command for vendors that allow it (with your own key), the SPA test and random-entry nulls,
exchange holiday calendars, sweeps and portfolios in the browser UI.

## Data policy

This repository contains no market data and never will. Market data is licensed, and most licences forbid passing it on.
The workbench ships a synthetic generator and importers for data you already hold.

## Development

```bash
pip install -e ".[dev]"
pytest
python scripts/scan_private.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Disclaimer

Research software. Not trading or investment advice. No strategy with an edge is included. Futures trading carries
substantial risk of loss. MIT License, no warranty.
