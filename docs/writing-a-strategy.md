# Writing a strategy

A strategy is any object with three things:

| Member | What it is |
|---|---|
| `name` | A short name. It is the default "family" the trial ledger counts trials under |
| `params` | A dict of the parameters, recorded with every trial |
| `orders(bars)` | A method that takes the bar table and returns an order table |

There is no base class and no event loop. `orders` sees the whole bar table at once and says, for each signal bar, what
order to send. The engine turns orders into trades under one set of fill rules (see the README and the docstring of
`engine.simulate`).

A complete worked example is in [`examples/custom_strategy.py`](../examples/custom_strategy.py). It is run by the test
suite, so it stays correct.

## The one rule: causal

An order on bar `b` may use bars `0..b` only. It is filled from bar `b + 1` on: a market order at the next bar's open, a
stop or limit order when a later bar trades through its price.

Vectorised code makes it easy to break this by accident: a `groupby(...).transform("max")` over the whole session, a
centred rolling window, a `shift(-1)`. So test it:

```python
from futures_workbench import strategies
problems = strategies.check_causal(MyStrategy(), bars)    # [] when clean
```

`check_causal` hides every bar after an order's signal bar, runs the strategy again and checks that the order is still
there and unchanged. The example file includes a strategy with a deliberate bug of this kind, and the test catches it.
The test proves the orders do not depend on later bars. It does not prove the idea is any good.

## The order table

Build it with `engine.make_orders`, from a list of dicts or a dict of arrays.

| Column | Meaning | Default |
|---|---|---|
| `bar` | Position (row number) of the signal bar | required |
| `side` | `+1` long, `-1` short | required |
| `type` | `"market"`, `"stop"` or `"limit"` | `"market"` |
| `price` | Entry price for a stop or limit order | required for those |
| `valid_bars` | How many bars a stop or limit entry stays working | 1 |
| `qty` | Contracts | 1 |
| `stop`, `target` | Absolute exit prices | none |
| `stop_ticks`, `target_ticks` | Exit distances from the entry price, in ticks | none |
| `max_bars` | Forced exit this many bars after entry (0 = none) | 0 |
| `oco` | Orders sharing an id of 0 or more are alternatives: when one fills, the others are cancelled | none |
| `tag` | Free text carried through to the trade list | empty |

Positions are closed at the flat time (16:55 US Eastern by default) and never carried through a contract roll.

## Helpers

- `strategies.et_minute(bars)`: minute of the day in US Eastern time for each bar (09:30 is 570).
- `strategies.signal_prices(bars)`: a back-adjusted copy for indicators that look across a roll. Compute the indicator
  on it; send orders at traded prices.
- `engine.INSTRUMENTS[symbol]`: tick size and point value for the built-in symbols. For your own symbol pass
  `instrument=engine.Instrument("XYZ", tick, point_value)` to `strategies.run`.

## The workflow

```python
from futures_workbench import data, research, strategies, account

bars = data.load("data/my_bars.parquet")
study = research.Study("trials.jsonl", holdout_start="2024-01-01")     # the last stretch is sealed

study.preregister("my_idea", hypothesis="...", criteria="deflated Sharpe above 0.95 on the research window")
sweep = study.sweep(MyStrategy, {"lookback": [20, 40, 80], "stop_ticks": [20, 40]}, bars)   # every variant is a trial
result = study.run(MyStrategy(**sweep.best_params()), bars)
print(research.card_text(study.report(result)))                        # judged against all trials of the family

# Only once, when the research is finished:
final = study.open_holdout(MyStrategy(**sweep.best_params()), bars, note="one look")
```

Opening the holdout is recorded in the ledger, with a count. A holdout that has been looked at twice is not a holdout.

Then ask what the result does to an account, with your firm's rules entered as data (see [rule sets](rule-sets.md)):

```python
rules = account.RuleSet.load("my_firm.json")
print(account.size_sweep(account.daily_extremes(result), rules, sizes=(1, 2, 3, 5)))
```
