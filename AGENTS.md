# AGENTS.md

## Project overview

`yt-transcript-generator` is a single FastAPI service (Python) that fetches
YouTube transcripts and serves a small static single-page frontend. There is one
runnable service; there is no separate frontend build step.

- App code: `app/` (`main.py` = FastAPI routes, `transcript.py` = core logic, `static/` = UI).
- Tests: `tests/` (offline; the YouTube API is mocked/monkeypatched).

## Cursor Cloud specific instructions

- Dependencies live in `requirements.txt` (runtime) and `requirements-dev.txt`
  (adds `pytest`, `httpx`, `ruff`). The update script installs `requirements-dev.txt`
  into `.venv`. Always activate it first: `source .venv/bin/activate`.
- Standard commands (see `README.md`): lint `ruff check .`, test `pytest`,
  run dev server `./run.sh` (uvicorn `--reload` on port 8000, override with `PORT`).
- The unit tests are network-free by design. However, the live `/api/transcript`
  endpoint and the web UI call YouTube directly — they need outbound internet.
  YouTube frequently rate-limits or blocks datacenter IPs, so a live fetch that
  works today may intermittently return a 422 ("Could not retrieve a transcript")
  even though the code is correct. Verify the code path with the mocked tests and,
  when possible, a live fetch; do not assume a live-fetch failure means broken code.
- `./run.sh` runs uvicorn with `--reload`; it hot-reloads on `app/` source
  changes, but newly installed dependencies require restarting the server.
