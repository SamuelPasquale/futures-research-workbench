# Changelog

## 0.1.0

This is the first version, so everything is new.

- **Data:** There is a synthetic data generator that makes 1-minute futures bars (`SYNES`, `SYNNQ`) with sessions, rolls and
  volatility clustering, and it gives the same result every time for the same seed. There are also importers for CSV,
  NinjaTrader 8 exports and Databento OHLCV files, front-contract selection without lookahead, back-adjustment, and data
  checks.
- **Engine:** Orders are turned into trades under one documented set of fill rules. It includes a cost model, OCO pairs, a flat
  time, exits before a roll, a lookahead test (`check_causal`), and three textbook strategies as examples.
- **Overfitting checks:** Every trial goes into a hash-chained ledger. You can write down your hypothesis in advance
  (pre-registration), and there is a separate holdout period that counts each time you look at it. The statistics are the
  probabilistic and deflated Sharpe, the probability of backtest overfitting (CSCV), Newey-West, a sign-flip test, and the
  minimum track record.
- **Portfolio:** You can combine trade lists from this engine or from other tools, see how the strategies correlate and what
  each one adds, and write the result to an HTML tear sheet.
- **Prop account simulator:** Rule sets are stored as JSON, and the ones that are included are only examples. It simulates the
  evaluation and funded stages with a block bootstrap, and it can compare several position sizes.
- **Browser UI:** `fwb ui` runs on 127.0.0.1 and records every run in the ledger. `fwb demo` writes a static, read-only copy
  that uses synthetic data.

A few things are still missing. There is no download command for data vendors, no SPA test or random-entry nulls, and no
exchange holiday calendar. The browser UI can only run single backtests, and intraday account rules are approximated from the
best and worst open profit of each trade.
