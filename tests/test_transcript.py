"""Tests for video id extraction and transcript fetching logic."""

from __future__ import annotations

import pytest

from app.transcript import (
    TranscriptError,
    extract_video_id,
    fetch_transcript,
)
from tests.conftest import FakeApi


@pytest.mark.parametrize(
    "value,expected",
    [
        ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/live/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("  dQw4w9WgXcQ  ", "dQw4w9WgXcQ"),
    ],
)
def test_extract_video_id_valid(value, expected):
    assert extract_video_id(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "not-a-url",
        "https://example.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?x=nope",
    ],
)
def test_extract_video_id_invalid(value):
    with pytest.raises(TranscriptError):
        extract_video_id(value)


def test_fetch_transcript_builds_result(sample_fetched):
    api = FakeApi(fetched=sample_fetched)
    result = fetch_transcript("https://youtu.be/dQw4w9WgXcQ", api=api)

    assert result.video_id == "dQw4w9WgXcQ"
    assert result.language_code == "en"
    assert len(result.segments) == 3
    # full_text skips whitespace-only segments.
    assert result.full_text == "Hello world second line"
    assert api.calls[0]["languages"] == ["en"]


def test_fetch_transcript_falls_back_when_language_missing(sample_fetched, no_transcript_error):
    class RetryApi(FakeApi):
        def fetch(self, video_id, languages=None):
            self.calls.append({"video_id": video_id, "languages": languages})
            if languages is not None:
                raise no_transcript_error
            return sample_fetched

    api = RetryApi()
    result = fetch_transcript("dQw4w9WgXcQ", languages=["zz"], api=api)

    assert len(result.segments) == 3
    assert api.calls[0]["languages"] == ["zz"]
    assert api.calls[1]["languages"] is None


def test_fetch_transcript_raises_friendly_error(no_transcript_error):
    api = FakeApi(raises=no_transcript_error)
    with pytest.raises(TranscriptError):
        fetch_transcript("dQw4w9WgXcQ", api=api)
