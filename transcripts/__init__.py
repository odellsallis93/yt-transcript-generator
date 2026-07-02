"""From-scratch YouTube transcript retrieval.

Public API:

    captions = get_captions(video_id)          # caption track metadata (cached)
    track, translate_to = captions.resolve(lang_or_none)
    segments = fetch_segments(track, video_id, translate_to)

See PLAN.md for the design rationale.
"""

import threading
import time

import requests

from .client import build_session, checked_get
from .errors import PoTokenRequired, TranscriptError  # noqa: F401 (re-exported)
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


def _get_session() -> requests.Session:
    """Shared session: keeps connections and the EU consent cookie alive."""
    global _session
    with _session_lock:
        if _session is None:
            _session = build_session()
        return _session


def get_captions(video_id: str, session: requests.Session | None = None) -> VideoCaptions:
    """Fetch (or serve from cache) the caption track metadata for a video."""
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(video_id)
        if cached and cached[0] > now:
            return cached[1]

    captions = fetch_video_captions(session or _get_session(), video_id)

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

    response = checked_get(session or _get_session(), url, video_id)
    return parse_timedtext(response.text, video_id)
