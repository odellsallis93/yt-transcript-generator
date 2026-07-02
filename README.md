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

## How it works

The Flask backend (`app.py`) exposes a single endpoint, `GET /api/transcript?url=<youtube-url>[&lang=<code>]`. Transcript retrieval is implemented from scratch in the `transcripts/` package (no third-party YouTube libraries) by imitating what the YouTube player does:

1. Scrape the watch page for the public `INNERTUBE_API_KEY`, handling the EU consent wall via a `CONSENT` cookie when needed (`transcripts/innertube.py`).
2. Call the InnerTube `/youtubei/v1/player` endpoint as the ANDROID client to get the caption track list and playability status.
3. Fetch the chosen track's signed timedtext URL and parse the XML into time-coded segments (`transcripts/parser.py`), with optional machine translation via `&tlang=`.

Track metadata is cached in-process for 10 minutes so switching languages doesn't re-scrape the page. The design is documented in detail in [PLAN.md](PLAN.md). The frontend (`static/`) is dependency-free vanilla JavaScript that renders the transcript and builds all export formats client-side.

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest tests/
```

The suite runs entirely offline against recorded fixtures. An optional live smoke test exists behind an env flag (`LIVE_YT_TESTS=1 python -m pytest tests/test_live.py`) for use on networks YouTube doesn't block.

> Note: transcripts are only available for videos that have captions (manual or auto-generated). YouTube may rate-limit or block requests from data-center IP ranges; if that happens, run the app from a residential network.
