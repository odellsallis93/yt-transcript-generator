"""Caption metadata retrieval via YouTube's InnerTube player endpoint.

Primary pipeline: POST /youtubei/v1/player directly — mobile InnerTube
clients need no API key — trying a chain of client identities, because
YouTube's bot-blocking often applies per-client rather than per-IP. This
avoids the watch-page HTML fetch entirely, which is the most aggressively
bot-checked request in the old pipeline.

Last resort: the legacy watch-page scrape (INNERTUBE_API_KEY extraction plus
EU consent-wall handling) followed by a keyed player call.

All YouTube-specific magic strings live at the top of this module so that
format drift is a one-place fix.
"""

import re

import requests

from .client import checked_get, checked_post
from .errors import (
    AgeRestricted,
    ConsentCookieFailed,
    IpBlocked,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeDataUnparsable,
    YouTubeRequestFailed,
)
from .models import CaptionTrack, TranslationLanguage, VideoCaptions

WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
PLAYER_URL = "https://www.youtube.com/youtubei/v1/player"
PLAYER_URL_KEYED = PLAYER_URL + "?key={api_key}"

# Client identities to try, in order. Mobile clients face fewer anti-bot
# checks than WEB, need no API key, and their player responses need no
# signature deciphering. Each entry pairs an InnerTube client context with
# the User-Agent that client would really send; a mismatched UA is itself a
# bot signal. Bump versions if YouTube deprecates one (symptom:
# VideoUnplayable with an "update" message).
INNERTUBE_CLIENTS = (
    {
        "client": {
            "clientName": "ANDROID",
            "clientVersion": "20.10.38",
            "androidSdkVersion": 30,
            "osName": "Android",
            "osVersion": "11",
        },
        "user_agent": "com.google.android.youtube/20.10.38 (Linux; U; Android 11) gzip",
    },
    {
        "client": {
            "clientName": "IOS",
            "clientVersion": "20.10.4",
            "deviceMake": "Apple",
            "deviceModel": "iPhone16,2",
            "osName": "iPhone",
            "osVersion": "18.1.0.22B83",
        },
        "user_agent": (
            "com.google.ios.youtube/20.10.4 (iPhone16,2; U; CPU iOS 18_1_0 like Mac OS X;)"
        ),
    },
    {
        "client": {
            "clientName": "ANDROID_VR",
            "clientVersion": "1.71.26",
            "deviceMake": "Oculus",
            "deviceModel": "Quest 3",
            "androidSdkVersion": 32,
            "osName": "Android",
            "osVersion": "12L",
        },
        "user_agent": (
            "com.google.android.apps.youtube.vr.oculus/1.71.26 "
            "(Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip"
        ),
    },
)

# Context for the keyed player call made by the watch-page fallback.
FALLBACK_CONTEXT = {"client": {"clientName": "ANDROID", "clientVersion": "20.10.38"}}

_API_KEY_RE = re.compile(r'"INNERTUBE_API_KEY"\s*:\s*"([A-Za-z0-9_-]+)"')
_CONSENT_FORM_MARKER = 'action="https://consent.youtube.com/s"'
_CONSENT_VALUE_RE = re.compile(r'name="v" value="(.*?)"')
_CAPTCHA_MARKER = 'class="g-recaptcha"'

# Substring matching is intentionally loose here: YouTube tweaks these
# sentences (including apostrophe characters) from time to time.
_BOT_REASON_FRAGMENT = "not a bot"
_AGE_REASON_FRAGMENT = "inappropriate"
_UNAVAILABLE_REASON_FRAGMENT = "unavailable"


def fetch_video_captions(session: requests.Session, video_id: str) -> VideoCaptions:
    """Fetch the list of caption tracks for a video. Raises TranscriptError.

    Blocked-type failures (bot detection, 429, transient HTTP errors) move on
    to the next client in the chain; definitive answers (captions found,
    video unavailable, age-restricted, captions disabled, ...) are returned
    or raised immediately.
    """
    last_block: RequestBlocked | YouTubeRequestFailed | None = None

    for client in INNERTUBE_CLIENTS:
        try:
            player = _call_player_api(
                session,
                video_id,
                PLAYER_URL,
                {"client": client["client"]},
                user_agent=client["user_agent"],
            )
            _check_playability(player.get("playabilityStatus") or {}, video_id)
            return _build_captions(player, video_id)
        except (RequestBlocked, YouTubeRequestFailed) as exc:
            last_block = exc

    try:
        return _fetch_captions_via_watch_page(session, video_id)
    except (RequestBlocked, YouTubeRequestFailed, YouTubeDataUnparsable, ConsentCookieFailed) as exc:
        # If any step saw explicit bot-blocking, report that: it is the
        # actionable diagnosis and what triggers retries/backup upstream.
        if not isinstance(exc, RequestBlocked) and isinstance(last_block, RequestBlocked):
            raise last_block from None
        raise


def _fetch_captions_via_watch_page(
    session: requests.Session, video_id: str
) -> VideoCaptions:
    """Legacy pipeline: watch page -> INNERTUBE_API_KEY -> keyed player call."""
    html = _fetch_watch_page(session, video_id)
    api_key = _extract_api_key(html, video_id)
    player = _call_player_api(
        session, video_id, PLAYER_URL_KEYED.format(api_key=api_key), FALLBACK_CONTEXT
    )
    _check_playability(player.get("playabilityStatus") or {}, video_id)
    return _build_captions(player, video_id)


def _fetch_watch_page(session: requests.Session, video_id: str) -> str:
    """GET the watch page, transparently clicking through the EU consent wall."""
    url = WATCH_URL.format(video_id=video_id)
    html = checked_get(session, url, video_id).text
    if _CONSENT_FORM_MARKER not in html:
        return html

    match = _CONSENT_VALUE_RE.search(html)
    if match is None:
        raise ConsentCookieFailed(video_id)
    session.cookies.set("CONSENT", "YES+" + match.group(1), domain=".youtube.com")

    html = checked_get(session, url, video_id).text
    if _CONSENT_FORM_MARKER in html:
        raise ConsentCookieFailed(video_id)
    return html


def _extract_api_key(html: str, video_id: str) -> str:
    match = _API_KEY_RE.search(html)
    if match:
        return match.group(1)
    if _CAPTCHA_MARKER in html:
        raise IpBlocked(video_id)
    raise YouTubeDataUnparsable(video_id, "INNERTUBE_API_KEY not found in watch page")


def _call_player_api(
    session: requests.Session,
    video_id: str,
    url: str,
    context: dict,
    user_agent: str | None = None,
) -> dict:
    headers = {"User-Agent": user_agent} if user_agent else None
    response = checked_post(
        session,
        url,
        {"context": context, "videoId": video_id},
        video_id,
        headers=headers,
    )
    try:
        return response.json()
    except ValueError:
        raise YouTubeDataUnparsable(video_id, "player response is not valid JSON")


def _check_playability(status: dict, video_id: str) -> None:
    state = status.get("status", "OK")
    if state == "OK":
        return

    reason = status.get("reason", "") or ""
    reason_lower = reason.lower()

    if state == "LOGIN_REQUIRED":
        if _BOT_REASON_FRAGMENT in reason_lower:
            raise RequestBlocked(video_id)
        if _AGE_REASON_FRAGMENT in reason_lower:
            raise AgeRestricted(video_id)
    if state == "ERROR" and _UNAVAILABLE_REASON_FRAGMENT in reason_lower:
        raise VideoUnavailable(video_id)

    details = [
        run.get("text", "")
        for run in status.get("errorScreen", {})
        .get("playerErrorMessageRenderer", {})
        .get("subreason", {})
        .get("runs", [])
    ]
    raise VideoUnplayable(video_id, reason or None, details)


def _build_captions(player: dict, video_id: str) -> VideoCaptions:
    renderer = (player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}
    raw_tracks = renderer.get("captionTracks")
    if not raw_tracks:
        raise TranscriptsDisabled(video_id)

    translation_languages = tuple(
        TranslationLanguage(code=lang["languageCode"], name=_render_text(lang["languageName"]))
        for lang in renderer.get("translationLanguages", [])
    )

    tracks = []
    for raw in raw_tracks:
        base_url = raw.get("baseUrl")
        language_code = raw.get("languageCode")
        if not base_url or not language_code:
            continue
        tracks.append(
            CaptionTrack(
                # srv3 is YouTube's rich format; stripping the param yields the
                # simpler srv1 XML that our parser consumes.
                base_url=base_url.replace("&fmt=srv3", ""),
                language_code=language_code,
                language_name=_render_text(raw.get("name")) or language_code,
                is_generated=raw.get("kind") == "asr",
                translation_languages=(
                    translation_languages if raw.get("isTranslatable") else ()
                ),
            )
        )

    if not tracks:
        raise TranscriptsDisabled(video_id)
    return VideoCaptions(video_id=video_id, tracks=tuple(tracks))


def _render_text(node: dict | None) -> str:
    """Render an InnerTube text node, which is either {"simpleText": ...} or
    {"runs": [{"text": ...}, ...]} depending on the client."""
    if not node:
        return ""
    if "simpleText" in node:
        return node["simpleText"]
    return "".join(run.get("text", "") for run in node.get("runs", []))
