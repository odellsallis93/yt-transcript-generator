"""Unit tests for the Apify backup module (offline; requests are faked)."""

import json

import pytest

import transcripts.apify as apify
from transcripts.errors import BackupServiceFailed

VIDEO_ID = "abc12345678"


class FakeApifyResponse:
    def __init__(self, payload, status_code=201):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError("not json")
        return self._payload


@pytest.fixture(autouse=True)
def token(monkeypatch):
    monkeypatch.setenv("APIFY_API_TOKEN", "test-token")


def test_is_configured(monkeypatch):
    assert apify.is_configured()
    monkeypatch.delenv("APIFY_API_TOKEN")
    assert not apify.is_configured()


def test_actor_env_override_normalizes_slash(monkeypatch):
    monkeypatch.setenv("APIFY_ACTOR", "someuser/some-actor")
    urls = []

    def fake_post(url, params=None, json=None, timeout=None):
        urls.append(url)
        return FakeApifyResponse([{"searchResult": [{"start": 0, "dur": 1, "text": "hi"}]}])

    monkeypatch.setattr(apify.requests, "post", fake_post)
    apify.fetch_transcript(VIDEO_ID)
    assert "someuser~some-actor" in urls[0]


def test_http_error_raises_backup_failed(monkeypatch):
    monkeypatch.setattr(
        apify.requests, "post", lambda *a, **kw: FakeApifyResponse({}, status_code=402)
    )
    with pytest.raises(BackupServiceFailed) as exc_info:
        apify.fetch_transcript(VIDEO_ID)
    assert "HTTP 402" in str(exc_info.value)


def test_empty_output_raises_backup_failed(monkeypatch):
    monkeypatch.setattr(apify.requests, "post", lambda *a, **kw: FakeApifyResponse([]))
    with pytest.raises(BackupServiceFailed):
        apify.fetch_transcript(VIDEO_ID)


def test_extract_pintostudio_shape():
    items = [
        {
            "searchResult": [
                {"start": "0.320", "dur": "4.080", "text": "first"},
                {"start": "4.400", "dur": "2.000", "text": "second"},
            ]
        }
    ]
    segments = apify._extract_segments(items)
    assert [s.text for s in segments] == ["first", "second"]
    assert segments[0].start == 0.32
    assert segments[0].duration == 4.08


def test_extract_json_string_segments():
    items = [
        {
            "transcriptSegments": json.dumps(
                [{"start": 0.0, "duration": 3.12, "text": "encoded"}]
            )
        }
    ]
    segments = apify._extract_segments(items)
    assert len(segments) == 1
    assert segments[0].text == "encoded"
    assert segments[0].duration == 3.12


def test_extract_millisecond_fields():
    items = [{"transcript": [{"startMs": 1500, "durationMs": 2500, "text": "ms"}]}]
    segments = apify._extract_segments(items)
    assert segments[0].start == 1.5
    assert segments[0].duration == 2.5


def test_extract_items_that_are_segments():
    items = [
        {"start": 0, "dur": 1, "text": "a"},
        {"start": 1, "dur": 1, "text": "b"},
    ]
    segments = apify._extract_segments(items)
    assert [s.text for s in segments] == ["a", "b"]


def test_extract_skips_garbage():
    items = [
        {"searchResult": [{"start": "oops", "text": "no start"}, {"text": "no times"}]},
        {"unrelated": True},
        "not a dict",
    ]
    assert apify._extract_segments(items) == []
