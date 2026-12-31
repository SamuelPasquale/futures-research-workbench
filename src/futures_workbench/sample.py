"""Sample results for looking around the portfolio page before you have any of your own.

These are RANDOM trades drawn with a small positive average on purpose. They are not backtests, they do not come from
any strategy or market, and their profit says nothing about trading. The three textbook strategies on the synthetic data
have no edge and lose their costs, which is correct but gives a portfolio page little to show.
"""
from __future__ import annotations

import zlib

import numpy as np
import pandas as pd

NOTE = "random trades with a profit built in; not a strategy and not market data"

# name -> trades per day, win rate, average win and loss in currency, share of the day's outcome tied to a common factor
SPECS = {
    "Sample trend": (0.55, 0.365, 640.0, 330.0, 0.45),
    "Sample breakout": (0.80, 0.42, 430.0, 280.0, 0.35),
    "Sample reversal": (0.70, 0.592, 260.0, 340.0, -0.25),
    "Sample overnight": (0.95, 0.515, 190.0, 185.0, 0.10),
    "Sample late day": (0.40, 0.465, 350.0, 270.0, 0.20),
}


def generate(start: str = "2021-01-04", end: str = "2024-12-31", seed: int = 7) -> dict:
    """name -> (daily frame of net, low and high, number of trades). The same seed always gives the same numbers."""
    days = pd.bdate_range(start, end).date
    common = np.random.default_rng(seed).standard_normal(len(days))
    out = {}
    for name, (freq, win_rate, win, loss, tied) in SPECS.items():
        rng = np.random.default_rng([seed, zlib.crc32(name.encode())])
        trades = rng.random(len(days)) < freq
        score = tied * common + np.sqrt(1 - tied**2) * rng.standard_normal(len(days))
        won = score > np.sqrt(2) * _erfinv(1 - 2 * win_rate)
        size = rng.gamma(4.0, 0.25, len(days))                               # spread of outcomes around the average
        net = np.where(won, win, -loss) * size * trades
        dip = rng.random(len(days)) * loss * 0.8 * trades                    # how far a winner went against the position first
        run = rng.random(len(days)) * win * 0.6 * trades
        frame = pd.DataFrame({"net": net, "low": np.where(net < 0, net, -dip), "high": np.where(net > 0, net + run * 0.2, run)}, index=pd.Index(days, name="session"))
        out[name] = (frame.round(2) + 0.0, int(trades.sum()))
    return out


def live(days: int = 70, seed: int = 8) -> tuple:
    """(name, frame, trades, the portfolio it follows): made-up actual trades of all sample strategies, for the pages that show
    them by day and compare them to a backtest."""
    parts = {name: frame.iloc[:days] for name, (frame, _) in generate("2025-01-02", "2025-06-30", seed).items()}
    rows = [{"session": day, "strategy": name, "net": net} for name, frame in parts.items() for day, net in frame["net"].items() if net]
    trades = pd.DataFrame(rows).sort_values(["session", "strategy"], ignore_index=True)
    return "Actual trades (sample)", sum(parts.values()).round(2) + 0.0, trades, "p:Sample portfolio"


def _erfinv(x: float) -> float:
    from statistics import NormalDist
    return NormalDist().inv_cdf((x + 1) / 2) / np.sqrt(2)
