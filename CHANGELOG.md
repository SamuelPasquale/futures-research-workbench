# Changelog

## 0.6.1

- **Text:** The application, the README and the guides use standard terms such as maximum drawdown, correlation, probability, lookahead bias and
  out-of-sample. No calculation has changed.

## 0.6.0

- **Live results:** The page now shows a calendar with the profit of every day and week, the trades of a selected day, a table of months, the balance of the
  account beside its loss limit, and the progress toward each rule of the account. Fills that belong to one entry count as one trade.
- **Monitor page:** The comparison to the backtest has its own page. It covers the whole account and each strategy, with a chart, the usual number of trades and
  a status for each. The last two years of the backtest or all of it can be used. A page of your own in the folder `monitor` is shown on the same page.

## 0.5.2

- **Tear sheets:** The sheets keep their layout and colors, and now have the typeface and finish of the browser pages. Table labels are written out in
  full.
- **Explanations:** Every number, limit and setting now says what it measures, over what period and what it assumes. A sentence below each slider changes
  with its value.
- **Length and failures:** The length of an account test and the number of evaluations that may be bought can be selected on the Prop accounts page, in
  the portfolio search and in the comparison. The search always used one year with a new evaluation after every failure before.
- **Portfolio search:** Added a limit for the chance of a payout, marked the figures that are outside a limit, and explained each figure below the results. A strategy with a
  short history is left out instead of stopping the search.
- **Live results:** The chart of an account shows where a lost account ends and a new one starts.
- **Prop accounts:** Corrected the LucidFlex prices to those of the version with a daily loss limit, which is the version that is included.
- **Fixed:** `fwb account` stopped with an error instead of printing its table. The table now also shows the own money that a plan needs.

## 0.5.0

- **Design:** The browser pages have a new design, plain names and an explanation of each term. They also work on a phone.
- **Strategies page:** Make a strategy from menus, write code in the page, upload a file, or keep notes on ideas.
- **Prop accounts:** The published rules of 29 accounts from six firms replace the illustrative rule sets. The evaluation and the funded account can
  have different sizes, and the page follows one account day by day.
- **Several accounts:** A plan with copied accounts can be tested over time, with a limit on own money, a reserve for fees and rules for adding the
  next account.
- **Account settings:** Waiting for the largest payout, stopping after the last payout, a daily stop of your own, a lower future profit, and the
  largest position held at one time compared to the limit of the account.
- **Lows inside the day:** Backtests save the profit through each day, so the low of a portfolio is measured minute by minute. Results without
  this detail are added at their separate lows, as before.
- **Portfolio page:** Comparison to holding the market, notes, export and import, correlation by month, and up to four portfolios side by side.
- **Library:** Search and status filters for a large number of results.
- **Pages of your own:** A folder in the workspace can add a page to the menu.
- **Portfolio search:** Finds the strategies and sizes that suit an account within your limits, and checks them on history that was not searched.
- **Variations:** Up to 60 versions of a strategy can be tested from the Backtest page.
- **Live results:** Compares your trades with the range that the backtest makes likely, applies the rules of an account to them, and lists them by day
  and by strategy.
- **Rule files:** New fields for payout shares, minimums, changing caps, consistency, reset prices and a loss limit that moves after a payout.
- **Changed:** The rule sets `example_50k_eod`, `example_50k_static` and `example_100k_intraday` were removed. Use an included account or your own file.

- **Results:** The README shows tear sheets of the four strategies based on published research, from 2010 to 2026.
- **Documentation:** The README explains where to get your own price data and which files can be loaded.
- **CSV import:** Files with separate date and time columns can write the time as 0930, and a full time column is used first when a file
  has both.
- **Demo:** The portfolio page and its tear sheet now show the same figures. The page used daily results rounded to whole dollars.

## 0.4.0

- **Tear sheets:** New design with the equity curve, drawdown, results by period and net by year on one dark page. The other tables and charts
  are under **More detail**, and **Save PNG** saves the sheet as an image.
- **Periods:** `render`, `render_daily` and `render_portfolio` accept `periods`, which sets the columns of the table and marks those parts of
  the equity curve, including a holdout.
- **Other programs:** `tearsheet.render_summary` draws a tear sheet from results that were calculated elsewhere.

## 0.3.0

- **Strategies:** Added four strategies based on published trading research, `raschke_80_20`, `noise_area_momentum`,
  `volatility_breakout` and `first_hour_trend_day`, with their full rules and sources.
- **Engine:** Added `exit_bar`, which closes a trade at the next open after an exit signal.
- **Tear sheets:** Reports on the synthetic data now state that the prices are not market data.

## 0.2.0

- **Portfolio page:** The browser UI combines saved results into a portfolio, with a size for each one. The equity curve, drawdown, monthly
  table, correlations and contributions are recalculated when a size changes. Portfolios can be saved.
- **Tear sheets:** Added yearly results, a shaded monthly table, rolling Sharpe ratio, distributions, results by weekday and entry hour, and
  the largest drawdowns. Any saved result, trade list or portfolio can now be opened as a tear sheet from the page.
- **Loading files:** Bar data, strategy files, trade lists and rule sets can be loaded from the page. Each file is previewed and checked
  before it is added.
- **Prop account page:** The account simulator runs on a portfolio as well as a single backtest, compares sizes, and marks those above a
  chosen chance of a net loss.
- **Workspace:** Everything loaded or saved is stored in one folder, separate from the package (`fwb ui --workspace`).
- **Backtest page:** Runs the lookahead test, supports your own strategies, and saves results.
- **Sample results:** Random trades with a profit built in, for viewing the portfolio page before you have results of your own.
- **Changed:** The trial ledger of `fwb ui` is now `trials.jsonl` in the workspace. Use `--ledger trials.jsonl` to continue an existing one.
- **Fixed:** The server now also refuses requests that carry the address of another site.
- **Fixed:** CSV files saved as "CSV UTF-8" by a spreadsheet can be loaded.

## 0.1.0

Initial release.

- **Data:** Deterministic synthetic 1-minute futures data (`SYNES`, `SYNNQ`) with sessions, rolls and volatility clustering. Importers for
  CSV, NinjaTrader 8 exports and Databento OHLCV files, front-contract selection without lookahead, back-adjustment, and data checks.
- **Engine:** Conversion of orders to trades under one documented set of fill rules, including a cost model, OCO pairs, flat time, roll
  exits, a lookahead test (`check_causal`), and three textbook example strategies.
- **Overfitting checks:** Hash-chained trial ledger, pre-registration, and a holdout that records each use. Statistics include probabilistic
  and deflated Sharpe, probability of backtest overfitting (CSCV), Newey-West, sign-flip test, and minimum track record.
- **Portfolio:** Combination of trade lists from this engine or other tools, correlation and contribution of each strategy, and HTML tear
  sheets.
- **Prop account simulator:** Rule sets as JSON (illustrative examples only), evaluation and funded stages, block-bootstrap simulation, and
  comparison of position sizes.
- **Browser UI:** `fwb ui` runs on 127.0.0.1 and records every run in the ledger. `fwb demo` writes a static read-only copy on synthetic
  data.

Known limitations: no vendor download command, SPA test, random-entry nulls or exchange holiday calendar. The browser UI only runs single
backtests, and intraday account rules are approximated from the best and worst open profit of each trade.
