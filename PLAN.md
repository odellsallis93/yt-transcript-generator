# Plan: Replace `youtube-transcript-api` with a from-scratch transcript fetcher

> **Status: implemented.** The `transcripts/` package and `tests/` suite follow this plan; minor deviations are noted in the PR description.

## Goal

Remove the `youtube-transcript-api` dependency and implement transcript retrieval ourselves, inside this repository, as a self-contained module (`transcripts/`). The Flask API surface (`GET /api/transcript?url=...&lang=...`) and the JSON response shape stay exactly the same, so the frontend needs no changes.

**Non-goals:** speech-to-text (we only fetch caption tracks YouTube already has), downloading video/audio, bypassing age restrictions or bot checks that require authentication.

## Background: how YouTube transcripts actually work

There is no public, unauthenticated REST API for captions (the official Data API `captions.download` endpoint requires OAuth from the video owner). Every scraper-style tool works by imitating what the YouTube player itself does:

1. **Watch page** — `GET https://www.youtube.com/watch?v=<id>` returns HTML that embeds a JS config object containing `"INNERTUBE_API_KEY":"..."`. This key is public (it ships to every browser) but must be scraped fresh because it can rotate.
2. **InnerTube player endpoint** — `POST https://www.youtube.com/youtubei/v1/player?key=<key>` with a JSON body identifying a client (e.g. `{"context": {"client": {"clientName": "ANDROID", "clientVersion": "20.10.38"}}, "videoId": "<id>"}`). The response is the same metadata blob the player uses, including:
   - `playabilityStatus` — tells us if the video is OK, unavailable, age-restricted, or if YouTube suspects a bot.
   - `captions.playerCaptionsTracklistRenderer.captionTracks[]` — one entry per caption track, each with a signed `baseUrl`, `languageCode`, human-readable `name`, `kind` (`"asr"` = auto-generated), and `isTranslatable`.
   - `captions.playerCaptionsTracklistRenderer.translationLanguages[]` — languages the track can be machine-translated into.
   - The ANDROID client context is used deliberately: it is subject to fewer anti-bot checks than the WEB client and does not require the signature-deciphering that some WEB responses need.
3. **Timedtext endpoint** — `GET <baseUrl>` (host `https://www.youtube.com/api/timedtext?...`) returns the actual transcript as XML: `<transcript><text start="12.3" dur="4.1">Hello</text>...</transcript>`. The `baseUrl` contains an expiring signature, so it must be used as-is, not reconstructed. Appending `&tlang=<code>` returns a machine-translated version.

## Module layout

```
transcripts/
  __init__.py       # public API: fetch_transcript_list(video_id) -> TranscriptList
  client.py         # HTTP session setup, consent-cookie handling, retries
  innertube.py      # watch-page scrape, API-key extraction, /player call
  models.py         # dataclasses: CaptionTrack, TranscriptSegment, TranscriptList
  parser.py         # timedtext XML -> list[TranscriptSegment]
  errors.py         # exception taxonomy (see below)
tests/
  fixtures/         # recorded HTML/JSON/XML responses
  test_innertube.py
  test_parser.py
  test_api.py       # Flask endpoint tests with mocked HTTP layer
```

## Phase 1 — HTTP client layer (`client.py`)

- A `requests.Session` factory with:
  - `Accept-Language: en-US` header (keeps YouTube's error strings and language names deterministic for our error detection).
  - A stable browser-like `User-Agent`.
  - `urllib3.Retry` for transient 5xx errors (2 retries, exponential backoff); **no** retry on 429.
- **EU consent handling:** if the watch page HTML contains `action="https://consent.youtube.com/s"`, extract the `name="v" value="..."` token from the form and set cookie `CONSENT=YES+<token>` on domain `.youtube.com`, then refetch once. If the consent page comes back again, fail with `ConsentCookieFailed`.
- **Block detection:** HTTP 429 → `IpBlocked`; a `class="g-recaptcha"` marker in HTML → `IpBlocked`; other non-2xx → `YouTubeRequestFailed` carrying the status code.
- Optional proxy support: read `HTTPS_PROXY`/`HTTP_PROXY` env vars into the session so users on blocked data-center IPs can route through a residential proxy without code changes.

## Phase 2 — Metadata retrieval (`innertube.py`)

1. `GET https://www.youtube.com/watch?v={video_id}`, run consent handling, then extract the key with regex `"INNERTUBE_API_KEY":\s*"([a-zA-Z0-9_-]+)"`. Missing key + no captcha marker → `YouTubeDataUnparsable` (signals YouTube changed their page format and our scraper needs updating).
2. `POST https://www.youtube.com/youtubei/v1/player?key={key}` with the ANDROID client context and `videoId`. The client version string lives in one constant so it can be bumped when YouTube deprecates it.
3. **Interpret `playabilityStatus`:**
   - `OK` → proceed.
   - `LOGIN_REQUIRED` + reason "Sign in to confirm you're not a bot" → `RequestBlocked`.
   - `LOGIN_REQUIRED` + age-related reason → `AgeRestricted`.
   - `ERROR` + "This video is unavailable" → `VideoUnavailable`.
   - Anything else → `VideoUnplayable` with the reason and subreasons extracted from `errorScreen` for display.
4. **Extract caption tracks:** read `captions.playerCaptionsTracklistRenderer`. If the key is absent or has no `captionTracks`, raise `TranscriptsDisabled`. For each track build a `CaptionTrack` dataclass:
   - `base_url` (strip a trailing `&fmt=srv3` if present so we always get the plain XML format),
   - `language_code`, `language_name` (from `name.runs[0].text`),
   - `is_generated` (`kind == "asr"`),
   - `translation_languages` (only if `isTranslatable`).
   - If `base_url` contains `&exp=xpe`, mark the track as requiring a PO token (proof-of-origin, an attestation we cannot generate server-side) and raise `PoTokenRequired` on fetch, with a clear message.

## Phase 3 — Transcript fetch and parsing (`parser.py`)

1. `GET base_url` (append `&tlang=<code>` when a translation was requested for a track that doesn't natively exist).
2. Parse the XML with `defusedxml.ElementTree` (never stdlib `ElementTree` directly — the input is remote attacker-influenceable content, and defusedxml guards against entity-expansion attacks). Keep `defusedxml` as our only third-party parsing dependency besides `requests`; it is small and security-relevant.
3. For each `<text start="..." dur="...">` element:
   - Skip empty nodes.
   - `html.unescape()` the text (timedtext double-escapes entities like `&amp;#39;`).
   - Strip residual inline HTML tags (`<i>`, `<b>`, timing spans) with a `<[^>]*>` regex.
   - Emit `TranscriptSegment(text, start: float, duration: float)` (default `dur` to `0.0` when missing, which happens on the last segment of some tracks).
4. Track selection logic (moves out of `app.py` into `models.py`): explicit `lang` param wins; otherwise prefer manually created tracks over auto-generated ones; fall back to the first available track. If a requested language exists neither natively nor via translation → `NoTranscriptFound` listing what *is* available.

## Phase 4 — Error taxonomy (`errors.py`)

A single base class `TranscriptRetrievalError(video_id, message)` so `app.py` can map everything in one `except` block, with subclasses and the HTTP status the API returns for each:

| Exception | Meaning | API status |
|---|---|---|
| `InvalidVideoId` | URL didn't contain a video ID | 400 |
| `TranscriptsDisabled` | Video has no caption tracks | 404 |
| `NoTranscriptFound` | Requested language not available | 404 |
| `VideoUnavailable` / `VideoUnplayable` | Deleted, private, region-locked | 404 |
| `AgeRestricted` | Requires sign-in to view | 403 |
| `RequestBlocked` / `IpBlocked` | Bot detection or 429 / captcha | 502 |
| `PoTokenRequired` | Track requires proof-of-origin token | 502 |
| `ConsentCookieFailed`, `YouTubeDataUnparsable`, `YouTubeRequestFailed` | Scraper broken or upstream failure | 502 |

`app.py` keeps returning `{"error": "<human-readable message>"}` exactly as today.

## Phase 5 — Flask integration

- Replace the `youtube_transcript_api` import in `app.py` with `from transcripts import fetch_transcript_list` and the new error classes. The endpoint logic (language preference, `availableLanguages` list, response shape) is otherwise unchanged.
- Add a small in-process TTL cache (dict of `video_id -> (expiry, result)`, ~10 minutes) for the InnerTube metadata step, so re-fetching the same video in a different language or format doesn't re-scrape the watch page. Note the signed `baseUrl`s themselves expire, so the TTL must stay short.
- Update `requirements.txt`: drop `youtube-transcript-api`, add `requests` and `defusedxml` (both were previously transitive dependencies).

## Phase 6 — Testing strategy

Live YouTube calls are blocked from data-center IPs (confirmed on this VM), so tests must not depend on the network:

1. **Recorded fixtures**: check in sanitized copies of (a) a watch-page HTML snippet containing an `INNERTUBE_API_KEY`, (b) a consent-wall HTML page, (c) a full `/player` JSON response with multiple caption tracks and translation languages, (d) `/player` responses for each `playabilityStatus` failure mode, (e) a timedtext XML document including entities, inline tags, and a missing `dur` attribute.
2. **Unit tests** against those fixtures: key extraction, consent-cookie flow, playability mapping, track building (asr vs manual, `&fmt=srv3` stripping, `&exp=xpe` detection), XML parsing edge cases, and track-selection preference order.
3. **Endpoint tests**: Flask test client with the HTTP session mocked at the `requests` boundary, asserting the JSON contract and each error → status-code mapping.
4. **Optional live smoke test** behind an env flag (`LIVE_YT_TESTS=1`) for use on residential networks, never in CI.

## Risks and mitigations

- **YouTube changes break the scraper** (page format, InnerTube schema, client version deprecation). Mitigation: all magic strings (regexes, client name/version, URL templates) in one constants module; `YouTubeDataUnparsable` makes breakage loud and diagnosable rather than silently returning empty transcripts.
- **Bot blocking on server IPs** is inherent to the approach — the same limitation the library had. Mitigation: proxy env-var support (Phase 1) and the explicit user-facing error message we already ship.
- **PO-token-gated tracks** are appearing on more videos. Generating PO tokens server-side is out of scope (it requires running YouTube's attestation JS); we detect and report the condition clearly instead.
- **ToS consideration:** this fetches only publicly served caption data using unauthenticated endpoints the player itself uses, same as the library did, but users deploying this publicly should be aware it is not an officially supported API.

## Suggested implementation order

1. `errors.py` + `models.py` (pure data, no I/O) with unit tests.
2. `parser.py` with fixture tests.
3. `client.py` + `innertube.py` with fixture tests.
4. Wire into `app.py`, update `requirements.txt`, run the existing endpoint tests.
5. Live smoke test from a non-blocked network, then remove the `youtube-transcript-api` dependency.
