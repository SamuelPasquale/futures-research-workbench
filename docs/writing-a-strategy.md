# Writing a strategy

A strategy is any Python object with the following members:

| Member | What it is |
|---|---|
| `name` | A short name. By default, the trial ledger uses it to group the trials it counts (the "family") |
| `params` | A dict of the parameters, recorded with every trial |
| `orders(bars)` | A method that takes the bar table and returns an order table |

No base class or event loop is required. `orders` receives the whole bar table and returns the orders to send, along with the signal bar for
each one. The engine converts them to trades under one set of fill assumptions, which are described in the README and in the docstring of
`engine.simulate`.

A complete example is in [`examples/custom_strategy.py`](../examples/custom_strategy.py) and is run by the test suite.

## Loading it in the browser

On the Strategies page of `fwb ui`, select **Upload a file**, or **Write code** to start from a template. **Build from menus** creates a strategy
without code and saves it in the same format. The constructor parameters become fields in the form, so each
one needs a default value, and the type of the default (whole number, decimal, text, or true and false) sets the type of the field. The
file is copied to `strategies/` in the workspace, and changes to that copy are used on the next run.

## Avoiding lookahead bias

An order on bar `b` can only use bars `0..b`. It can fill from bar `b + 1` onward, at the next bar's open for a market order, or when a later
bar trades through the price for a stop or limit order.

Vectorized code can easily violate this constraint. Common causes include a `groupby(...).transform("max")` over the whole session, a centered
rolling window, and a `shift(-1)`. To test for it:

```python
from futures_workbench import strategies
problems = strategies.check_causal(MyStrategy(), bars)    # [] when clean
```

`check_causal` hides every bar after the signal bar, runs the strategy again, and confirms that the order is unchanged. The example file
includes a strategy with a deliberate lookahead error, which the test detects. The test only evaluates whether orders depend on later
bars, and not the quality of the strategy.

## The order table

Created with `engine.make_orders`, from either a list of dicts or a dict of arrays.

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
| `exit_bar` | Position of the bar whose close signals the exit, filled at the next bar's open. It must come after `bar`, and it stays at -1 while the signal has not happened | -1 |
| `oco` | Orders sharing an id of 0 or more are alternatives: when one fills, the others are cancelled | none |
| `tag` | Free text carried through to the trade list | empty |

Positions are closed at the flat time (16:55 US Eastern by default), and are never held through a contract roll.

## Helpers

- `strategies.et_minute(bars)`: minute of the day in US Eastern time for each bar (09:30 is 570).
- `strategies.signal_prices(bars)`: a back-adjusted copy of the bars, for indicators that look back across a roll. Orders must still
  use the prices actually traded.
- `engine.INSTRUMENTS[symbol]`: tick size and point value for the built-in symbols. For your own symbol, pass
  `instrument=engine.Instrument("XYZ", tick, point_value)` to `strategies.run`.

## The workflow

```python
from futures_workbench import data, research, strategies, account

bars = data.load("data/my_bars.parquet")
study = research.Study("trials.jsonl", holdout_start="2024-01-01")     # the final period is reserved

study.preregister("my_idea", hypothesis="...", criteria="deflated Sharpe above 0.95 on the research window")
sweep = study.sweep(MyStrategy, {"lookback": [20, 40, 80], "stop_ticks": [20, 40]}, bars)   # every variation is a trial
result = study.run(MyStrategy(**sweep.best_params()), bars)
print(research.card_text(study.report(result)))                        # judged against all trials of the family

# Only once, when the research is finished:
final = study.open_holdout(MyStrategy(**sweep.best_params()), bars, note="one look")
```

The ledger records each time the holdout is opened. It should only be opened once, after the strategy is finalized.

The result can then be run through a prop account simulation using the rules of a firm (see [rule sets](rule-sets.md)):

```python
rules = account.RuleSet.load("my_firm.json")
print(account.size_sweep(account.daily_extremes(result), rules, sizes=(1, 2, 3, 5)))
```
