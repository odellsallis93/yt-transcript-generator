"""FastAPI application for the YouTube transcript generator."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.transcript import TranscriptError, fetch_transcript

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="yt-transcript-generator",
    description="Fetch transcripts for YouTube videos.",
    version=__version__,
)


@app.get("/api/health")
def health() -> dict:
    """Simple liveness probe."""

    return {"status": "ok", "version": __version__}


@app.get("/api/transcript")
def transcript(
    video: str = Query(..., description="YouTube URL or 11 character video id."),
    lang: str | None = Query(
        None,
        description="Comma separated preferred language codes, e.g. 'en,es'.",
    ),
) -> dict:
    """Return the transcript for a YouTube video."""

    languages = [code.strip() for code in lang.split(",") if code.strip()] if lang else None

    try:
        result = fetch_transcript(video, languages=languages)
    except TranscriptError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return result.to_dict()


@app.get("/")
def index() -> FileResponse:
    """Serve the single page frontend."""

    return FileResponse(STATIC_DIR / "index.html")


# Mount static assets (css/js) under /static.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
