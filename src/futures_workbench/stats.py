"""Statistics for judging a backtest that was chosen from many.

Each function names the paper it implements. Sharpe ratios are per observation (per day when the input is daily)
unless a function says otherwise.

- probabilistic_sharpe, min_track_record: Bailey and Lopez de Prado (2012), "The Sharpe Ratio Efficient Frontier".
- expected_max_sharpe, deflated_sharpe: Bailey and Lopez de Prado (2014), "The Deflated Sharpe Ratio".
- pbo_cscv: Bailey, Borwein, Lopez de Prado and Zhu (2017), "The Probability of Backtest Overfitting".
- min_backtest_years: Bailey, Borwein, Lopez de Prado and Zhu (2014), "Pseudo-Mathematics and Financial Charlatanism".
- newey_west_t: Newey and West (1987), HAC variance with Bartlett weights.
- sign_flip_pvalue: a sign-randomisation test of the mean of daily P&L.
"""
from __future__ import annotations

import itertools
import math
from statistics import NormalDist

import numpy as np

EULER_GAMMA = 0.5772156649015329
_N = NormalDist()


def sharpe(x) -> float:
    x = np.asarray(x, float)
    sd = x.std(ddof=1) if len(x) > 1 else 0.0
    return float(x.mean() / sd) if sd > 0 else 0.0


def moments(x) -> tuple[float, float]:
    """Skewness and raw (non-excess) kurtosis, population formulas."""
    x = np.asarray(x, float)
    m = x - x.mean()
    m2 = (m ** 2).mean()
    if m2 == 0:
        return 0.0, 3.0
    return float((m ** 3).mean() / m2 ** 1.5), float((m ** 4).mean() / m2 ** 2)


def probabilistic_sharpe(sr: float, n_obs: int, skew: float = 0.0, kurt: float = 3.0, sr0: float = 0.0) -> float:
    """PSR: the probability that the true Sharpe exceeds sr0, given an observed per-period Sharpe over n_obs periods
    whose returns have the given skewness and raw kurtosis."""
    den = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if den <= 0:
        raise ValueError("non-positive variance term; check skew and kurtosis")
    return _N.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(den))


def expected_max_sharpe(n_trials: int, var_sr: float, mean_sr: float = 0.0) -> float:
    """The Sharpe the best of n_trials unskilled, independent trials is expected to show, when Sharpe estimates across
    trials have variance var_sr."""
    if n_trials < 2:
        return mean_sr
    z1 = _N.inv_cdf(1.0 - 1.0 / n_trials)
    z2 = _N.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    return mean_sr + math.sqrt(var_sr) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(sr: float, n_obs: int, n_trials: int, var_sr: float, skew: float = 0.0, kurt: float = 3.0) -> dict:
    """DSR: PSR measured against the Sharpe that luck alone would produce from n_trials tries."""
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return {"dsr": probabilistic_sharpe(sr, n_obs, skew, kurt, sr0), "sr0": sr0, "sr": sr, "n_obs": n_obs, "n_trials": n_trials, "var_sr": var_sr}


def deflated_sharpe_from_returns(best, trial_sharpes, n_trials: int | None = None) -> dict:
    """best: per-period returns of the chosen configuration. trial_sharpes: the per-period Sharpe of every trial tried
    (their variance is used). n_trials defaults to len(trial_sharpes); pass a larger count when more was tried."""
    best, srs = np.asarray(best, float), np.asarray(trial_sharpes, float)
    g3, g4 = moments(best)
    return deflated_sharpe(sharpe(best), len(best), int(n_trials or len(srs)), float(srs.var(ddof=1)) if len(srs) > 1 else 0.0, g3, g4)


def pbo_cscv(M, n_splits: int = 10) -> dict:
    """Probability of backtest overfitting by combinatorially symmetric cross-validation.

    M: T x N array, the per-period P&L of N configurations over the same T periods. The rows are cut into n_splits
    blocks; every way of choosing half of them as "in sample" is one split. In each split the configuration with the
    best in-sample Sharpe is found and ranked out of sample. PBO is the share of splits in which that winner is at or
    below the out-of-sample median. Near 0.5 or above: choosing the best configuration is no better than chance."""
    M = np.asarray(M, float)
    T, N = M.shape
    if n_splits % 2 or n_splits < 2:
        raise ValueError("n_splits must be even and at least 2")
    if N < 2:
        raise ValueError("need at least two configurations")

    def score(X):
        sd, mu = X.std(axis=0, ddof=1), X.mean(axis=0)
        return np.divide(mu, sd, out=np.zeros_like(mu), where=sd > 0)

    used = T - T % n_splits
    blocks = np.array_split(np.arange(used), n_splits)
    logits = []
    for chosen in itertools.combinations(range(n_splits), n_splits // 2):
        ins = np.concatenate([blocks[i] for i in chosen])
        oos = np.concatenate([blocks[i] for i in range(n_splits) if i not in chosen])
        s_in, s_out = score(M[ins]), score(M[oos])
        best = int(np.argmax(s_in))
        rank = float((s_out < s_out[best]).sum()) + (float((s_out == s_out[best]).sum()) + 1.0) / 2.0   # 1 = worst, ties averaged
        w = rank / (N + 1.0)
        logits.append(math.log(w / (1.0 - w)))
    logits = np.array(logits)
    return {"pbo": float((logits <= 0).mean()), "n_combinations": len(logits), "logits": logits, "n_splits": n_splits, "n_configs": N, "n_obs_used": used}


def newey_west_t(x, lags: int | None = None) -> dict:
    """t-statistic of the mean with a variance that allows for autocorrelation. Default lag: floor(4 (T/100)^(2/9))."""
    x = np.asarray(x, float)
    T = len(x)
    if T < 3:
        return {"t": None, "lags": 0, "n_obs": T}
    L = int(math.floor(4 * (T / 100.0) ** (2.0 / 9.0))) if lags is None else int(lags)
    e = x - x.mean()
    v = float(e @ e) / T
    for j in range(1, min(L, T - 1) + 1):
        v += 2.0 * (1.0 - j / (L + 1.0)) * float(e[j:] @ e[:-j]) / T
    se = math.sqrt(v / T) if v > 0 else 0.0
    return {"t": float(x.mean() / se) if se > 0 else None, "lags": L, "n_obs": T, "mean": float(x.mean()), "se": se}


def min_track_record(sr: float, skew: float = 0.0, kurt: float = 3.0, sr0: float = 0.0, alpha: float = 0.05):
    """Observations needed before PSR(sr0) reaches 1 - alpha at this per-period Sharpe (None when sr <= sr0)."""
    if sr <= sr0:
        return None
    z = _N.inv_cdf(1.0 - alpha)
    return float(1.0 + (1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr) * (z / (sr - sr0)) ** 2)


def min_backtest_years(n_trials: int, sr_annual: float):
    """Years of data below which the best of n_trials unskilled trials is expected to show this annual Sharpe."""
    if n_trials < 2 or sr_annual <= 0:
        return None
    z = (1.0 - EULER_GAMMA) * _N.inv_cdf(1.0 - 1.0 / n_trials) + EULER_GAMMA * _N.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    return float((z / sr_annual) ** 2)


def sign_flip_pvalue(x, reps: int = 2000, seed: int = 0) -> float:
    """One-sided p-value of the mean of x being this high if each period's sign were a coin toss (zero-P&L days kept).
    It assumes a P&L distribution symmetric around zero under the null; it does not correct for how many strategies
    were tried."""
    x = np.asarray(x, float)
    if not len(x) or not np.any(x):
        return 1.0
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=(reps, len(x)))
    sims = (signs * x).mean(axis=1)
    return float((1 + (sims >= x.mean()).sum()) / (reps + 1))
