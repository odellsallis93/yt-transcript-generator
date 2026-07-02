"""Tests for the FastAPI endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

import app.main as main
from app.main import app
from app.transcript import Segment, TranscriptError, TranscriptResult

client = TestClient(app)


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_index_served():
    res = client.get("/")
    assert res.status_code == 200
    assert "YouTube Transcript Generator" in res.text


def test_transcript_endpoint_success(monkeypatch):
    def fake_fetch(value, languages=None):
        return TranscriptResult(
            video_id="dQw4w9WgXcQ",
            language="English",
            language_code="en",
            is_generated=False,
            segments=[Segment("hi", 0.0, 1.0)],
        )

    monkeypatch.setattr(main, "fetch_transcript", fake_fetch)
    res = client.get("/api/transcript", params={"video": "dQw4w9WgXcQ"})
    assert res.status_code == 200
    body = res.json()
    assert body["video_id"] == "dQw4w9WgXcQ"
    assert body["segment_count"] == 1
    assert body["full_text"] == "hi"


def test_transcript_endpoint_error(monkeypatch):
    def fake_fetch(value, languages=None):
        raise TranscriptError("Transcripts are disabled for video X.")

    monkeypatch.setattr(main, "fetch_transcript", fake_fetch)
    res = client.get("/api/transcript", params={"video": "X"})
    assert res.status_code == 422
    assert "disabled" in res.json()["detail"]


def test_transcript_endpoint_requires_video():
    res = client.get("/api/transcript")
    assert res.status_code == 422
