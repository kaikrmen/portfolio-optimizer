import io

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.optimizer import load_returns, optimize_portfolio, shrunk_covariance

client = TestClient(app)


def make_returns(n_assets=12, n_days=500, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n_days)
    vols = np.linspace(0.08, 0.40, n_assets) / np.sqrt(252)
    drifts = np.linspace(0.02, 0.18, n_assets) / 252
    market = rng.normal(0, 0.01, n_days)
    data = drifts + 0.5 * market[:, None] + rng.normal(0, 1, (n_days, n_assets)) * vols
    df = pd.DataFrame(data, columns=[f"T{i}" for i in range(n_assets)])
    df.insert(0, "date", dates.strftime("%Y-%m-%d"))
    return df


def post(df, risk_level, max_weight):
    buf = io.BytesIO(df.to_csv(index=False).encode())
    return client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", buf, "text/csv")},
        data={"risk_level": str(risk_level), "max_weight": str(max_weight)},
    )


def portfolio_vol(df, weights):
    rets = load_returns(df.copy())
    cov = shrunk_covariance(rets.to_numpy()) * 252
    w = np.array([weights.get(t, 0.0) for t in rets.columns])
    return float(np.sqrt(w @ cov @ w))


def test_weights_sum_to_one_and_respect_max_weight():
    df = make_returns()
    r = post(df, 1.0, 0.15)
    assert r.status_code == 200
    w = r.json()["optimal_portfolio"]
    assert abs(sum(w.values()) - 1) < 1e-4
    assert max(w.values()) <= 0.15 + 1e-6


def test_volatility_cap_is_respected():
    df = make_returns()
    w = post(df, 0.12, 0.3).json()["optimal_portfolio"]
    assert portfolio_vol(df, w) <= 0.12 + 1e-4


def test_tighter_risk_gives_lower_volatility():
    df = make_returns()
    loose = post(df, 0.25, 0.3).json()["optimal_portfolio"]
    tight = post(df, 0.10, 0.3).json()["optimal_portfolio"]
    assert portfolio_vol(df, tight) < portfolio_vol(df, loose)


def test_risk_below_minimum_is_rejected():
    r = post(make_returns(), 0.001, 0.3)
    assert r.status_code == 422
    assert "lowest achievable volatility" in r.json()["detail"]


def test_infeasible_max_weight_is_rejected():
    r = post(make_returns(n_assets=4), 1.0, 0.2)
    assert r.status_code == 422


def test_missing_values_are_handled():
    df = make_returns()
    df.loc[5:10, "T3"] = np.nan
    r = post(df, 1.0, 0.2)
    assert r.status_code == 200


def test_bad_csv_is_rejected():
    r = client.post(
        "/optimize-portfolio",
        files={"file": ("x.csv", io.BytesIO(b"only_one_column\n1\n2\n"), "text/csv")},
        data={"risk_level": "1", "max_weight": "0.5"},
    )
    assert r.status_code == 422


@pytest.mark.parametrize("n_assets", [1, 50])
def test_shrunk_covariance_is_symmetric_psd(n_assets):
    x = np.random.default_rng(1).normal(size=(60, n_assets))
    s = shrunk_covariance(x)
    assert np.allclose(s, s.T)
    assert np.linalg.eigvalsh(s).min() > -1e-12


def test_unconstrained_risk_picks_top_sample_mean_assets():
    # With a non-binding risk cap the optimum is to fill the highest-mean assets up to max_weight.
    rets = load_returns(make_returns())
    w = optimize_portfolio(rets, 1.0, 0.25)
    top4 = set(rets.mean().sort_values(ascending=False).index[:4])
    assert set(w) == top4
    assert all(abs(x - 0.25) < 1e-4 for x in w.values())
