# futures-research-workbench

This is a Python tool for researching systematic futures strategies on your own computer. I built it because it is very easy to
end up with a backtest that looks great and means nothing, usually because the costs were left out or because it was the
best of a hundred versions. The workbench runs backtests with clear rules for fills and costs, keeps a log of every version
you try, and uses that count when it calculates the overfitting statistics. It also has a simulator that shows how a strategy
would do in a prop firm account, based on rules that you enter.

Everything runs locally, and none of your data is sent anywhere.

> **Status: 0.1, early.** Everything described below works and is tested, but this is still new software. Please read the fill
> rules before you rely on a number, and compare the results to another tool that you already trust.

**[Demo on synthetic data](https://samuelpasquale.github.io/demo/)** · [Writing a strategy](docs/writing-a-strategy.md) · [Rule sets](docs/rule-sets.md) · [Changelog](CHANGELOG.md)

I also wrote two short notes about the ideas behind it, and each one comes with a script that reproduces its numbers:

- [The best of 32 backtests on noise](https://samuelpasquale.github.io/notes/best-of-n/) uses this package to show why you
  need to count how many versions you tried.
- [Where was the high?](https://samuelpasquale.github.io/notes/bar-extremes/) explains how the synthetic data generator
  draws the high and low of a bar, and what went wrong with my first version.

## Install

You need Python 3.10 or newer. The only dependencies are numpy and pandas.

```bash
pip install git+https://github.com/SamuelPasquale/futures-research-workbench
```

If you want to work on the code itself:

```bash
git clone https://github.com/SamuelPasquale/futures-research-workbench
cd futures-research-workbench
pip install -e ".[dev]"
```

There are two optional extras: `[parquet]` for Parquet bar tables, and `[databento]` for reading DBN files from your own Databento account.

## Five-minute tour

```bash
fwb synth                                                     # synthetic 1-minute bars: no market data needed
fwb backtest --data data/synthetic/SYNES_1m.csv.gz --strategy orb --check-causal --trades orb.csv --tearsheet orb.html
fwb sweep --data data/synthetic/SYNES_1m.csv.gz --strategy sma_cross --grid fast=10,20,30 --grid slow=90,180 --ledger trials.jsonl
fwb account --trades orb.csv --rules example_50k_eod          # an illustrative rule set, not any firm's
fwb ui                                                        # the same in a browser, on this machine only
python examples/custom_strategy.py                            # a strategy of your own, start to finish
```

You will notice that nothing in this tour makes money. The synthetic data has no edge in it, so the tools should not find one,
and if they ever do then there is a bug.

| Part | What it does | Command |
|---|---|---|
| Data | Generates synthetic bars, imports bars you already have, handles rolls and checks the data for problems | `fwb synth`, `fwb import`, `fwb check` |
| Engine | Turns orders into trades using one set of fill rules and costs, and tests a strategy for lookahead | `fwb backtest` |
| Overfitting checks | Logs every trial, keeps a holdout period separate, and calculates the deflated Sharpe, PBO and other statistics | `fwb sweep`, `fwb ledger` |
| Portfolio | Combines trade lists, calculates correlations and writes HTML tear sheets | `fwb portfolio` |
| Prop account | Simulates the evaluation and funded stages at different position sizes, using rules you enter | `fwb account` |
| Browser UI | Runs backtests from a local web page, and can write a static demo | `fwb ui`, `fwb demo` |

## Guide

### Synthetic 1-minute futures data

```bash
fwb synth --start 2021-01-04 --end 2024-12-31
```

```
SYNES: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 16.6% -> data/synthetic/SYNES_1m.csv.gz
SYNNQ: 1,437,960 bars, 1042 sessions, 17 contracts, annual vol 22.2% -> data/synthetic/SYNNQ_1m.csv.gz
```

This gives you two instruments. `SYNES` is shaped like an equity index future, and `SYNNQ` is a more volatile version of the
same thing. The data is **synthetic**, which means it is not market data and it was not derived from market data either. I
tried to include the features that make intraday futures research easy to get wrong:

- a 23-hour session (18:00 to 17:00 US Eastern), a daily break, weekends and daylight saving changes;
- an intraday volatility pattern with a quiet overnight, bursts at 03:00, 08:30 and 10:00, and a U shape over the cash session;
- volatility that clusters and rises after down days, and fat-tailed minute returns;
- session-open gaps, larger after a weekend;
- quarterly contracts with a carry basis, so the front-contract series jumps at each roll and has to be adjusted;
- two instruments that share a market factor;
- prices on a tick grid, and volume that follows the volatility pattern;
- highs and lows drawn as the extremes of a continuous path between the open and the close, so that a resting order that gets
  touched inside of a bar is filled at a fair price. The tests confirm that market, stop and limit entries all make nothing
  before costs.

The returns do not depend on anything a strategy could know in advance, so there is no edge to find. If a strategy "works"
on this data, it is overfitted, which makes it a good test for all of the other checks in the workbench.

The generator is also deterministic. The same seed and symbol will always give you the same bar for the same minute, no
matter what date range you ask for.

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

It does not model exchange holidays, early closes, the bid and ask, the order book, or the price level and history of any
real market.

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

Whatever the source is, the result is one bar table with UTC bar-start times, a `session` trade date (18:00 ET starts the next
day's session), the contract, OHLC and volume. The rest of the workbench only reads that table.

After the import, the tool runs a set of data checks. They look for the most common problems with bar files, so that you can
fix them before they end up in a backtest:

```
WARNING closed_hours: 151 bars in the 17:00 to 18:00 ET break and 30 on the weekend: the time zone or the bar stamp (start or end) is probably wrong
WARNING time_zone: the busiest 8 hours start at 14:00 ET; for CME futures they normally start between 07:00 and 09:00 ET (the US day session), so the times may be in another zone
ERROR   duplicates: 50 bars repeat a time within one contract
INFO    rolls: 4 contract changes, mean absolute gap 26.31; prices are unadjusted, so use back_adjust() before computing indicators across a roll
```

It also checks for broken bars (a high below the close, for example), prices that are off the tick grid, missing weekdays, short
sessions, sessions that contain several contracts, and "continuous" files that have roll jumps in them without marking where
the rolls are.

### Rolls without lookahead

```python
from futures_workbench import data, synth
chain = synth.generate("SYNES", "2023-01-02", "2023-12-29", contracts="all")   # every listed contract, as vendors deliver it
front = data.front_by_volume(chain)             # per session: the contract with the most volume in the PREVIOUS session
adjusted = data.back_adjust(front, chain)       # roll gaps removed; the newest contract keeps its traded prices
```

`front_by_volume` picks the contract for each session based on the volume from the day before, so the backtest never knows a roll
date in advance. `back_adjust` measures the gap between the two contracts using their closes in the last session before the
roll, and then shifts the earlier bars by either the difference or the ratio. It keeps an `adjustment` column so that fills
can still use the prices that were actually traded.

I have not added a command for downloading data with your own vendor key yet, and the session checks don't know about
holidays.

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

This is an opening range breakout on two years of the synthetic data. Since the data has no edge, the gross profit is just
noise, and the costs are enough to turn it into a loss, which is about what you should expect to see on random data.

A strategy in this tool only decides on **orders**, and one simulator turns all of those orders into trades. I set it up that
way so that every strategy is measured with the same assumptions, and so that there is only one place to look if you want to
know what those assumptions are. These are the main rules, and the full version is in
[`engine.py`](src/futures_workbench/engine.py):

- An order placed on a bar becomes active on the next bar, so nothing can fill on the bar that produced the signal.
- Market and stop entries pay slippage. A stop fills at its price, or at the open if the bar opens past it.
- Limit orders and profit targets only fill when the price trades **through** them by a tick, because in real trading a touch
  often does not get you filled.
- If one bar reaches both the stop and the target, it assumes that the stop was hit first.
- On the bar where a stop or limit entry fills, the trade can be stopped out, but it can never be credited with the target.
- Positions are closed at a set flat time (16:55 ET by default) and before a contract change.
- If a trade is still open when the data ends, it is left out of the results and reported separately.

You set the costs yourself, as a commission per side and slippage in ticks for each type of fill. `CostModel().stressed(1)`
adds one tick to every market and stop fill, and I would recommend running any good result again with it to see whether it
holds up.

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

Each order is one row. It needs a `bar` (the signal bar) and a `side`, and it can also have a `type` (market, stop, limit), `price`, `valid_bars`,
`stop` / `target` (prices) or `stop_ticks` / `target_ticks`, `max_bars`, and `oco` for alternatives.

#### The lookahead test

`check_causal` takes orders that the strategy placed, hides every bar that comes after the signal bar, and runs the strategy
again. If an order changes or disappears, it was using data that would not have been available yet. The test suite has two
strategies that cheat on purpose. One of them reads the day's close, which is easy to spot, and the other uses a centered
moving average, which is not. The test catches both of them. If a strategy fails this test, it definitely has a problem, but
passing it does not guarantee that there isn't one.

#### Example strategies

| Name | What it shows |
|---|---|
| `orb` | Opening range breakout: stop entries, an OCO pair, order expiry |
| `sma_cross` | Moving-average crossover: market entries, tick stops and targets, indicators across rolls |
| `donchian` | Daily channel breakout: levels carried across sessions and rolls, volatility-sized stops |

These are textbook strategies that I included to show how the interface works. I am not claiming that any of them are profitable.

### Sweeps and the trial ledger

This is the main reason to use the workbench. The example below takes data with no edge in it, tries
32 versions of a moving-average crossover with the costs turned off, and keeps the best one:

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

On its own, the best version looks pretty good. It has a Sharpe of 1.06 over three years, 1,641 trades, a probabilistic Sharpe
of 0.97 and a p-value of 0.04. However, it is also the best of 33 tries on random data, and the report takes that into
account. You would expect a Sharpe of 1.02 from luck alone, the deflated Sharpe is 0.53, and the probability of backtest
overfitting is about the same as a coin flip.

How it works:

- **Every run is counted:** `Study.run` and `Study.sweep` add each backtest to a ledger file, along with the strategy, the
  parameters, a fingerprint of the data, the costs and the result. If you run the same sweep twice, the count doubles,
  because you looked at the data twice.
- **The ledger is hash-chained:** Each entry includes the hash of the one before it, so if a result gets edited or a bad trial
  gets deleted, `fwb ledger study.jsonl` will show you where the chain breaks. This protects you from accidents and from
  the temptation to clean up your own results, but it won't stop someone who rewrites the whole file.
- **The report uses the count:** The deflated Sharpe (Bailey and Lopez de Prado 2014) asks whether the result is better than
  the best one you would expect from that many tries with no skill. The report also includes the probabilistic Sharpe, a
  Newey-West t-statistic, a sign-flip p-value, the length of track record you would need, and the minimum backtest length
  for that many trials.
- **PBO:** The probability of backtest overfitting (Bailey, Borwein, Lopez de Prado and Zhu 2017) splits the data in half in
  many different ways, and checks how often the best version from one half is still above the median in the other half.
- **The holdout is kept separate:** If you set `holdout_start`, your research runs never see anything from that date on.
  `open_holdout` runs a finished strategy on that data and records that you looked. If you look a second time, that is
  counted as well and shown on every report after that. You can also use `preregister` to write down your hypothesis and
  your pass criteria first, and the ledger will show whether you did that before or after opening the holdout.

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

None of this replaces your own judgement. The deflated Sharpe is only as good as the trial count, and the ledger can't know about
anything you tested in another tool or ruled out in your head.

### Portfolios and tear sheets

If you trade several strategies in one account, what matters is how they do together, so this part works with the combined daily P&L
of the whole book.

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

(These are the three example strategies on data with no edge, after costs, so it makes sense that all of them lose money. The
columns on the right are the ones to look at here.)

For each strategy, the report shows a few things that you can't get from a backtest of that strategy alone: its correlation to the
rest of the book, how much it made on the book's worst 5% of days, and what the book's Sharpe would be without it. A strategy
with an average Sharpe can still be very useful if it makes money on the days when everything else is losing. The opposite
is also true, and a strategy that looks great by itself may not help much if it loses on those same days.

You can also bring in trade lists from other tools. `load_trades` reads a NinjaTrader Strategy Analyzer export (Trades tab, right
click, Export) or any CSV that has an exit time and a profit column. Keep in mind that those trades will still have the fills
from the original tool, and not the ones this engine would have given them.

Each tear sheet is a single HTML file with no outside scripts, fonts or data. They open offline, they work in light and dark mode,
and you can attach them to an email.

![Tear sheet of one strategy](docs/tearsheet_orb.png)

![Tear sheet of a portfolio](docs/tearsheet_book.png)

### Prop account simulator

Whether you make money with a prop firm depends on their rules just as much as it depends on your strategy. There is a profit
target, a loss limit that may trail your balance, a daily limit, conditions for payouts, and fees. This simulator resamples
the strategy's own daily history into many possible years, and then runs each one through the whole process. It buys an
evaluation, buys another one if it fails, trades the funded account after it passes, takes payouts when the rules allow it,
and starts over if it loses the account.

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

(The strategy here is the best version from the sweep above, run without costs on data that has no edge. It is only meant to
show how the simulator works, so please don't read the cash columns as a forecast.)

How to read it:

- **Position size:** This ends up making a very big difference. In this example, mean cash is highest at 2 to 3 contracts and
  falls after that, while the chance of ending the year with a net loss goes from 29% to 72%. I would look for a range of
  sizes where the cash stays close to its best and the chance of a loss stays low. If only one size looks good and the
  ones next to it look bad, it is probably just luck.
- **Lost accounts:** "Funded lost" is the share of funded accounts that are lost at some point during the simulation, and it is
  high at every size. What you want to know is whether the payouts usually come first, and how many evaluations you have to
  pay for along the way (mean fees).
- **Cash:** This is after fees and after the profit split. The 10th percentile shows you what a bad year looks like, so plan for
  that one.
- **Mean and median:** The mean can be positive even when the strategy has no edge. A cheap evaluation works a bit like a lottery
  ticket, and a few lucky paths can pull the average up. For that reason I would look at the median and the chance of a net
  loss before looking at the mean.

The rules are stored as data, so you can change them without touching the code. The three built-in rule sets
(`example_50k_eod`, `example_50k_static`, `example_100k_intraday`) are only examples and are **not the rules of any firm**.
Firms change their rules often, so you should enter the current rules for your own firm, along with the date you read them and
the page you found them on:

```bash
fwb account --rules example_50k_eod --show-rules > my_firm.json    # a template: edit every field, set as_of and source
fwb account --trades lucky.csv --rules my_firm.json
```

| Modeled | Options |
|---|---|
| Maximum loss | static, trailing on end-of-day balance, or trailing on the intraday peak; optional lock level |
| Daily loss limit | loses the account, or stops trading for the day |
| Evaluation | profit target, minimum trading days, consistency rule, time limit, one-off or monthly fee, activation fee |
| Payouts | minimum profit, buffer left in the account, winning days, waiting period, cap, profit split |

Trade lists written by `fwb backtest --trades` include the best and worst open profit of each trade, so intraday limits can be
tested against intraday swings. Lists from other tools usually only have the closed P&L, which makes intraday rules look
easier than they really are. When the simulator doesn't know whether a day's high or low came first, it assumes the worse
order.

It does not model rules about news, position size or holding time, scaling plans, taxes, or anything that a firm decides case by
case. Resampling also assumes that next year will look like the backtest, which is a generous assumption. If a strategy only
worked in the past, this simulator will not be able to tell you that.

### Browser UI

You can also use the same engine, statistics and account simulator from a web page that runs on your own computer.

```bash
fwb synth                       # or fwb import ... for your own bars
fwb ui --data data/synthetic    # opens http://127.0.0.1:8765/
```

![The browser UI](docs/ui.png)

- **Every run is still counted:** Anything you run from the page is added to the ledger (`trials.jsonl` by default), the same way
  that `fwb sweep` records its versions. Clicking through settings in a browser is still a search, so the report at the
  bottom of each tear sheet includes those runs in its count.
- **Holdout:** If you pass `--holdout-start 2024-01-01`, the page never sees anything from that date on.
- **Prop account tab:** This runs the result through a rule set at several sizes.
- **Privacy:** The server only listens on 127.0.0.1, uses the Python standard library, loads no outside scripts or fonts, and
  doesn't send anything anywhere.

`fwb demo --out docs/demo` writes a read-only copy of the page as static files, with each example strategy already run on
synthetic data. There is a copy in [`docs/demo`](docs/demo), and you can open `docs/demo/index.html` in a browser to see it.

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

I still want to add a download command for vendors that allow it (with your own key), the SPA test and random-entry nulls, exchange
holiday calendars, and support for sweeps and portfolios in the browser UI.

## Data policy

There is no market data in this repository, and there won't be, because market data is licensed and most licenses don't allow you to
pass it on. Instead, the workbench comes with a synthetic data generator and importers for data that you already have.

## Development

```bash
pip install -e ".[dev]"
pytest
python scripts/scan_private.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Disclaimer

This is research software, and nothing here is trading or investment advice. It does not include any strategy with an edge.
Futures trading carries substantial risk of loss.
The code is released under the MIT License with no warranty.
