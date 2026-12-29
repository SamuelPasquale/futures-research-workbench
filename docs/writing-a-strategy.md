# Writing a strategy

A strategy can be any Python object, as long as it has these three things:

| Member | What it is |
|---|---|
| `name` | A short name. By default, the trial ledger uses it to group the trials it counts (the "family") |
| `params` | A dict of the parameters, recorded with every trial |
| `orders(bars)` | A method that takes the bar table and returns an order table |

There is no base class to inherit from and no event loop. `orders` gets the whole bar table at once and returns the orders it wants to
send, along with the bar that triggered each one. The engine then turns those orders into trades using one set of fill rules,
which are described in the README and in the docstring of `engine.simulate`.

There is a complete example in [`examples/custom_strategy.py`](../examples/custom_strategy.py). The test suite runs it, so it
should always work with the current version.

## Avoiding lookahead

An order on bar `b` can only use bars `0..b`. It can be filled from bar `b + 1` onward, which means the next bar's open for a market
order, or a later bar that trades through the price for a stop or limit order.

It is easy to break this by accident in vectorized code. A `groupby(...).transform("max")` over the whole session will do it, and so
will a centered rolling window or a `shift(-1)`. You should test for it like this:

```python
from futures_workbench import strategies
problems = strategies.check_causal(MyStrategy(), bars)    # [] when clean
```

`check_causal` hides every bar after an order's signal bar, runs the strategy again, and checks that the order is still there and has
not changed. The example file includes a strategy that has this kind of bug on purpose, and the test catches it. Keep in mind that
this only checks whether your orders depend on later bars. It can't tell you whether the strategy itself is any good.

## The order table

You can build it with `engine.make_orders`, from either a list of dicts or a dict of arrays.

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

Positions are closed at the flat time (16:55 US Eastern by default), and they are never held through a contract roll.

## Helpers

- `strategies.et_minute(bars)`: minute of the day in US Eastern time for each bar (09:30 is 570).
- `strategies.signal_prices(bars)`: a back-adjusted copy of the bars, for indicators that look back across a roll. Use it to calculate the
  indicator, but send your orders at the prices that were actually traded.
- `engine.INSTRUMENTS[symbol]`: tick size and point value for the built-in symbols. For your own symbol, pass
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

The ledger records each time you open the holdout. You should only do it once, because after you have looked at that data and gone
back to change something, it isn't really a holdout anymore.

After that, you can see how the result would do in a prop account, using your own firm's rules (see [rule sets](rule-sets.md)):

```python
rules = account.RuleSet.load("my_firm.json")
print(account.size_sweep(account.daily_extremes(result), rules, sizes=(1, 2, 3, 5)))
```
