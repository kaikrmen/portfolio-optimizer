import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize_scalar

from app import optimizer
from app.optimizer import (
    OptimizationError,
    RiskTooLowError,
    SolverError,
    annualize,
    load_returns,
    optimize_portfolio,
    solve,
    volatility,
)


def random_returns(n_assets: int, n_days: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    data = rng.normal(0, 0.02, (n_days, n_assets)) + rng.normal(0, 0.008, (n_days, 1))
    return pd.DataFrame(data, columns=[f"T{i}" for i in range(n_assets)])


def distance_from_optimum(
    w: np.ndarray, mu: np.ndarray, cov: np.ndarray, risk_level: float, max_weight: float
) -> float:
    """An upper bound for the return that a better portfolio could still add.

    For any price g >= 0 of risk, no portfolio beats w by more than
    max_v (mu - 2g S w)'(v - w) + g (risk_level^2 - w'Sw), by convexity of the variance.
    The inner maximum fills the best assets up to max_weight. The best g is searched.
    """
    full = int(1 / max_weight + 1e-12)

    def bound(log_price: float) -> float:
        price = np.exp(log_price)
        slope = mu - 2 * price * cov @ w
        ranked = np.sort(slope)[::-1]
        best = max_weight * ranked[:full].sum()
        if full < len(w):
            best += (1 - full * max_weight) * ranked[full]
        return best - slope @ w + price * (risk_level**2 - w @ cov @ w)

    # The bound is convex in the price. A grid finds the valley, then the search its floor.
    grid = np.linspace(-12, 9, 300)
    lowest = int(np.argmin([bound(x) for x in grid]))
    around = (grid[max(lowest - 1, 0)], grid[min(lowest + 1, 299)])
    return minimize_scalar(bound, bounds=around, method="bounded", options={"xatol": 1e-9}).fun


@pytest.mark.parametrize("n_assets", [3, 10, 40])
@pytest.mark.parametrize("max_weight", [0.4, 1.0])
@pytest.mark.parametrize("room", [1.02, 1.3, 2.5])
def test_the_result_is_the_optimum(n_assets: int, max_weight: float, room: float) -> None:
    for seed in range(5):
        mu, cov = annualize(random_returns(n_assets, 250, seed))
        with pytest.raises(RiskTooLowError) as error:
            solve(mu, cov, 1e-6, max_weight)
        risk_level = error.value.lowest * room
        w = solve(mu, cov, risk_level, max_weight)
        assert w.sum() == pytest.approx(1, abs=1e-5)
        assert w.min() >= 0
        assert w.max() <= max_weight + 1e-5
        assert volatility(w, cov) <= risk_level * (1 + 1e-4)
        assert distance_from_optimum(w, mu, cov, risk_level, max_weight) < 1e-4


def test_a_stuck_line_search_does_not_return_the_calmest_portfolio() -> None:
    # SLSQP ends here with code 8 at the optimum. The first version took that for a
    # failure and answered with the minimum variance portfolio: 6% return instead of 69%.
    returns = random_returns(20, 250, seed=6)
    weights = optimize_portfolio(returns, 0.25, 1.0)
    annual = returns.mean() * 252
    assert sum(annual[ticker] * w for ticker, w in weights.items()) > 0.69


@pytest.mark.parametrize("risk_level", [float("nan"), float("inf"), 0.0, -0.1])
def test_risk_level_has_to_be_a_positive_number(risk_level: float) -> None:
    with pytest.raises(OptimizationError, match="risk_level must be"):
        optimize_portfolio(random_returns(5, 60, 0), risk_level, 0.5)


def test_a_huge_risk_level_is_the_same_as_no_limit() -> None:
    returns = random_returns(5, 60, 0)
    assert optimize_portfolio(returns, 1e200, 0.5) == optimize_portfolio(returns, 10, 0.5)


def test_the_limits_in_the_messages_work_when_typed_back() -> None:
    returns = random_returns(11, 250, 3)
    with pytest.raises(RiskTooLowError) as risk:
        optimize_portfolio(returns, 0.01, 0.5)
    assert optimize_portfolio(returns, float(f"{risk.value.lowest:.4f}"), 0.5)
    # 1/11 is 0.09090..., and 11 x 0.0909 is less than 1.
    with pytest.raises(OptimizationError, match=r"max_weight >= 0\.0910"):
        optimize_portfolio(returns, 1, 0.05)
    assert optimize_portfolio(returns, 1, 0.0910)


@pytest.mark.parametrize("value", [np.inf, -np.inf, -1.5, 1e300])
def test_impossible_returns_are_rejected(value: float) -> None:
    returns = random_returns(3, 60, 0)
    returns.loc[4, "T1"] = value
    returns.insert(0, "date", range(len(returns)))
    with pytest.raises(OptimizationError, match="finite decimals"):
        load_returns(returns)


def test_too_many_assets_are_rejected() -> None:
    returns = random_returns(optimizer.MAX_ASSETS + 2, 40, 0)
    with pytest.raises(OptimizationError, match="limits are"):
        load_returns(returns)


def test_the_solver_stops_when_its_time_is_over(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(optimizer, "SOLVER_SECONDS", -1.0)
    with pytest.raises(SolverError, match="too long"):
        optimize_portfolio(random_returns(10, 60, 0), 0.5, 0.5)


def test_assets_without_movement_are_allowed() -> None:
    returns = random_returns(3, 60, 0)
    returns[:] = 0.0
    assert sum(optimize_portfolio(returns, 0.1, 0.5).values()) == pytest.approx(1, abs=1e-5)
