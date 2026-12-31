"""A strategy of your own, from first line to report card. Run it with:  python examples/custom_strategy.py

The strategy is a textbook one (follow the first hour of the cash session) and is not claimed to make money. On the
synthetic data nothing can. The point is the workflow: write `orders`, prove it cannot see the future, record every
variant, and read the result against the number of variants tried.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from futures_workbench import account, engine, firms, research, strategies, synth


@dataclass
class FirstHour:
    """At `decide_at`, go with the direction of the move since the 09:30 ET open. One trade a day at most."""
    decide_at: str = "10:30"
    stop_ticks: int = 40
    min_move_ticks: int = 8
    name: str = "first_hour"

    @property
    def params(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "name"}

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        tick = engine.INSTRUMENTS[str(bars["symbol"].iat[0])].tick
        minute = strategies.et_minute(bars)
        h, m = self.decide_at.split(":")
        # The signal bar is the last one that closes before `decide_at`. The order is filled at the next bar's open.
        opens = pd.Series(np.flatnonzero(minute == 570), index=bars["session"][minute == 570].to_numpy())
        signal = pd.Series(np.flatnonzero(minute == int(h) * 60 + int(m) - 1), index=bars["session"][minute == int(h) * 60 + int(m) - 1].to_numpy())
        rows = []
        for session, b in signal.items():
            if session not in opens.index or bars["contract"].iat[opens[session]] != bars["contract"].iat[b]:
                continue                                                # no open bar that day, or a roll inside the hour
            move = bars["close"].iat[b] - bars["open"].iat[opens[session]]
            if abs(move) >= self.min_move_ticks * tick:
                rows.append({"bar": b, "side": 1 if move > 0 else -1, "stop_ticks": float(self.stop_ticks), "tag": "first_hour"})
        return engine.make_orders(rows)


@dataclass
class Cheat(FirstHour):
    """The same thing with a bug of the usual kind: it reads the session's last close. check_causal catches it."""
    name: str = "first_hour_cheat"

    def orders(self, bars: pd.DataFrame) -> pd.DataFrame:
        orders = super().orders(bars)
        last_close = bars.groupby("session")["close"].transform("last").to_numpy()
        orders["side"] = np.where(last_close[orders["bar"]] > bars["close"].to_numpy()[orders["bar"]], 1, -1)
        return orders


def main(start: str = "2022-01-03", end: str = "2023-12-29", paths: int = 500) -> dict:
    bars = synth.generate("SYNES", start, end, seed=7)

    # 1. Can it see the future? Bars after each order's signal bar are hidden and the strategy is run again.
    honest, cheat = strategies.check_causal(FirstHour(), bars), strategies.check_causal(Cheat(), bars)
    print(f"lookahead test, FirstHour: {'passed' if not honest else 'FAILED'}")
    print(f"lookahead test, Cheat:     {'passed' if not cheat else 'FAILED, as it should'}")

    # 2. Try variants. Each one is recorded; the last months are sealed and not touched.
    with tempfile.TemporaryDirectory() as tmp:
        study = research.Study(os.path.join(tmp, "trials.jsonl"), holdout_start=str(pd.Timestamp(end) - pd.DateOffset(months=6))[:10])
        sweep = study.sweep(FirstHour, {"decide_at": ["10:00", "10:30", "11:00"], "stop_ticks": [20, 40, 80]}, bars)
        best = FirstHour(**sweep.best_params())
        result = study.run(best, bars)
        card = study.report(result)
        print()
        print(research.card_text(card))

        # 3. What would the best variant do to a funded account? (One of the included prop accounts.)
        table = account.size_sweep(account.daily_extremes(result), firms.RULES["Tradeify Select Flex 50K"], sizes=(1, 2, 3), paths=paths)
        print()
        print(table[["size", "pass_rate", "p_payout", "cash_median", "p_net_loss"]].to_string(index=False, float_format=lambda v: f"{v:,.2f}"))
        return {"honest": honest, "cheat": cheat, "trials": study.n_trials("first_hour"), "card": card, "account": table}


if __name__ == "__main__":
    main()
