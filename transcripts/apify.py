"""Backup transcript retrieval via an Apify actor.

Used when YouTube blocks direct requests (``RequestBlocked``): Apify actors
run on infrastructure with their own proxy pools, so they succeed where a
cloud/data-center IP is banned. This costs Apify credits, so it only runs as
a fallback and only when a token is configured.

Configuration (environment variables):

- ``APIFY_API_TOKEN`` — required to enable the fallback.
- ``APIFY_ACTOR`` — actor to run (default: pintostudio~youtube-transcript-scraper).
- ``APIFY_TIMEOUT_SECONDS`` — how long to wait for the synchronous run (default 120).
- ``APIFY_API_BASE`` — API host override (default https://api.apify.com), mainly
  for pointing tests at a stub server.

The actor is invoked through Apify's run-sync-get-dataset-items endpoint,
which starts a run, waits for it, and returns the dataset items in one call.
Different transcript actors name their output fields differently, so parsing
is deliberately tolerant: it looks for a list of segment-shaped objects under
several well-known keys.
"""

import json
import os

import requests

from .errors import BackupServiceFailed
from .models import TranscriptSegment

DEFAULT_ACTOR = "pintostudio~youtube-transcript-scraper"
DEFAULT_API_BASE = "https://api.apify.com"
RUN_SYNC_PATH = "/v2/acts/{actor}/run-sync-get-dataset-items"

# Keys under which known transcript actors expose their segment lists.
_SEGMENT_LIST_KEYS = ("searchResult", "data", "transcript", "segments", "transcriptSegments")

_START_KEYS = ("start", "startMs", "offset")
_DURATION_KEYS = ("dur", "duration", "durationMs")


def is_configured() -> bool:
    return bool(os.environ.get("APIFY_API_TOKEN"))


def fetch_transcript(video_id: str) -> list[TranscriptSegment]:
    """Run the configured Apify actor and return transcript segments.

    Raises ``BackupServiceFailed`` on any failure (not configured, HTTP
    error, or unrecognizable output).
    """
    token = os.environ.get("APIFY_API_TOKEN")
    if not token:
        raise BackupServiceFailed(video_id, "APIFY_API_TOKEN is not configured")

    actor = os.environ.get("APIFY_ACTOR", DEFAULT_ACTOR).replace("/", "~")
    api_base = os.environ.get("APIFY_API_BASE", DEFAULT_API_BASE).rstrip("/")
    try:
        timeout = float(os.environ.get("APIFY_TIMEOUT_SECONDS", "120"))
    except ValueError:
        timeout = 120.0

    try:
        response = requests.post(
            api_base + RUN_SYNC_PATH.format(actor=actor),
            params={"token": token},
            json={"videoUrl": f"https://www.youtube.com/watch?v={video_id}"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise BackupServiceFailed(video_id, f"request to Apify failed ({exc})")

    # 201 is Apify's normal success status for run-sync endpoints.
    if not 200 <= response.status_code < 300:
        raise BackupServiceFailed(
            video_id, f"Apify returned HTTP {response.status_code}"
        )

    try:
        items = response.json()
    except ValueError:
        raise BackupServiceFailed(video_id, "Apify response is not valid JSON")

    segments = _extract_segments(items)
    if not segments:
        raise BackupServiceFailed(
            video_id, "no transcript segments found in the actor output"
        )
    return segments


def _extract_segments(items: object) -> list[TranscriptSegment]:
    """Find and normalize segment lists in an actor's dataset items."""
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []

    # The items may themselves be the segments, or each item may carry the
    # segment list under a known key.
    direct = _parse_segment_list(items)
    if direct:
        return direct

    segments: list[TranscriptSegment] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in _SEGMENT_LIST_KEYS:
            value = item.get(key)
            if isinstance(value, str):
                # Some actors serialize the segment list as a JSON string.
                try:
                    value = json.loads(value)
                except ValueError:
                    continue
            if isinstance(value, list):
                segments.extend(_parse_segment_list(value))
    return segments


def _parse_segment_list(value: list) -> list[TranscriptSegment]:
    segments = []
    for raw in value:
        segment = _parse_segment(raw)
        if segment is not None:
            segments.append(segment)
    return segments


def _parse_segment(raw: object) -> TranscriptSegment | None:
    if not isinstance(raw, dict):
        return None
    text = raw.get("text")
    if not isinstance(text, str) or not text.strip():
        return None

    start = _read_seconds(raw, _START_KEYS)
    if start is None:
        return None
    duration = _read_seconds(raw, _DURATION_KEYS) or 0.0
    return TranscriptSegment(text=text.strip(), start=start, duration=duration)


def _read_seconds(raw: dict, keys: tuple[str, ...]) -> float | None:
    for key in keys:
        if key not in raw:
            continue
        try:
            value = float(raw[key])
        except (TypeError, ValueError):
            continue
        return value / 1000.0 if key.endswith("Ms") else value
    return None
