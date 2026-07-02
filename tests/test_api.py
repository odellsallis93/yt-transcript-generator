"""End-to-end tests of the Flask endpoint with the HTTP layer faked.

The fake sits at the requests boundary (transcripts' session), so these
exercise the full real pipeline: innertube fetch -> track resolution ->
timedtext fetch -> XML parsing -> JSON response.
"""

import pytest

import app as appmod
import transcripts
from tests.conftest import FakeResponse, FakeSession
from transcripts.innertube import INNERTUBE_CLIENTS

VIDEO_ID = "abc12345678"
URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"

NUM_CLIENTS = len(INNERTUBE_CLIENTS)


@pytest.fixture
def client():
    return appmod.app.test_client()


@pytest.fixture(autouse=True)
def clear_state(monkeypatch):
    transcripts._cache.clear()
    transcripts._session = None
    # Retries and their backoff sleeps are opt-in per test.
    monkeypatch.setenv("YT_BLOCK_RETRIES", "0")
    monkeypatch.delenv("APIFY_API_TOKEN", raising=False)
    monkeypatch.setattr(transcripts, "_sleep", lambda seconds: None)
    yield
    transcripts._cache.clear()
    transcripts._session = None


def install_session(monkeypatch, responses):
    session = FakeSession(responses)
    monkeypatch.setattr(transcripts, "_get_session", lambda: session)
    return session


def all_blocked():
    """One fully blocked metadata fetch: every client plus the watch page."""
    return [FakeResponse("", status_code=429) for _ in range(NUM_CLIENTS + 1)]


def test_full_pipeline(client, monkeypatch, fixtures):
    install_session(
        monkeypatch,
        [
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


def test_metadata_cache_avoids_refetch(client, monkeypatch, fixtures):
    session = install_session(
        monkeypatch,
        [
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
    assert methods == ["POST", "GET", "GET"], "metadata must be fetched only once"


def test_translation_request_appends_tlang(client, monkeypatch, fixtures):
    session = install_session(
        monkeypatch,
        [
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
    install_session(monkeypatch, [FakeResponse(fixtures("player_ok.json"))])
    resp = client.get(f"/api/transcript?url={URL}&lang=ja")
    assert resp.status_code == 404
    assert "Available languages" in resp.get_json()["error"]


@pytest.mark.parametrize(
    ("fixture_name", "expected_status", "expected_fragment"),
    [
        ("player_age_restricted.json", 403, "age-restricted"),
        ("player_unavailable.json", 404, "unavailable"),
        ("player_no_captions.json", 404, "no caption tracks"),
    ],
)
def test_error_mapping(client, monkeypatch, fixtures, fixture_name, expected_status, expected_fragment):
    install_session(monkeypatch, [FakeResponse(fixtures(fixture_name))])
    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == expected_status
    assert expected_fragment in resp.get_json()["error"]


def test_blocked_everywhere_maps_to_502(client, monkeypatch):
    install_session(monkeypatch, all_blocked())
    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 502
    assert "blocked" in resp.get_json()["error"]


def test_block_retry_rotates_session_and_succeeds(client, monkeypatch, fixtures):
    """Strategy 3: a blocked attempt is retried once with a fresh session."""
    monkeypatch.setenv("YT_BLOCK_RETRIES", "1")

    sessions = [
        FakeSession(all_blocked()),
        FakeSession(
            [
                FakeResponse(fixtures("player_ok.json")),
                FakeResponse(fixtures("timedtext.xml")),
            ]
        ),
    ]
    built = []
    monkeypatch.setattr(transcripts, "build_session", lambda: built.append(1) or sessions[len(built) - 1])

    sleeps = []
    monkeypatch.setattr(transcripts, "_sleep", sleeps.append)

    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 200
    assert len(built) == 2, "a fresh session must be built for the retry"
    assert len(sleeps) == 1 and sleeps[0] > 0, "retry must back off first"
    assert not sessions[0]._responses and not sessions[1]._responses


def test_block_exhausted_retries_maps_to_502(client, monkeypatch):
    monkeypatch.setenv("YT_BLOCK_RETRIES", "1")

    sessions = [FakeSession(all_blocked()), FakeSession(all_blocked())]
    built = []
    monkeypatch.setattr(transcripts, "build_session", lambda: built.append(1) or sessions[len(built) - 1])

    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 502
    assert len(built) == 2


class FakeApifyResponse:
    def __init__(self, payload, status_code=201):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


def test_apify_backup_serves_transcript_when_blocked(client, monkeypatch):
    """Strategy 4: blocked + APIFY_API_TOKEN configured -> Apify fallback."""
    monkeypatch.setenv("APIFY_API_TOKEN", "test-token")
    install_session(monkeypatch, all_blocked())

    calls = []

    def fake_post(url, params=None, json=None, timeout=None):
        calls.append((url, params, json))
        return FakeApifyResponse(
            [
                {
                    "searchResult": [
                        {"start": "0.320", "dur": "4.080", "text": "Hello from Apify"},
                        {"start": "4.400", "dur": "2.000", "text": "Second segment"},
                    ]
                }
            ]
        )

    monkeypatch.setattr(transcripts.apify.requests, "post", fake_post)

    resp = client.get(f"/api/transcript?url={URL}")
    data = resp.get_json()

    assert resp.status_code == 200, data
    assert data["source"] == "apify"
    assert data["videoId"] == VIDEO_ID
    assert data["segments"] == [
        {"start": 0.32, "duration": 4.08, "text": "Hello from Apify"},
        {"start": 4.4, "duration": 2.0, "text": "Second segment"},
    ]
    assert "backup" in data["language"]["name"].lower()

    url, params, body = calls[0]
    assert "run-sync-get-dataset-items" in url
    assert params == {"token": "test-token"}
    assert VIDEO_ID in body["videoUrl"]


def test_apify_backup_failure_reports_both_errors(client, monkeypatch):
    monkeypatch.setenv("APIFY_API_TOKEN", "test-token")
    install_session(monkeypatch, all_blocked())
    monkeypatch.setattr(
        transcripts.apify.requests,
        "post",
        lambda *args, **kwargs: FakeApifyResponse({}, status_code=500),
    )

    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 502
    error = resp.get_json()["error"]
    assert "blocked" in error
    assert "backup transcript service failed" in error


def test_no_apify_token_keeps_block_error(client, monkeypatch):
    install_session(monkeypatch, all_blocked())
    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 502
    assert "blocked" in resp.get_json()["error"]


def test_apify_not_used_for_non_block_errors(client, monkeypatch, fixtures):
    monkeypatch.setenv("APIFY_API_TOKEN", "test-token")
    install_session(monkeypatch, [FakeResponse(fixtures("player_no_captions.json"))])

    def fail_post(*args, **kwargs):
        raise AssertionError("Apify must not be called for definitive answers")

    monkeypatch.setattr(transcripts.apify.requests, "post", fail_post)

    resp = client.get(f"/api/transcript?url={URL}")
    assert resp.status_code == 404
