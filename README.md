# YouTube Transcript Exporter

A small web application for extracting the full, time-coded transcript of any YouTube video. Paste a link, view the transcript with clickable timestamps, then copy it to the clipboard or download it as `.txt`, `.srt`, `.vtt`, `.csv`, or `.json`.

## Features

- Accepts every common YouTube URL form: `watch?v=`, `youtu.be/`, `embed/`, `shorts/`, `live/`, or a bare 11-character video ID.
- Shows the transcript with timestamps that deep-link to the exact moment in the video.
- Language picker for videos with multiple caption tracks; manually created captions are preferred over auto-generated ones.
- Toggle timestamps on or off for copying plain text.
- One-click copy to clipboard and downloads in five formats (plain text, SubRip, WebVTT, CSV, JSON).

## Running locally

Requires Python 3.10+.

```bash
pip install -r requirements.txt
python app.py
```

Then open http://localhost:5000 in your browser.

### Development server

For development, run with `--dev` to get Flask's debug mode: automatic reload when Python, template, or static files change, plus the interactive debugger on errors.

```bash
python app.py --dev
```

Host and port are configurable in both modes:

```bash
python app.py --dev --host 127.0.0.1 --port 8000
```

Flask's own CLI works too: `flask --app app run --debug`.

> The debugger allows arbitrary code execution from the browser — never use `--dev` on a publicly reachable host.

## Deploying to Railway

This repository includes `railway.json`, so Railway can run the app with Gunicorn
instead of Flask's development server.

1. Create a new Railway project from this GitHub repository.
2. Railway builds with Railpack (its current default builder), installs
   `requirements.txt`, and runs the start command from `railway.json`:

```bash
gunicorn app:app --bind 0.0.0.0:${PORT:-5000}
```

3. Generate a public domain from the Railway service's Networking settings.

Railway injects the `PORT` variable at runtime and Gunicorn binds to it. The
pinned `gunicorn==26.0.0` includes the RFC 9110/9112 request-smuggling hardening,
so avoid downgrading below it.

For reliable transcript fetching from Railway, configure one of the built-in
fallbacks if YouTube blocks the Railway data-center IP:

- Preferred: set `WEBSHARE_PROXY_USERNAME` and `WEBSHARE_PROXY_PASSWORD` for a
  Webshare Residential proxy package. Optionally set `WEBSHARE_PROXY_LOCATIONS`.
- Alternative: set `YT_PROXY_URL` for another residential proxy provider, plus
  `YT_PROXY_ROTATING=1` if the proxy rotates exit IPs.
- Last-resort backup: set `APIFY_API_TOKEN` to enable the Apify transcript actor.

## How it works

The Flask backend (`app.py`) exposes a single endpoint, `GET /api/transcript?url=<youtube-url>[&lang=<code>]`. Transcript retrieval is implemented from scratch in the `transcripts/` package (no third-party YouTube libraries) by imitating what the YouTube player does:

1. Call the InnerTube `/youtubei/v1/player` endpoint directly (no API key needed) to get the caption track list and playability status, trying a chain of client identities — ANDROID, then IOS, then ANDROID_VR — because YouTube's bot-blocking often applies per-client (`transcripts/innertube.py`).
2. If every client is blocked, fall back to the legacy pipeline: scrape the watch page for the public `INNERTUBE_API_KEY` (handling the EU consent wall via a `CONSENT` cookie) and repeat the player call with the key.
3. Fetch the chosen track's signed timedtext URL and parse the XML into time-coded segments (`transcripts/parser.py`), with optional machine translation via `&tlang=`.

Track metadata is cached in-process for 10 minutes so switching languages doesn't re-scrape the page. The design is documented in detail in [PLAN.md](PLAN.md). The frontend (`static/`) is dependency-free vanilla JavaScript that renders the transcript and builds all export formats client-side.

## Handling YouTube blocks

YouTube blocks most cloud/data-center IPs, which surfaces as a "blocked as suspected automation" error. Beyond the client fallback chain, two more layers of resilience are built in:

- **Retry with a fresh session** — when a request is blocked, the shared HTTP session is discarded (new cookies, a different browser User-Agent, a new proxy exit IP if a rotating proxy is configured) and the fetch is retried after a jittered backoff. Configure with `YT_BLOCK_RETRIES` (defaults to `10` with a rotating proxy, `1` otherwise; set `0` to disable).
- **Rotating residential proxies** (`transcripts/proxies.py`) — the most reliable fix for IP bans. For [Webshare](https://www.webshare.io) rotating residential proxies (purchase a "Residential" package — not "Proxy Server" or "Static Residential"), just set `WEBSHARE_PROXY_USERNAME` and `WEBSHARE_PROXY_PASSWORD` (from the [proxy settings page](https://dashboard.webshare.io/proxy/settings)); optionally pin IP locations with `WEBSHARE_PROXY_LOCATIONS` (e.g. `us,de`). Any other provider works via `YT_PROXY_URL` (or per-scheme `YT_PROXY_HTTP_URL`/`YT_PROXY_HTTPS_URL`), with `YT_PROXY_ROTATING=1` marking it as rotating. Rotating configs disable HTTP keep-alive (a kept-alive connection would pin one exit IP) and raise the default block-retry count to 10, so each retry exits from a fresh IP. The plain `HTTPS_PROXY`/`HTTP_PROXY` env vars still work as before.
- **Apify backup service** — if YouTube still blocks the request, the backend can hand the video off to an [Apify](https://apify.com) transcript actor, which runs on infrastructure that isn't IP-banned. Enable it by setting `APIFY_API_TOKEN` (an [Apify API token](https://console.apify.com/settings/integrations)); this consumes Apify credits, so it only runs as a last resort. Optional overrides: `APIFY_ACTOR` (default `pintostudio~youtube-transcript-scraper`) and `APIFY_TIMEOUT_SECONDS` (default `120`). Responses served by the backup carry `"source": "apify"` and no language metadata (`transcripts/apify.py`).

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest tests/
```

The suite runs entirely offline against recorded fixtures. An optional live smoke test exists behind an env flag (`LIVE_YT_TESTS=1 python -m pytest tests/test_live.py`) for use on networks YouTube doesn't block.

> Note: transcripts are only available for videos that have captions (manual or auto-generated). YouTube may rate-limit or block requests from data-center IP ranges; if that happens, run the app from a residential network.
