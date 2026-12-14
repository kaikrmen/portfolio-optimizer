import io
import os
from pathlib import Path
from typing import Annotated

import pandas as pd
from fastapi import Cookie, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from app.optimizer import (
    MAX_ASSETS,
    MAX_ROWS,
    OptimizationError,
    SolverError,
    load_returns,
    optimize_portfolio,
)
from app.page import choose_language, render_pages, render_sitemap
from app.protection import (
    MAX_UPLOAD_BYTES,
    TOO_LARGE,
    BodyLimit,
    SecurityHeaders,
    SolverSlots,
)
from app.sample import LAYER_STEPS, SAMPLE_CSV, SamplePortfolios, sample_portfolios

# Render sets RENDER_EXTERNAL_URL to the public address of the service.
ORIGIN = os.environ.get("PUBLIC_URL") or os.environ.get(
    "RENDER_EXTERNAL_URL", "http://localhost:8000"
)
ORIGIN = ORIGIN.rstrip("/")
YEAR = 365 * 24 * 3600

app = FastAPI(
    title="Portfolio Optimizer",
    description=(
        "Max expected return under an annualized volatility cap "
        "(long-only, Ledoit-Wolf covariance)."
    ),
    version="1.1.0",
    redoc_url=None,
)
app.add_middleware(BodyLimit)
app.add_middleware(SecurityHeaders)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

slots = SolverSlots(running=2, waiting=8)
pages = render_pages(ORIGIN)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/optimize-portfolio")
async def optimize(
    file: Annotated[
        UploadFile,
        File(description="CSV of daily returns: first column date, one column per ticker"),
    ],
    risk_level: Annotated[float, Form(description="Max annualized volatility, e.g. 0.15 = 15%")],
    max_weight: Annotated[float, Form(description="Max weight per asset, e.g. 0.15")],
) -> dict[str, dict[str, float]]:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=TOO_LARGE)
    try:
        async with slots.take():
            # In a thread, so that health checks are answered while it calculates.
            weights = await run_in_threadpool(_optimize_csv, raw, risk_level, max_weight)
    except OptimizationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SolverError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"optimal_portfolio": weights}


def _optimize_csv(raw: bytes, risk_level: float, max_weight: float) -> dict[str, float]:
    # A rough look before pandas builds a table: a 20 MB file can hold millions of columns.
    # Twice the limit leaves room for blank lines and commas in names.
    lines = raw.count(b"\n") + raw.count(b"\r") + 1
    if lines > 4 * MAX_ROWS or any(line.count(b",") > 2 * MAX_ASSETS for line in raw.splitlines()):
        raise OptimizationError(f"The limits are {MAX_ASSETS} assets and {MAX_ROWS} rows.")
    try:
        table = pd.read_csv(io.BytesIO(raw))
    except Exception as error:
        raise OptimizationError("Could not parse the CSV file.") from error
    return optimize_portfolio(load_returns(table), risk_level, max_weight)


# The page


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def page(
    lang: str | None = None, remembered: Annotated[str | None, Cookie(alias="lang")] = None
) -> HTMLResponse:
    language = choose_language(lang, remembered)
    response = HTMLResponse(pages[language])
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Content-Language"] = language
    response.headers["Vary"] = "Cookie"
    if lang == language:
        response.set_cookie(
            "lang", language, max_age=YEAR, samesite="lax", secure=ORIGIN.startswith("https:")
        )
    return response


@app.get("/sample-portfolios", include_in_schema=False)
def sample(
    response: Response, layer: Annotated[int, Query(description="max_weight in percent")]
) -> SamplePortfolios:
    if layer not in LAYER_STEPS:
        raise HTTPException(422, "layer must be one of the steps of the page")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return sample_portfolios(layer)


@app.get("/example_returns.csv", include_in_schema=False)
async def sample_csv() -> FileResponse:
    return FileResponse(
        SAMPLE_CSV, media_type="text/csv", headers={"Cache-Control": "public, max-age=3600"}
    )


@app.get("/robots.txt", include_in_schema=False)
async def robots() -> PlainTextResponse:
    return PlainTextResponse(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n")


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap() -> Response:
    return Response(render_sitemap(ORIGIN), media_type="application/xml")
