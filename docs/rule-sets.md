# Rule sets

The prop account simulator reads all account rules from a file. The rule sets included with the package are **illustrative examples and are
not the rules of any firm**.

Firms change their rules often, and the details have a large effect on the result, including when the trailing limit stops, whether the
daily limit ends the account or only the day, and what counts as a winning day. Enter your firm's current rules, starting from a template:

```bash
fwb account --rules example_50k_eod --show-rules > my_firm.json
```

Edit every field. Set `as_of` to the date the rules were read and `source` to the page they came from, so that each result can be traced to
the rules it used. Then run:

```bash
fwb account --trades my_trades.csv --rules my_firm.json --sizes 1,2,3,5
```

Missing fields use their default. Unknown fields cause an error, so that a typo cannot disable a rule.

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
- `trailing_eod`: at the end of each day, the limit moves up to the highest closing balance minus `max_drawdown`.
- `trailing_intraday`: the limit follows the highest open equity reached during the day. If the order of the high and low
  is unknown, the high is assumed to come first, which is the worse case.
- `drawdown_lock`: a trailing limit stops moving up at `account_size + drawdown_lock`. If this is `null`, it never stops.

The account is lost when the lowest point of the day reaches the limit. Intraday lows are calculated from the worst open loss of each trade
when the trade list includes it (`fwb backtest --trades`, or `account.daily_extremes(result)`). Trade lists with closed profit only do not
include these lows, which understates the effect of intraday rules.

## What the simulation assumes

- Future results are resampled in blocks of consecutive days from the strategy's own history. This preserves short runs of good and bad days,
  but assumes that the future will be similar to the backtest.
- After a failed evaluation, a new one is bought the next day. After a funded account is lost, the process starts over with a new evaluation.
- Payouts are taken as soon as the rules allow, but never so large that the balance would be at the loss limit.
- News rules, position size and holding time rules, scaling plans, taxes, and anything a firm decides case by case are not modeled.
