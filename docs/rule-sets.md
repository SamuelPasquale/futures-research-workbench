# Rule sets

The prop account simulator reads a programme's rules from data, so the code never needs to know a firm's name. The
rule sets shipped with the package are **illustrative examples and are not the rules of any firm**.

Firms change their rules often, and small print matters (when the trailing limit stops, whether the daily limit ends
the account or the day, what counts as a winning day). Enter your firm's current rules yourself:

```bash
fwb account --rules example_50k_eod --show-rules > my_firm.json
```

Edit every field. Set `as_of` to the date you read the rules and `source` to the page you read them on, so that a result
can be traced to the rules it assumed. Then:

```bash
fwb account --trades my_trades.csv --rules my_firm.json --sizes 1,2,3,5
```

A field the file does not name takes its default. A field the simulator does not know is an error, so a typing mistake
cannot silently switch a rule off.

## Fields

| Field | Meaning | Default |
|---|---|---|
| `name` | Your name for the rule set | required |
| `as_of` | The date the rules were read, YYYY-MM-DD | required |
| `source` | Where they were read (a URL), or "illustrative example" | required |
| `account_size` | Starting balance | required |
| `profit_target` | Evaluation: profit needed to pass | required |
| `max_drawdown` | Maximum loss | required |
| `drawdown_type` | `static`, `trailing_eod` or `trailing_intraday` (see below) | `"trailing_eod"` |
| `drawdown_lock` | The loss limit stops rising once it reaches account_size + this; null = it never stops | `0.0` |
| `daily_loss_limit` | Most that may be lost in one day; null = no daily limit | `null` |
| `daily_loss_fails` | `true`: reaching the daily limit loses the account; `false`: trading stops for the day | `false` |
| `min_trading_days` | Evaluation: days with a trade needed before passing | `0` |
| `consistency` | Evaluation: the largest day may be at most this share of total profit (0.5 = 50%) | `null` |
| `eval_fee` | Paid for each evaluation attempt | `0.0` |
| `eval_fee_monthly` | `true`: eval_fee is charged again every 21 trading days of an attempt | `false` |
| `eval_max_days` | Trading days allowed for one attempt; null = no limit | `null` |
| `activation_fee` | Paid once when an evaluation is passed | `0.0` |
| `funded_max_drawdown` | Funded account: null = same as max_drawdown | `null` |
| `funded_drawdown_type` | Funded account: null = same as drawdown_type | `null` |
| `funded_daily_loss_limit` | Funded account: null = same as daily_loss_limit | `null` |
| `payout_min_profit` | Profit above the starting balance needed before a payout can be asked for | `0.0` |
| `payout_buffer` | Profit that must stay in the account after a payout | `0.0` |
| `payout_min_winning_days` | Winning days needed since the last payout | `0` |
| `winning_day_amount` | A day counts as winning at or above this profit | `0.0` |
| `payout_interval_days` | Trading days between payouts | `0` |
| `payout_cap` | Most that can be withdrawn at once; null = no cap | `null` |
| `profit_split` | The trader's share of a withdrawal | `1.0` |

## How the loss limit is applied

- `static`: the limit stays at `account_size - max_drawdown`.
- `trailing_eod`: after each day, the limit rises to the highest closing balance minus `max_drawdown`.
- `trailing_intraday`: the limit follows the highest open equity reached during the day. A backtest knows each day's
  high and low but not always their order, so the cautious order is assumed: the high came first.
- `drawdown_lock`: a trailing limit stops rising at `account_size + drawdown_lock`. `null` means it never stops.

An account is lost when the day's lowest point reaches the limit as it stood. Intraday lows come from each trade's
worst open loss when the trade list has it (`fwb backtest --trades`, or `account.daily_extremes(result)`); a trade
list with closed profit only cannot show them, which flatters intraday rules.

## What the simulation assumes

- Futures are resampled from the strategy's own daily history in blocks of consecutive days. This keeps short runs of
  good and bad days together, and assumes the future looks like the backtest. That is the generous assumption.
- A failed evaluation is bought again the next day. A lost funded account starts over with a new evaluation.
- Payouts are taken as soon as the rules allow, and never so large that the balance would sit on the loss limit.
- Not modelled: rules about news, position size, holding times, scaling plans, taxes, and anything decided case by case.
