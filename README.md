# yt-transcript-generator

A small [FastAPI](https://fastapi.tiangolo.com/) web app that fetches transcripts
for YouTube videos. Paste a YouTube URL (or an 11 character video id) and get the
timed transcript back, with options to copy or download the plain text.

It is powered by
[`youtube-transcript-api`](https://pypi.org/project/youtube-transcript-api/) and
serves a lightweight single page frontend (no build step required).

## Features

- Accepts full YouTube URLs (`watch`, `youtu.be`, `embed`, `shorts`, `live`) or a raw video id.
- Preferred-language selection with graceful fallback to any available transcript.
- JSON API plus a minimal web UI (copy / download transcript text).

## Requirements

- Python 3.10+ (developed on 3.12)

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt   # or requirements.txt for runtime only
```

## Run (development)

```bash
./run.sh            # uvicorn with --reload on http://localhost:8000
# or:
uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000.

## API

- `GET /api/health` &rarr; `{ "status": "ok", "version": "..." }`
- `GET /api/transcript?video=<url-or-id>&lang=en,es` &rarr; transcript JSON

Example:

```bash
curl "http://localhost:8000/api/transcript?video=dQw4w9WgXcQ"
```

## Lint & test

```bash
ruff check .
pytest
```

The test suite mocks the YouTube API, so it runs offline. Live transcript
fetching (the UI and the `/api/transcript` endpoint against a real video)
requires outbound internet access to YouTube.
