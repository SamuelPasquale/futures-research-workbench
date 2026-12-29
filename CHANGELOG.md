# Changelog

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
