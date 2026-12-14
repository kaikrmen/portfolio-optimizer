import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import page
from app.main import ORIGIN, app
from app.sample import LAYER_STEPS, RISK_STEPS

PAGE = Path(page.__file__).parent


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def texts(language: str) -> dict:
    return json.loads((PAGE / f"{language}.json").read_text("utf-8"))


def test_both_languages_have_the_same_texts() -> None:
    english, spanish = texts("en"), texts("es")
    assert english.keys() == spanish.keys()
    assert english["messages"].keys() == spanish["messages"].keys()
    for key, text in english["messages"].items():
        found = re.findall(r"\{\w+\}", spanish["messages"][key])
        assert sorted(found) == sorted(re.findall(r"\{\w+\}", text)), key


@pytest.mark.parametrize(
    ("query", "cookie", "expected"),
    [
        ("", None, "en"),
        ("?lang=es", None, "es"),
        ("", "es", "es"),
        ("?lang=en", "es", "en"),
        ("?lang=xx", None, "en"),
    ],
)
def test_the_language_of_the_page(
    client: TestClient, query: str, cookie: str | None, expected: str
) -> None:
    if cookie:
        client.cookies.set("lang", cookie)
    # The language of the browser is ignored on purpose.
    response = client.get(f"/{query}", headers={"Accept-Language": "es,en;q=0.5"})
    assert f'<html lang="{expected}">' in response.text
    assert response.headers["Content-Language"] == expected
    assert f'hreflang="{expected}" lang="{expected}" aria-current="true"' in response.text


@pytest.mark.parametrize("language", page.LANGUAGES)
def test_the_page_is_complete_and_has_nothing_inline(client: TestClient, language: str) -> None:
    text = client.get(f"/?lang={language}").text
    assert "{{" not in text
    assert re.search(r"<script>|<style|\sstyle=|\son[a-z]+=", text) is None
    blocks = re.findall(r'<script type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', text, re.S)
    assert [bool(json.loads(block)) for block in blocks] == [True, True]


def test_every_file_of_the_page_exists(client: TestClient) -> None:
    home = client.get("/").text.replace(ORIGIN, "")
    files = set(re.findall(r'"(/static/[^"]+)"', home))
    files |= {f"/static/{name}" for name in re.findall(r'url\("(.+?)"\)', _css(client))}
    assert len(files) >= 8
    for file in files:
        assert client.get(file).status_code == 200, file


def _css(client: TestClient) -> str:
    return client.get("/static/page.css").text


def test_files_for_search_engines(client: TestClient) -> None:
    assert f"Sitemap: {ORIGIN}/sitemap.xml" in client.get("/robots.txt").text
    assert f"<loc>{ORIGIN}/?lang=es</loc>" in client.get("/sitemap.xml").text


def test_the_sliders_offer_what_the_server_solves(client: TestClient) -> None:
    text = client.get("/").text
    risk, layer = (
        tuple(int(x) for x in re.search(pattern, text).groups())
        for pattern in (
            r'id="risk".*min="(\d+)" max="(\d+)" step="(\d+)"',
            r'id="layer".*min="(\d+)" max="(\d+)" step="(\d+)"',
        )
    )
    assert list(range(risk[0], risk[1] + 1, risk[2])) == list(RISK_STEPS)
    assert list(range(layer[0], layer[1] + 1, layer[2])) == list(LAYER_STEPS)


def test_the_page_shows_what_the_api_answers(client: TestClient) -> None:
    csv = client.get("/example_returns.csv").content
    shown = client.get("/sample-portfolios?layer=30").json()
    answer = client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", csv)},
        data={"risk_level": "0.16", "max_weight": "0.30"},
    ).json()["optimal_portfolio"]
    weights = dict(zip(shown["tickers"], shown["by_risk"]["16"]["weights"], strict=True))
    assert {ticker for ticker, w in weights.items() if w} == answer.keys()
    for ticker, weight in answer.items():
        assert weights[ticker] == pytest.approx(weight, abs=1e-5)


def test_the_impossible_orders(client: TestClient) -> None:
    thin = client.get("/sample-portfolios?layer=5").json()
    assert thin["lowest_volatility"] is None
    assert thin["by_risk"] == {}
    calm = client.get("/sample-portfolios?layer=30").json()
    assert min(int(risk) for risk in calm["by_risk"]) == 11
    assert client.get("/sample-portfolios?layer=31").status_code == 422


def test_the_numbers_in_the_text_are_true(client: TestClient) -> None:
    sample = client.get("/sample-portfolios?layer=60").json()
    alone = [risk for risk, _ in sample["alone"]]
    calmest = sample["calmest"]["volatility"]
    assert alone.index(min(alone)) == 0  # A
    for language in page.LANGUAGES:
        text = texts(language)["map_mix"]
        assert re.findall(r"[\d.]+%", text) == [f"{min(alone):.1%}", f"{calmest:.1%}"]
