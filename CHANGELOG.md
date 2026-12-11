# Changelog

## 0.1.0

First version. Everything is new.

- **Data**: deterministic synthetic 1-minute futures tape (`SYNES`, `SYNNQ`) with sessions, rolls and volatility
  clustering; importers for CSV, NinjaTrader 8 exports and Databento OHLCV files you hold; front-contract selection
  without lookahead; back-adjustment; data checks.
- **Engine**: orders to trades under one documented set of fill rules, a cost model, OCO pairs, flat time, roll exits;
  a lookahead test (`check_causal`); three textbook example strategies.
- **Research integrity**: hash-chained trial ledger, pre-registration, sealed holdout with counted looks; probabilistic
  and deflated Sharpe, probability of backtest overfitting (CSCV), Newey-West, sign-flip test, minimum track record.
- **Portfolio**: combine trade lists from this engine or other tools; correlation and contribution figures;
  self-contained HTML tear sheets.
- **Prop account simulator**: rule sets as JSON data (illustrative examples only), evaluation and funded stages,
  block-bootstrap simulation, size sweep.
- **Browser UI**: `fwb ui` on 127.0.0.1 with every run recorded in the ledger; `fwb demo` writes a static read-only copy
  on synthetic data.

Known limits: no vendor download command yet; no SPA test or random-entry nulls; no exchange holiday calendar; the
browser UI runs single backtests only; intraday account rules are approximated from each trade's excursions.
