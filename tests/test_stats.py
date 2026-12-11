import math

import numpy as np
import pytest

from futures_workbench import stats


def test_psr_and_track_record():
    assert stats.probabilistic_sharpe(0.0, 250) == pytest.approx(0.5)
    # negative skew and fat tails make the same Sharpe less certain; more observations make it more certain
    sr = 2.5 / math.sqrt(12)
    normal = stats.probabilistic_sharpe(sr, 24, sr0=1.0 / math.sqrt(12))
    assert stats.probabilistic_sharpe(sr, 24, -2.448, 10.164, 1.0 / math.sqrt(12)) < normal < stats.probabilistic_sharpe(sr, 48, sr0=1.0 / math.sqrt(12))
    # with normal returns PSR is the usual z-test of a Sharpe ratio: SE = sqrt((1 + SR^2 / 2) / (n - 1))
    z = (sr - 1.0 / math.sqrt(12)) / math.sqrt((1 + sr * sr / 2) / 23)
    assert normal == pytest.approx(0.5 * math.erfc(-z / math.sqrt(2)))
    n = stats.min_track_record(0.1, alpha=0.05)
    assert stats.probabilistic_sharpe(0.1, round(n) + 1) >= 0.95 > stats.probabilistic_sharpe(0.1, round(n) - 3)
    assert stats.min_track_record(-0.1) is None
    with pytest.raises(ValueError):
        stats.probabilistic_sharpe(2.0, 100, skew=3.0, kurt=1.0)


def test_expected_max_sharpe_matches_simulation():
    rng = np.random.default_rng(0)
    for n in (10, 100, 1000):
        sim = rng.standard_normal((4000, n)).max(axis=1).mean()
        assert stats.expected_max_sharpe(n, 1.0) == pytest.approx(sim, rel=0.03)
    assert stats.expected_max_sharpe(1, 1.0) == 0.0
    assert stats.expected_max_sharpe(100, 0.01) == pytest.approx(0.1 * stats.expected_max_sharpe(100, 1.0))


def test_deflated_sharpe_punishes_selection():
    rng = np.random.default_rng(1)
    T, N = 750, 200
    noise = rng.standard_normal((T, N))                       # 200 strategies with no edge
    srs = np.array([stats.sharpe(noise[:, j]) for j in range(N)])
    best = noise[:, int(np.argmax(srs))]
    assert stats.probabilistic_sharpe(stats.sharpe(best), T) > 0.97          # taken alone the best one looks significant
    d = stats.deflated_sharpe_from_returns(best, srs)
    assert d["dsr"] < 0.9 and d["n_trials"] == N                              # counted against 200 tries it does not
    skilled = rng.standard_normal(T) + 0.2                                    # a real edge survives the same deflation
    assert stats.deflated_sharpe_from_returns(skilled, srs)["dsr"] > 0.99
    assert stats.deflated_sharpe_from_returns(best, srs, n_trials=5000)["dsr"] < d["dsr"]


def test_pbo():
    rng = np.random.default_rng(2)
    noise = rng.standard_normal((1000, 40))
    p = stats.pbo_cscv(noise, 10)
    assert p["n_combinations"] == math.comb(10, 5) and 0.3 < p["pbo"] < 0.7     # picking the best of pure noise: a coin toss
    real = noise.copy()
    real[:, 7] += 0.25                                                          # one configuration with a persistent edge
    assert stats.pbo_cscv(real, 10)["pbo"] < 0.05
    with pytest.raises(ValueError):
        stats.pbo_cscv(noise, 5)
    with pytest.raises(ValueError):
        stats.pbo_cscv(noise[:, :1], 4)


def test_newey_west_and_sign_flip():
    rng = np.random.default_rng(3)
    x = rng.standard_normal(2000) + 0.1
    nw = stats.newey_west_t(x)
    plain = x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))
    assert nw["t"] == pytest.approx(plain, rel=0.15) and nw["lags"] == 7
    e = rng.standard_normal(4000)
    ar = np.empty(4000)
    ar[0] = e[0]
    for i in range(1, 4000):
        ar[i] = 0.6 * ar[i - 1] + e[i]
    ar += 0.1
    naive = ar.mean() / (ar.std(ddof=1) / math.sqrt(len(ar)))
    assert abs(stats.newey_west_t(ar)["t"]) < 0.75 * abs(naive)                 # autocorrelation widens the error
    assert stats.newey_west_t([1.0, 2.0])["t"] is None
    assert stats.sign_flip_pvalue(x) < 0.01
    assert stats.sign_flip_pvalue(rng.standard_normal(500)) > 0.02
    assert stats.sign_flip_pvalue(np.zeros(50)) == 1.0


def test_min_backtest_years():
    # the best of 45 unskilled trials is expected to show an annual Sharpe of 1 within about five years
    assert stats.min_backtest_years(45, 1.0) == pytest.approx(5.0, abs=0.4)
    assert stats.min_backtest_years(1, 1.0) is None and stats.min_backtest_years(10, -1.0) is None
    assert stats.moments(np.zeros(5)) == (0.0, 3.0) and stats.sharpe([1.0]) == 0.0
