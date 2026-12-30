"""Published account rules of several prop firms, ready for the account simulator.

Every set was read on the firm's own pages on the date in `as_of`, and `links` lists those pages. Firms change their rules
and prices often, so open the page before relying on a result. The author has no arrangement with any of these firms.

`fee_note` marks a price that could not be read on the firm's own page. `notes` says where the simulation differs from
the firm's rules. To correct a value or add an account, save a set as a file and edit it (docs/rule-sets.md).
"""
from __future__ import annotations

from .account import RuleSet

CHECKED = "2026-12-30"
_K = {25: 25_000, 50: 50_000, 100: 100_000, 150: 150_000}
_LIVE = "After the last payout the firm moves the account to live trading. The simulation counts it as finished and starts a new evaluation."


def _sets(firm: str, plan: str, links: tuple, sizes: tuple, columns: dict, **same) -> list[RuleSet]:
    """One rule set per account size. columns: field -> one value per size; same: fields with one value for all sizes."""
    out = []
    for i, k in enumerate(sizes):
        row = {f: v[i] for f, v in columns.items()}
        out.append(RuleSet(name=f"{plan} {k}K", firm=firm, plan=plan, as_of=CHECKED, source=links[0], links=links, account_size=_K[k], **{**same, **row}))
    return out


_LUCID = "https://support.lucidtrading.com/en/articles/"
_TRADEIFY = "https://help.tradeify.co/en/articles/"
_TOPSTEP = "https://help.topstep.com/en/articles/"
_APEX = "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/"
_MFFU = "https://help.myfundedfutures.com/en/articles/"
_NEXT = "https://helpfutures.fundednext.com/en/articles/"
_ALL = (25, 50, 100, 150)

_select = dict(firm="Tradeify", sizes=_ALL)
_select_eval = {"profit_target": (1_500, 3_000, 6_000, 9_000), "max_drawdown": (1_000, 2_000, 3_000, 4_500), "eval_fee": (109, 174, 265, 369), "reset_fee": (75, 119, 169, 239)}
_topstep = {"profit_target": (3_000, 6_000, 9_000), "max_drawdown": (2_000, 3_000, 4_500), "eval_fee": (49, 99, 199)}

RULES = {r.name: r for r in [
    *_sets("Lucid Trading", "LucidFlex", (_LUCID + "12945790", _LUCID + "12945815", _LUCID + "12945796", _LUCID + "12945795"), _ALL, {
        "profit_target": (1_250, 3_000, 6_000, 9_000), "max_drawdown": (1_000, 2_000, 3_000, 4_500), "daily_loss_limit": (600, 1_200, 1_800, 2_700),
        "winning_day_amount": (100, 150, 200, 250), "payout_cap": (1_000, 2_000, 2_500, 3_000), "eval_fee": (89, 146, 293, 407), "reset_fee": (50, 90, 170, 250), "max_contracts": (2, 4, 6, 10)},
        drawdown_lock=100, consistency=0.4, payout_min_winning_days=5, payout_share=0.5, payout_min_amount=500, max_payouts=5, payout_moves_limit=100, profit_split=0.9,
        fee_note="The price and the daily limit come from a review site that read them on November 5, 2026. Lucid Trading often discounts its prices.",
        notes="The version with a daily loss limit, which only stops the day. It can be bought without one for more. " + _LIVE),
    *_sets(plan="Tradeify Select Flex", links=(_TRADEIFY + "12853921", _TRADEIFY + "12853966", _TRADEIFY + "14369021"), columns={
        **_select_eval, "winning_day_amount": (100, 150, 200, 250), "payout_cap": (1_250, 2_500, 3_500, 4_500)}, **_select,
        drawdown_lock=None, funded_drawdown_lock=100, consistency=0.4, min_trading_days=3, payout_min_winning_days=5, payout_share=0.5, payout_min_amount=250,
        payout_moves_limit=100, profit_split=0.9),
    *_sets(plan="Tradeify Select Daily", links=(_TRADEIFY + "12853921", _TRADEIFY + "12853966", _TRADEIFY + "14369021"), columns={
        **_select_eval, "funded_max_drawdown": (1_000, 2_000, 2_500, 3_500), "funded_daily_loss_limit": (500, 1_000, 1_250, 1_750), "payout_buffer": (1_100, 2_100, 2_600, 3_600),
        "payout_min_profit": (1_100, 2_100, 2_600, 3_600), "payout_cap": (600, 1_250, 1_750, 2_500)}, **_select,
        drawdown_lock=None, funded_drawdown_lock=100, consistency=0.4, min_trading_days=3, payout_cycle_multiple=2, payout_min_amount=250, payout_moves_limit=100, profit_split=0.9),
    *_sets("Topstep", "Topstep Standard", (_TOPSTEP + "8284197", _TOPSTEP + "8284215", _TOPSTEP + "8284233", _TOPSTEP + "14289835"), (50, 100, 150), {**_topstep, "payout_cap": (2_000, 3_000, 5_000)},
        eval_fee_monthly=True, activation_fee=149, drawdown_lock=0, consistency=0.55, min_trading_days=2, payout_min_winning_days=5, winning_day_amount=150, payout_share=0.5,
        payout_min_amount=125, payout_moves_limit=0, profit_split=0.9),
    *_sets("Topstep", "Topstep Consistency", (_TOPSTEP + "8284197", _TOPSTEP + "8284215", _TOPSTEP + "8284233", _TOPSTEP + "14289835"), (50, 100, 150), {**_topstep, "payout_cap": (3_000, 4_000, 6_000)},
        eval_fee_monthly=True, activation_fee=149, drawdown_lock=0, consistency=0.55, min_trading_days=2, payout_interval_days=3, payout_consistency=0.4, payout_share=0.5,
        payout_min_amount=125, payout_moves_limit=0, profit_split=0.9),
    *_sets("Apex Trader Funding", "Apex EOD", (_APEX + "eod-evaluations/", _APEX + "eod-performance-accounts-pa/", _APEX + "eod-payouts/"), _ALL, {
        "profit_target": (1_500, 3_000, 6_000, 9_000), "max_drawdown": (1_000, 2_000, 3_000, 4_000), "daily_loss_limit": (500, 1_000, 1_500, 2_000), "funded_daily_loss_limit": (500, 1_000, 1_750, 2_500),
        "payout_buffer": (1_100, 2_100, 3_100, 4_100), "payout_min_profit": (1_600, 2_600, 3_600, 4_600), "winning_day_amount": (100, 250, 300, 350),
        "payout_caps": ((1_000,), (1_500, 1_500, 2_000, 2_500, 2_500, 3_000), (2_000, 2_500, 2_500, 3_000, 4_000, 4_000), (2_500, 3_000, 3_000, 3_000, 4_000, 5_000))},
        eval_fee=None, drawdown_lock=100, eval_max_days=21, activation_fee=79, payout_min_winning_days=5, payout_min_amount=500, payout_consistency=0.5, max_payouts=6, profit_split=1.0,
        fee_note="Apex changes its evaluation price with frequent sales and does not list it by account size, so enter the price you would pay. The $79 activation fee is the one on its home page.",
        notes="The 30 calendar days are counted as 21 trading days. The daily limit of the funded account rises with its profit at the firm and stays at the first level here. "
              "The page does not say where the loss limit stops rising, so $100 above the start is assumed."),
    *_sets("MyFundedFutures", "MyFundedFutures Rapid", (_MFFU + "13134709", _MFFU + "13286582"), _ALL, {
        "profit_target": (1_500, 3_000, 6_000, 9_000), "max_drawdown": (1_000, 2_000, 3_000, 4_500), "payout_buffer": (1_100, 2_100, 3_100, 4_600), "payout_min_profit": (1_600, 2_600, 3_600, 5_100),
        "eval_fee": (145, 209, 356, 463)},
        funded_drawdown_type="trailing_intraday", drawdown_lock=100, consistency=0.5, min_trading_days=2, payout_min_amount=500, profit_split=0.9,
        fee_note="The price comes from a review site that read it on September 5, 2026."),
    *_sets("FundedNext", "FundedNext Flex", (_NEXT + "17229829", _NEXT + "17229848"), (50, 100, 150), {
        "profit_target": (2_500, 5_000, 8_000), "max_drawdown": (1_500, 2_500, 4_000), "winning_day_amount": (200, 200, 250), "payout_cap": (1_500, 2_500, 4_000),
        "eval_fee": (141.99, 273.99, 490.99), "reset_fee": (82.99, 157.99, 284.99)},
        drawdown_lock=100, consistency=0.4, payout_min_winning_days=5, payout_min_cycle_profit=500, payout_share=0.5, payout_min_amount=250, max_payouts=5, payout_moves_limit=100, profit_split=0.95,
        notes="The account closes after five payouts."),
]}
