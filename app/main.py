import io

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from app.optimizer import OptimizationError, load_returns, optimize_portfolio

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

app = FastAPI(
    title="Portfolio Optimizer",
    description="Max expected return under an annualized volatility cap (long-only, Ledoit-Wolf covariance).",
    version="1.0.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/optimize-portfolio")
async def optimize(
    file: UploadFile = File(..., description="CSV of daily returns: first column date, one column per ticker"),
    risk_level: float = Form(..., description="Max annualized volatility, e.g. 0.15 = 15%"),
    max_weight: float = Form(..., description="Max weight per asset, e.g. 0.15"),
) -> dict[str, dict[str, float]]:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 20 MB).")
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception:
        raise HTTPException(status_code=422, detail="Could not parse the CSV file.")

    try:
        weights = optimize_portfolio(load_returns(df), risk_level, max_weight)
    except OptimizationError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"optimal_portfolio": weights}
