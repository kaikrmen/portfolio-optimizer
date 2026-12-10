"""Long-only mean-variance optimizer with a volatility cap.

Problem solved:
    maximize    mu' w                       (expected annual return)
    subject to  sqrt(w' S w) <= risk_level  (annualized volatility cap)
                sum(w) = 1, 0 <= w_i <= max_weight

mu and S are annualized from daily returns. S uses Ledoit-Wolf shrinkage
toward a constant-correlation target, which keeps the covariance well
conditioned when there are many assets and few observations.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize

TRADING_DAYS = 252
MIN_OBSERVATIONS = 30
WEIGHT_DECIMALS = 6


class OptimizationError(ValueError):
    """Raised when the inputs make the problem impossible to solve."""


def load_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Clean a ticker/date returns table: first column is the date, the rest are tickers."""
    if df.shape[1] < 2:
        raise OptimizationError("The CSV needs a date column and at least one ticker column.")
    df = df.set_index(df.columns[0])
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.dropna(axis=1, how="all")
    # Keep assets with enough history, then use the dates every kept asset shares.
    df = df.loc[:, df.count() >= MIN_OBSERVATIONS].dropna(axis=0, how="any")
    if df.shape[1] == 0 or df.shape[0] < MIN_OBSERVATIONS:
        raise OptimizationError(
            f"Not enough data: each asset needs at least {MIN_OBSERVATIONS} shared daily returns."
        )
    return df


def shrunk_covariance(returns: np.ndarray) -> np.ndarray:
    """Ledoit-Wolf (2004) shrinkage of the sample covariance toward a scaled identity."""
    t, n = returns.shape
    x = returns - returns.mean(axis=0)
    sample = x.T @ x / t
    target = np.trace(sample) / n * np.eye(n)

    d2 = np.linalg.norm(sample - target, "fro") ** 2
    if d2 == 0:
        return sample
    # Average distance of each daily outer product x_k x_k' from the sample covariance.
    row_sq = (x**2).sum(axis=1)
    b_bar2 = ((row_sq**2).sum() - t * np.linalg.norm(sample, "fro") ** 2) / t**2
    delta = min(b_bar2, d2) / d2
    return delta * target + (1 - delta) * sample


def _min_variance(cov: np.ndarray, max_weight: float) -> np.ndarray:
    n = cov.shape[0]
    res = minimize(
        lambda w: w @ cov @ w,
        np.full(n, 1.0 / n),
        jac=lambda w: 2 * cov @ w,
        bounds=[(0.0, max_weight)] * n,
        constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0}],
        method="SLSQP",
        options={"maxiter": 500, "ftol": 1e-12},
    )
    return res.x


def optimize_portfolio(returns: pd.DataFrame, risk_level: float, max_weight: float) -> dict[str, float]:
    """Return {ticker: weight} for the max-return portfolio under the volatility cap."""
    if risk_level <= 0:
        raise OptimizationError("risk_level must be greater than 0 (annualized volatility, e.g. 0.15 = 15%).")
    if not 0 < max_weight <= 1:
        raise OptimizationError("max_weight must be in (0, 1].")

    tickers = list(returns.columns)
    n = len(tickers)
    if max_weight * n < 1 - 1e-9:
        raise OptimizationError(
            f"With {n} assets and max_weight={max_weight} the weights cannot add up to 1 "
            f"(need max_weight >= {1 / n:.4f})."
        )

    data = returns.to_numpy(dtype=float)
    mu = data.mean(axis=0) * TRADING_DAYS
    cov = shrunk_covariance(data) * TRADING_DAYS
    var_cap = risk_level**2

    w_min = _min_variance(cov, max_weight)
    min_vol = float(np.sqrt(w_min @ cov @ w_min))
    if min_vol > risk_level * (1 + 1e-6):
        raise OptimizationError(
            f"risk_level={risk_level} is below the lowest achievable volatility "
            f"({min_vol:.4f}) for these assets and max_weight."
        )

    res = minimize(
        lambda w: -(mu @ w),
        w_min,  # feasible starting point
        jac=lambda w: -mu,
        bounds=[(0.0, max_weight)] * n,
        constraints=[
            {"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones(n)},
            {"type": "ineq", "fun": lambda w: var_cap - w @ cov @ w, "jac": lambda w: -2 * cov @ w},
        ],
        method="SLSQP",
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    w = res.x if res.success else w_min

    w = np.clip(w, 0.0, max_weight)
    w[w < 1e-6] = 0.0
    w = w / w.sum()
    return {t: round(float(x), WEIGHT_DECIMALS) for t, x in zip(tickers, w) if x > 0}
