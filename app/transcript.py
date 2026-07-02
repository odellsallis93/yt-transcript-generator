"""Core logic for extracting YouTube video IDs and fetching transcripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

# An 11 character YouTube video id made up of URL-safe base64 characters.
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


class TranscriptError(Exception):
    """Raised when a transcript cannot be produced for a given input."""


@dataclass
class Segment:
    """A single timed line of a transcript."""

    text: str
    start: float
    duration: float

    def to_dict(self) -> dict:
        return {"text": self.text, "start": self.start, "duration": self.duration}


@dataclass
class TranscriptResult:
    """The full result of a transcript request."""

    video_id: str
    language: str
    language_code: str
    is_generated: bool
    segments: list[Segment] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return " ".join(seg.text.strip() for seg in self.segments if seg.text.strip())

    def to_dict(self) -> dict:
        return {
            "video_id": self.video_id,
            "language": self.language,
            "language_code": self.language_code,
            "is_generated": self.is_generated,
            "segment_count": len(self.segments),
            "full_text": self.full_text,
            "segments": [seg.to_dict() for seg in self.segments],
        }


def extract_video_id(value: str) -> str:
    """Extract an 11 character YouTube video id from a URL or bare id.

    Supports the common YouTube URL shapes (watch, youtu.be, embed, shorts,
    live) as well as a raw video id.
    """

    if not value or not value.strip():
        raise TranscriptError("No video URL or id provided.")

    candidate = value.strip()

    if _VIDEO_ID_RE.match(candidate):
        return candidate

    parsed = urlparse(candidate if "//" in candidate else f"https://{candidate}")
    host = (parsed.hostname or "").lower().removeprefix("www.")

    if host == "youtu.be":
        video_id = parsed.path.lstrip("/").split("/")[0]
        if _VIDEO_ID_RE.match(video_id):
            return video_id

    if host in {"youtube.com", "m.youtube.com", "music.youtube.com"}:
        query = parse_qs(parsed.query)
        if "v" in query and _VIDEO_ID_RE.match(query["v"][0]):
            return query["v"][0]

        # /embed/<id>, /shorts/<id>, /live/<id>, /v/<id>
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"embed", "shorts", "live", "v"}:
            if _VIDEO_ID_RE.match(parts[1]):
                return parts[1]

    raise TranscriptError(f"Could not find a YouTube video id in: {value!r}")


def fetch_transcript(
    value: str,
    languages: list[str] | None = None,
    api: YouTubeTranscriptApi | None = None,
) -> TranscriptResult:
    """Fetch the transcript for a YouTube video URL or id.

    ``languages`` is an ordered list of preferred language codes. The first
    available one is returned; if none match, the library falls back to any
    available transcript.
    """

    video_id = extract_video_id(value)
    client = api or YouTubeTranscriptApi()
    preferred = languages or ["en"]

    try:
        fetched = client.fetch(video_id, languages=preferred)
    except NoTranscriptFound:
        # Retry without a language preference so we return *something* useful.
        try:
            fetched = client.fetch(video_id)
        except CouldNotRetrieveTranscript as exc:
            raise TranscriptError(_friendly_error(exc, video_id)) from exc
    except CouldNotRetrieveTranscript as exc:
        raise TranscriptError(_friendly_error(exc, video_id)) from exc

    segments = [
        Segment(text=snippet.text, start=snippet.start, duration=snippet.duration)
        for snippet in fetched.snippets
    ]

    return TranscriptResult(
        video_id=video_id,
        language=getattr(fetched, "language", "unknown"),
        language_code=getattr(fetched, "language_code", "unknown"),
        is_generated=bool(getattr(fetched, "is_generated", False)),
        segments=segments,
    )


def _friendly_error(exc: Exception, video_id: str) -> str:
    if isinstance(exc, TranscriptsDisabled):
        return f"Transcripts are disabled for video {video_id}."
    if isinstance(exc, NoTranscriptFound):
        return f"No transcript was found for video {video_id}."
    if isinstance(exc, VideoUnavailable):
        return f"Video {video_id} is unavailable."
    return f"Could not retrieve a transcript for video {video_id}: {exc}"
