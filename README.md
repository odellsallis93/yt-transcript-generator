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

## How it works

The Flask backend (`app.py`) exposes a single endpoint, `GET /api/transcript?url=<youtube-url>[&lang=<code>]`, which uses [`youtube-transcript-api`](https://pypi.org/project/youtube-transcript-api/) to fetch the caption track and returns the segments as JSON. The frontend (`static/`) is dependency-free vanilla JavaScript that renders the transcript and builds all export formats client-side.

> Note: transcripts are only available for videos that have captions (manual or auto-generated). YouTube may rate-limit or block requests from data-center IP ranges; if that happens, run the app from a residential network.
