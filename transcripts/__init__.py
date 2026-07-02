"""From-scratch YouTube transcript retrieval.

Public API:

    captions = get_captions(video_id)          # caption track metadata (cached)
    track, translate_to = captions.resolve(lang_or_none)
    segments = fetch_segments(track, video_id, translate_to)

See PLAN.md for the design rationale.

Blocked requests (``RequestBlocked``/``IpBlocked``) are retried with a fresh
session — new cookies and a different User-Agent, plus a new proxy exit IP
when a rotating proxy is configured (see ``transcripts.proxies``) — after a
jittered backoff. The number of retries comes from the ``YT_BLOCK_RETRIES``
env var; when unset it defaults to 10 with a rotating proxy configured
(each retry gets a fresh IP) and 1 otherwise.
"""

import os
import random
import threading
import time
from typing import Callable, TypeVar

import requests

from . import proxies
from .client import build_session, checked_get
from .errors import PoTokenRequired, RequestBlocked, TranscriptError  # noqa: F401 (re-exported)
from .innertube import fetch_video_captions
from .models import CaptionTrack, TranscriptSegment, VideoCaptions  # noqa: F401
from .parser import parse_timedtext

# Metadata is cached briefly so switching language/format on the same video
# doesn't re-scrape the watch page. Kept short because the signed caption
# URLs inside expire.
_CACHE_TTL_SECONDS = 600
_cache: dict[str, tuple[float, VideoCaptions]] = {}
_cache_lock = threading.Lock()

_session: requests.Session | None = None
_session_lock = threading.Lock()

_BLOCK_BACKOFF_BASE_SECONDS = 1.0

# Indirection so tests can stub out the backoff delay.
_sleep = time.sleep

_T = TypeVar("_T")


def _get_session() -> requests.Session:
    """Shared session: keeps connections and the EU consent cookie alive."""
    global _session
    with _session_lock:
        if _session is None:
            _session = build_session()
        return _session


def _reset_session() -> None:
    """Drop the shared session so the next request starts from a clean slate."""
    global _session
    with _session_lock:
        _session = None


def _block_retries() -> int:
    raw = os.environ.get("YT_BLOCK_RETRIES")
    if raw is not None:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    proxy = proxies.from_env()
    if proxy is not None:
        return proxy.default_block_retries
    return 1


def _retry_on_block(operation: Callable[[], _T]) -> _T:
    """Run ``operation``, retrying blocked requests with a rotated session.

    A block is an IP/session-level judgement by YouTube, so retrying with the
    same cookies and fingerprint is pointless; each retry discards the shared
    session and backs off with jitter first.
    """
    retries = _block_retries()
    for attempt in range(retries + 1):
        try:
            return operation()
        except RequestBlocked:
            if attempt == retries:
                raise
            _reset_session()
            _sleep(_BLOCK_BACKOFF_BASE_SECONDS * (2**attempt) * random.uniform(0.5, 1.5))
    raise AssertionError("unreachable")


def get_captions(video_id: str, session: requests.Session | None = None) -> VideoCaptions:
    """Fetch (or serve from cache) the caption track metadata for a video."""
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(video_id)
        if cached and cached[0] > now:
            return cached[1]

    captions = _retry_on_block(
        lambda: fetch_video_captions(session or _get_session(), video_id)
    )

    with _cache_lock:
        _cache[video_id] = (now + _CACHE_TTL_SECONDS, captions)
        # Opportunistic eviction keeps the cache from growing unboundedly.
        for key in [k for k, (expiry, _) in _cache.items() if expiry <= now]:
            del _cache[key]
    return captions


def fetch_segments(
    track: CaptionTrack,
    video_id: str,
    translate_to: str | None = None,
    session: requests.Session | None = None,
) -> list[TranscriptSegment]:
    """Download and parse the transcript for a caption track."""
    if track.requires_po_token:
        raise PoTokenRequired(video_id)

    url = track.base_url
    if translate_to:
        url += f"&tlang={translate_to}"

    response = _retry_on_block(
        lambda: checked_get(session or _get_session(), url, video_id)
    )
    return parse_timedtext(response.text, video_id)
