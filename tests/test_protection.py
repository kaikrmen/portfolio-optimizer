import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main, protection
from app.main import app
from app.optimizer import MAX_ASSETS, SolverError

client = TestClient(app)
NUMBERS = {"risk_level": "0.2", "max_weight": "0.5"}


def send(content: bytes, data: dict[str, str] = NUMBERS):
    return client.post("/optimize-portfolio", files={"file": ("x.csv", content)}, data=data)


def test_an_upload_over_the_limit_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(protection, "MAX_BODY_BYTES", 1000)
    assert send(b"x" * 2000).status_code == 413


def test_an_upload_without_a_declared_size_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(protection, "MAX_BODY_BYTES", 1000)
    start = (
        b'--b\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n'
        b"Content-Type: text/csv\r\n\r\n"
    )
    response = client.post(
        "/optimize-portfolio",
        content=iter([start, b"x" * 600, b"x" * 600, b"\r\n--b--\r\n"]),
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )
    assert response.status_code == 413
    assert response.json() == {"detail": "File too large (max 20 MB)."}


@pytest.mark.parametrize(
    "content",
    [
        b"date" + b",a" * (2 * MAX_ASSETS + 1) + b"\n",
        b"date,a\n" + b"1,0.1\n" * 80_001,
        b"\xff\xfe\x00\x01",
        b"",
    ],
)
def test_wide_long_and_broken_files_are_rejected(content: bytes) -> None:
    assert send(content).status_code == 422


@pytest.mark.parametrize("value", ["nan", "inf", "abc"])
def test_numbers_have_to_be_finite(value: str) -> None:
    sample = client.get("/example_returns.csv").content
    assert send(sample, NUMBERS | {"risk_level": value}).status_code == 422
    assert send(sample, NUMBERS | {"max_weight": value}).status_code == 422


def test_a_solver_that_gives_up_is_not_the_fault_of_the_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def give_up(*_: object) -> None:
        raise SolverError("The optimization took too long.")

    monkeypatch.setattr(main, "optimize_portfolio", give_up)
    assert send(client.get("/example_returns.csv").content).status_code == 503


def test_a_full_queue_sends_visitors_away() -> None:
    async def scenario() -> None:
        slots = protection.SolverSlots(running=1, waiting=0)
        async with slots.take():
            with pytest.raises(HTTPException) as error:
                async with slots.take():
                    pass
            assert error.value.status_code == 503
        async with slots.take():
            pass  # The place is free again.

    asyncio.run(scenario())


@pytest.mark.parametrize("path", ["/", "/health", "/static/page.css", "/missing"])
def test_every_response_has_security_headers(path: str) -> None:
    headers = client.get(path).headers
    assert "unsafe" not in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


def test_only_the_api_documentation_may_load_swagger() -> None:
    response = client.get("/docs")
    assert response.status_code == 200
    assert "https://cdn.jsdelivr.net" in response.headers["Content-Security-Policy"]
