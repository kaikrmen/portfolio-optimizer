"""Every portfolio that the page can show, solved from the sample CSV.

The page offers 12 values of max_weight and 19 of risk_level. That is a fixed amount of
work, so a visitor cannot make the server do more of it by moving the sliders.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.optimizer import RiskTooLowError, annualize, load_returns, solve, volatility

SAMPLE_CSV = Path(__file__).parent.parent / "example_returns.csv"
LAYER_STEPS = range(5, 65, 5)  # max_weight, percent
RISK_STEPS = range(6, 25)  # risk_level, percent


class Portfolio(BaseModel):
    volatility: float
    expected_return: float
    weights: list[float]


class SamplePortfolios(BaseModel):
    tickers: list[str]
    alone: list[tuple[float, float]]
    """Volatility and expected return of each asset without the others."""
    max_weight: float
    lowest_volatility: float | None
    """None if the weights cannot add up to 1."""
    calmest: Portfolio | None
    by_risk: dict[int, Portfolio]
    """The optimum for each risk_level in percent, as far as there is one."""


@lru_cache(maxsize=1)
def _model() -> tuple[list[str], np.ndarray, np.ndarray]:
    returns = load_returns(pd.read_csv(SAMPLE_CSV))
    return list(returns.columns), *annualize(returns)


@lru_cache(maxsize=len(LAYER_STEPS))
def sample_portfolios(layer: int) -> SamplePortfolios:
    tickers, mu, cov = _model()
    max_weight = layer / 100
    alone = [
        (round(float(risk), 5), round(float(climb), 5))
        for risk, climb in zip(np.sqrt(np.diag(cov)), mu, strict=True)
    ]

    def portfolio(risk_level: float) -> Portfolio:
        w = solve(mu, cov, risk_level, max_weight)
        return Portfolio(
            volatility=round(volatility(w, cov), 5),
            expected_return=round(float(mu @ w), 5),
            weights=[round(float(x), 5) for x in w],
        )

    if layer * len(tickers) < 100:
        return SamplePortfolios(
            tickers=tickers,
            alone=alone,
            max_weight=max_weight,
            lowest_volatility=None,
            calmest=None,
            by_risk={},
        )
    try:
        solve(mu, cov, 1e-6, max_weight)
        raise AssertionError("no sample is this calm")
    except RiskTooLowError as error:
        lowest = error.lowest
    return SamplePortfolios(
        tickers=tickers,
        alone=alone,
        max_weight=max_weight,
        lowest_volatility=lowest,
        calmest=portfolio(lowest),
        by_risk={risk: portfolio(risk / 100) for risk in RISK_STEPS if risk / 100 >= lowest},
    )
