# Rule sets

The published rules of 29 accounts are included and can be used by name. They were read on the firms' own pages on December 30, 2026:

| Firm | Accounts | Pages |
|---|---|---|
| Lucid Trading | `LucidFlex 25K`, `LucidFlex 50K`, `LucidFlex 100K`, `LucidFlex 150K` | [1](https://support.lucidtrading.com/en/articles/12945790), [2](https://support.lucidtrading.com/en/articles/12945815), [3](https://support.lucidtrading.com/en/articles/12945796), [4](https://support.lucidtrading.com/en/articles/12945795) |
| Tradeify | `Tradeify Select Flex 25K`, `Tradeify Select Flex 50K`, `Tradeify Select Flex 100K`, `Tradeify Select Flex 150K` | [1](https://help.tradeify.co/en/articles/12853921), [2](https://help.tradeify.co/en/articles/12853966), [3](https://help.tradeify.co/en/articles/14369021) |
| Tradeify | `Tradeify Select Daily 25K`, `Tradeify Select Daily 50K`, `Tradeify Select Daily 100K`, `Tradeify Select Daily 150K` | [1](https://help.tradeify.co/en/articles/12853921), [2](https://help.tradeify.co/en/articles/12853966), [3](https://help.tradeify.co/en/articles/14369021) |
| Topstep | `Topstep Standard 50K`, `Topstep Standard 100K`, `Topstep Standard 150K` | [1](https://help.topstep.com/en/articles/8284197), [2](https://help.topstep.com/en/articles/8284215), [3](https://help.topstep.com/en/articles/8284233), [4](https://help.topstep.com/en/articles/14289835) |
| Topstep | `Topstep Consistency 50K`, `Topstep Consistency 100K`, `Topstep Consistency 150K` | [1](https://help.topstep.com/en/articles/8284197), [2](https://help.topstep.com/en/articles/8284215), [3](https://help.topstep.com/en/articles/8284233), [4](https://help.topstep.com/en/articles/14289835) |
| Apex Trader Funding | `Apex EOD 25K`, `Apex EOD 50K`, `Apex EOD 100K`, `Apex EOD 150K` | [1](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/), [2](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/), [3](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-payouts/) |
| MyFundedFutures | `MyFundedFutures Rapid 25K`, `MyFundedFutures Rapid 50K`, `MyFundedFutures Rapid 100K`, `MyFundedFutures Rapid 150K` | [1](https://help.myfundedfutures.com/en/articles/13134709), [2](https://help.myfundedfutures.com/en/articles/13286582) |
| FundedNext | `FundedNext Flex 50K`, `FundedNext Flex 100K`, `FundedNext Flex 150K` | [1](https://helpfutures.fundednext.com/en/articles/17229829), [2](https://helpfutures.fundednext.com/en/articles/17229848) |

- **Lucid Trading:** The price, reset price and daily limit come from review sites that checked them in December 2026.
- **MyFundedFutures:** The price comes from a review site that read it on September 5, 2026.
- **Apex Trader Funding:** The evaluation price changes with frequent sales, so it is left empty and must be entered. The 30 calendar days are
  counted as 21 trading days, and the loss limit is assumed to stop $100 above the start.

Firms change their rules often, and the details have a large effect on the result, including when the trailing limit stops, whether the
daily limit ends the account or only the day, and what counts as a winning day. Check the firm's page before relying on a result. In the browser,
**Change these rules** on the Prop accounts page creates a copy that can be edited. On the command line, start from an included account:

```bash
fwb account --rules "LucidFlex 50K" --show-rules > my_firm.json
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
| `source` | Where they were read (a URL), or a note of your own | required |
| `account_size` | Starting balance | required |
| `profit_target` | Evaluation: profit needed to pass | required |
| `max_drawdown` | Maximum loss | required |
| `drawdown_type` | `static`, `trailing_eod` or `trailing_intraday` (see below) | `"trailing_eod"` |
| `drawdown_lock` | The loss limit stops rising once it reaches account_size + this; null = it never stops | `0.0` |
| `daily_loss_limit` | Most that may be lost in one day; null = no daily limit | `null` |
| `daily_loss_fails` | `true`: reaching the daily limit loses the account; `false`: trading stops for the day | `false` |
| `min_trading_days` | Evaluation: days with a trade needed before passing | `0` |
| `consistency` | Evaluation: the largest day may be at most this share of total profit (0.5 = 50%) | `null` |
| `eval_fee` | Paid for each evaluation attempt; null = not known, which must be entered before a simulation | `0.0` |
| `reset_fee` | Paid instead of eval_fee for the attempt after a failed one; null = eval_fee again | `null` |
| `eval_fee_monthly` | `true`: eval_fee is charged again every 21 trading days of an attempt | `false` |
| `eval_max_days` | Trading days allowed for one attempt; null = no limit | `null` |
| `activation_fee` | Paid once when an evaluation is passed | `0.0` |
| `funded_max_drawdown` | Funded account: null = same as max_drawdown | `null` |
| `funded_drawdown_type` | Funded account: null = same as drawdown_type | `null` |
| `funded_drawdown_lock` | Funded account: null = same as drawdown_lock | `null` |
| `funded_daily_loss_limit` | Funded account: null = same as daily_loss_limit | `null` |
| `payout_min_profit` | Profit above the starting balance needed before a payout can be asked for | `0.0` |
| `payout_buffer` | Profit that must stay in the account after a payout | `0.0` |
| `payout_min_winning_days` | Winning days needed since the last payout | `0` |
| `winning_day_amount` | A day counts as winning at or above this profit | `0.0` |
| `payout_interval_days` | Trading days between payouts | `0` |
| `payout_cap` | Most that can be withdrawn at once; null = no cap | `null` |
| `payout_caps` | Caps for the first, second and later payouts, as a list. The last one repeats. Used instead of payout_cap | `[]` |
| `payout_share` | Most that can be withdrawn at once, as a share of the profit in the account | `1.0` |
| `payout_cycle_multiple` | Most that can be withdrawn at once, as a multiple of the profit since the last payout | `null` |
| `payout_min_amount` | Smallest payout the firm accepts | `0.0` |
| `payout_min_cycle_profit` | Profit needed since the last payout | `0.0` |
| `payout_consistency` | The largest day since the last payout may be at most this share of the profit since then | `null` |
| `max_payouts` | The account is finished after this many payouts; null = no limit | `null` |
| `payout_moves_limit` | A payout moves the loss limit up to account_size + this, where it stays; null = it does not move | `null` |
| `profit_split` | The trader's share of a withdrawal | `1.0` |
| `firm`, `plan`, `max_contracts`, `fee_note`, `notes`, `links` | Shown with the account and not used in the simulation | empty |

## How the loss limit is applied

- `static`: the limit stays at `account_size - max_drawdown`.
- `trailing_eod`: at the end of each day, the limit moves up to the highest closing balance minus `max_drawdown`.
- `trailing_intraday`: the limit follows the highest open equity reached during the day. If the order of the high and low
  is unknown, the high is assumed to come first, which is the conservative assumption.
- `drawdown_lock`: a trailing limit stops moving up at `account_size + drawdown_lock`. If this is `null`, it never stops.

The account is lost when the lowest point of the day reaches the limit. Intraday lows are calculated from the worst open loss of each trade
when the trade list includes it (`fwb backtest --trades`, or `account.daily_extremes(result)`). Trade lists with closed profit only do not
include these lows, which understates the effect of intraday rules.

## What the simulation assumes

- Future results are resampled in blocks of consecutive days from the strategy's own history. This preserves short-term dependence between days,
  but assumes that future performance will resemble the backtest.
- After a failed evaluation, a new one is bought the next day. After a funded account is lost, the process starts over with a new evaluation.
- Payouts are taken as soon as the rules allow, but never so large that the balance would be at the loss limit.
- News rules, position size and holding time rules, scaling plans, taxes, and anything a firm decides case by case are not modeled.
