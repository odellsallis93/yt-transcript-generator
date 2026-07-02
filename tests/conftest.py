"""Shared pytest fixtures and lightweight fakes for the YouTube API."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from youtube_transcript_api._errors import NoTranscriptFound


@dataclass
class FakeSnippet:
    text: str
    start: float
    duration: float


class FakeFetched:
    def __init__(self, snippets, language="English", language_code="en", is_generated=False):
        self.snippets = snippets
        self.language = language
        self.language_code = language_code
        self.is_generated = is_generated


class FakeApi:
    """Stand-in for YouTubeTranscriptApi used in tests (no network)."""

    def __init__(self, fetched: FakeFetched | None = None, raises: Exception | None = None):
        self._fetched = fetched
        self._raises = raises
        self.calls: list[dict] = []

    def fetch(self, video_id, languages=None):
        self.calls.append({"video_id": video_id, "languages": languages})
        if self._raises is not None:
            raise self._raises
        return self._fetched


@pytest.fixture
def sample_fetched() -> FakeFetched:
    return FakeFetched(
        snippets=[
            FakeSnippet("Hello world", 0.0, 1.5),
            FakeSnippet("second line", 1.5, 2.0),
            FakeSnippet("   ", 3.5, 0.5),
        ]
    )


@pytest.fixture
def no_transcript_error() -> NoTranscriptFound:
    return NoTranscriptFound("vid12345678", ["en"], {})
