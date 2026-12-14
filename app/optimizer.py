"""Long-only mean-variance optimizer with a volatility cap.

Problem solved:
    maximize    mu' w                       (expected annual return)
    subject to  sqrt(w' S w) <= risk_level  (annualized volatility cap)
                sum(w) = 1, 0 <= w_i <= max_weight

mu and S are annualized from daily returns. S uses Ledoit-Wolf shrinkage
toward a scaled identity, which keeps the covariance well conditioned when
there are many assets and few observations.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeResult, minimize

TRADING_DAYS = 252
MIN_OBSERVATIONS = 30
WEIGHT_DECIMALS = 6
MAX_ASSETS = 150
MAX_ROWS = 20_000
SOLVER_SECONDS = 20.0

# SLSQP exit codes. 8 means the line search finds no better point. On a convex problem
# that is the optimum up to rounding, although SciPy reports it as a failure.
CONVERGED = (0, 8)


class OptimizationError(ValueError):
    """Raised when the inputs make the problem impossible to solve."""


class RiskTooLowError(OptimizationError):
    """No portfolio is calm enough. Carries the lowest volatility there is."""

    def __init__(self, risk_level: float, lowest: float) -> None:
        self.lowest = lowest
        super().__init__(
            f"risk_level={risk_level} is below the lowest achievable volatility "
            f"({lowest:.4f}) for these assets and max_weight."
        )


class SolverError(RuntimeError):
    """The solver ran out of time or did not converge. The inputs may be fine."""


def load_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Clean a ticker/date returns table: first column is the date, the rest are tickers."""
    if df.shape[1] < 2:
        raise OptimizationError("The CSV needs a date column and at least one ticker column.")
    if df.shape[1] - 1 > MAX_ASSETS or df.shape[0] > MAX_ROWS:
        raise OptimizationError(f"The limits are {MAX_ASSETS} assets and {MAX_ROWS} rows.")
    df = df.set_index(df.columns[0])
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.dropna(axis=1, how="all")
    # Comparisons with a missing value are false, so gaps pass and infinities do not.
    if ((df < -1) | (df > 100)).to_numpy().any():
        raise OptimizationError(
            "Returns must be finite decimals of at least -1 (0.01 = 1%). "
            "Are these prices or percentages?"
        )
    # Keep assets with enough history, then use the dates every kept asset shares.
    df = df.loc[:, df.count() >= MIN_OBSERVATIONS].dropna(axis=0, how="any")
    if df.shape[1] == 0 or df.shape[0] < MIN_OBSERVATIONS:
        raise OptimizationError(
            f"Not enough data: each asset needs at least {MIN_OBSERVATIONS} shared daily returns."
        )
    return df


def annualize(returns: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Expected annual returns and annual covariance."""
    data = returns.to_numpy(dtype=float)
    return data.mean(axis=0) * TRADING_DAYS, shrunk_covariance(data) * TRADING_DAYS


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


def volatility(weights: np.ndarray, cov: np.ndarray) -> float:
    return math.sqrt(max(float(weights @ cov @ weights), 0.0))


def optimize_portfolio(
    returns: pd.DataFrame, risk_level: float, max_weight: float
) -> dict[str, float]:
    """Return {ticker: weight} for the max-return portfolio under the volatility cap."""
    weights = solve(*annualize(returns), risk_level, max_weight)
    return {
        ticker: round(float(x), WEIGHT_DECIMALS)
        for ticker, x in zip(returns.columns, weights, strict=True)
        if x > 0
    }


def solve(mu: np.ndarray, cov: np.ndarray, risk_level: float, max_weight: float) -> np.ndarray:
    """The weights, in the order of mu."""
    if not (math.isfinite(risk_level) and risk_level > 0):
        raise OptimizationError(
            "risk_level must be a number greater than 0 (annualized volatility, e.g. 0.15 = 15%)."
        )
    if not 0 < max_weight <= 1:
        raise OptimizationError("max_weight must be in (0, 1].")
    n = len(mu)
    if max_weight * n < 1 - 1e-9:
        raise OptimizationError(
            f"With {n} assets and max_weight={max_weight} the weights cannot add up to 1 "
            f"(need max_weight >= {_round_up(1 / n):.4f})."
        )

    stop_at = time.monotonic() + SOLVER_SECONDS
    calmest = _min_variance(cov, max_weight, stop_at)
    lowest = volatility(calmest, cov)
    if lowest > risk_level * (1 + 1e-6):
        raise RiskTooLowError(risk_level, _round_up(lowest))
    if lowest >= risk_level * (1 - 1e-6):
        return _tidy(calmest, max_weight)  # The cap leaves no room for anything else.
    return _tidy(_max_return(mu, cov, risk_level, calmest, max_weight, stop_at), max_weight)


def _min_variance(cov: np.ndarray, max_weight: float, stop_at: float) -> np.ndarray:
    n = len(cov)
    scaled = cov / (np.trace(cov) / n or 1.0)
    return _slsqp(
        lambda w: w @ scaled @ w,
        lambda w: 2 * scaled @ w,
        np.full(n, 1.0 / n),
        max_weight,
        stop_at,
    )


def _max_return(
    mu: np.ndarray,
    cov: np.ndarray,
    risk_level: float,
    start: np.ndarray,
    max_weight: float,
    stop_at: float,
) -> np.ndarray:
    # No portfolio is more volatile than its most volatile asset, so a higher cap changes
    # nothing. Both functions are scaled to around 1, where SLSQP is accurate.
    cap = min(risk_level, 1.01 * math.sqrt(np.diag(cov).max()) or risk_level) ** 2
    scaled_mu = mu / (np.abs(mu).max() or 1.0)
    scaled_cov = cov / cap
    within_cap = {
        "type": "ineq",
        "fun": lambda w: 1.0 - w @ scaled_cov @ w,
        "jac": lambda w: -2 * scaled_cov @ w,
    }
    w = _slsqp(
        lambda w: -(scaled_mu @ w), lambda w: -scaled_mu, start, max_weight, stop_at, within_cap
    )
    if w @ scaled_cov @ w > 1 + 1e-6:
        raise SolverError("The solver did not converge.")
    return w


def _slsqp(
    objective: Callable[[np.ndarray], float],
    gradient: Callable[[np.ndarray], np.ndarray],
    start: np.ndarray,
    max_weight: float,
    stop_at: float,
    *constraints: dict[str, object],
) -> np.ndarray:
    n = len(start)

    def check_clock(_: np.ndarray) -> None:
        if time.monotonic() > stop_at:
            raise SolverError("The optimization took too long.")

    result: OptimizeResult = minimize(
        objective,
        start,
        jac=gradient,
        bounds=[(0.0, max_weight)] * n,
        constraints=[
            {"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones(n)},
            *constraints,
        ],
        method="SLSQP",
        callback=check_clock,
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    if result.status not in CONVERGED or abs(result.x.sum() - 1) > 1e-6:
        raise SolverError("The solver did not converge.")
    return result.x


def _tidy(w: np.ndarray, max_weight: float) -> np.ndarray:
    w = np.clip(w, 0.0, max_weight)
    w[w < 1e-6] = 0.0
    return w / w.sum()


def _round_up(x: float) -> float:
    """Four decimals, upward: a limit in a message has to work when it is typed back in."""
    return math.ceil(x * 10_000 - 1e-6) / 10_000
