"""End-to-end tests of the Flask endpoint with the HTTP layer faked.

The fake sits at the requests boundary (transcripts' session), so these
exercise the full real pipeline: innertube scrape -> track resolution ->
timedtext fetch -> XML parsing -> JSON response.
"""

import pytest

import app as appmod
import transcripts
from tests.conftest import FakeResponse, FakeSession

VIDEO_ID = "abc12345678"
URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


@pytest.fixture
def client():
    return appmod.app.test_client()


@pytest.fixture(autouse=True)
def clear_cache():
    transcripts._cache.clear()
    yield
    transcripts._cache.clear()


def install_session(monkeypatch, responses):
    session = FakeSession(responses)
    monkeypatch.setattr(transcripts, "_get_session", lambda: session)
    return session


def test_full_pipeline(client, monkeypatch, fixtures):
    install_session(
        monkeypatch,
        [
            FakeResponse(fixtures("watch_page.html")),
            FakeResponse(fixtures("player_ok.json")),
            FakeResponse(fixtures("timedtext.xml")),
        ],
    )

    resp = client.get(f"/api/transcript?url={URL}")
    data = resp.get_json()

    assert resp.status_code == 200, data
    assert data["videoId"] == VIDEO_ID
    assert data["language"] == {"code": "en", "name": "English"}
    assert data["isGenerated"] is False
    assert data["isTranslated"] is False
    assert [lang["code"] for lang in data["availableLanguages"]] == ["en", "de"]
    assert data["translationLanguages"] == [
        {"code": "es", "name": "Spanish"},
        {"code": "fr", "name": "French"},
    ]
    assert data["segments"][0] == {"start": 0.0, "duration": 2.5, "text": "Hello & welcome"}
    assert len(data["segments"]) == 4


def test_metadata_cache_avoids_rescrape(client, monkeypatch, fixtures):
    session = install_session(
        monkeypatch,
        [
            FakeResponse(fixtures("watch_page.html")),
            FakeResponse(fixtures("player_ok.json")),
            FakeResponse(fixtures("timedtext.xml")),
            # Second request only needs the timedtext fetch.
            FakeResponse(fixtures("timedtext.xml")),
        ],
    )

    assert client.get(f"/api/transcript?url={URL}").status_code == 200
    resp = client.get(f"/api/transcript?url={URL}&lang=de")
    assert resp.status_code == 200
    assert resp.get_json()["language"]["code"] == "de"

    methods = [method for method, _, _ in session.requests]
    assert methods == ["GET", "POST", "GET", "GET"], "metadata must be fetched only once"


def test_translation_request_appends_tlang(client, monkeypatch, fixtures):
    session = install_session(
        monkeypatch,
        [
            FakeResponse(fixtures("watch_page.html")),
            FakeResponse(fixtures("player_ok.json")),
            FakeResponse(fixtures("timedtext.xml")),
        ],
    )

    resp = client.get(f"/api/transcript?url={URL}&lang=fr")
    data = resp.get_json()
    assert resp.status_code == 200
    assert data["language"] == {"code": "fr", "name": "French (translated)"}
    assert data["isTranslated"] is True
    assert session.requests[-1][1].endswith("&tlang=fr")


def test_invalid_url_is_400(client):
    resp = client.get("/api/transcript?url=https://example.com/nope")
    assert resp.status_code == 400


def test_unknown_language_is_404(client, monkeypatch, fixtures):
    install_session(
        monkeypatch,
        [FakeResponse(fixtures("watch_page.html")), FakeResponse(fixtures("player_ok.json"))],
    )
    resp = client.get(f"/api/transcript?url={URL}&lang=ja")
    assert resp.status_code == 404
    assert "Available languages" in resp.get_json()["error"]


@pytest.mark.parametrize(
    ("fixture_name", "expected_status", "expected_fragment"),
    [
        ("player_bot.json", 502, "blocked"),
        ("player_age_restricted.json", 403, "age-restricted"),
        ("player_unavailable.json", 404, "unavailable"),
        ("player_no_captions.json", 404, "no caption tracks"),
    ],
)
def test_error_mapping(client, monkeypatch, fixtures, fixture_name, expected_status, expected_fragment):
    install_session(
        monkeypatch,
        [FakeResponse(fixtures("watch_page.html")), FakeResponse(fixtures(fixture_name))],
    )
    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == expected_status
    assert expected_fragment in resp.get_json()["error"]


def test_http_429_maps_to_502(client, monkeypatch):
    install_session(monkeypatch, [FakeResponse("", status_code=429)])
    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 502
