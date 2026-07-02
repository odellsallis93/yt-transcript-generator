# AGENTS.md

## Project overview

**YouTube Transcript Exporter** is a single **Flask** service (`app.py`) that fetches
time-coded YouTube transcripts and serves a dependency-free vanilla-JS frontend
(`static/`). Transcript retrieval is implemented from scratch in the `transcripts/`
package (watch-page scrape → InnerTube `/player` → timedtext XML); see `PLAN.md`.
There is one runnable service and no frontend build step.

## Cursor Cloud specific instructions

Standard setup/run/test commands live in `README.md`; the notes below are the
non-obvious, durable ones for this environment.

- Dependencies: `requirements.txt` (flask, requests, defusedxml) and
  `requirements-dev.txt` (adds pytest). They are installed into `.venv` by the
  startup update script — always `source .venv/bin/activate` first.
- Run the dev server with `python app.py --dev` (Flask debug + auto-reload on
  `app.py`/`static/` changes). Default bind is `0.0.0.0:5000`; override with
  `--host`/`--port`. Never expose `--dev` publicly (the debugger allows RCE).
- Tests: `python -m pytest tests/` run **entirely offline** against recorded
  fixtures in `tests/fixtures/`. CI (`.github/workflows/tests.yml`) only runs
  pytest — there is no linter configured for this repo.
- `tests/test_live.py` is skipped unless `LIVE_YT_TESTS=1`; it hits YouTube for
  real and needs a non-blocked (ideally residential) network.
- The from-scratch fetcher imitates the YouTube player, so the live
  `/api/transcript` endpoint and the UI depend on outbound access to YouTube.
  YouTube frequently rate-limits/blocks data-center IPs, which surfaces as HTTP
  5xx errors ("blocked"/"could not retrieve") even when the code is correct — the
  offline pytest suite is the source of truth for code correctness. Live fetches
  did succeed from this VM during setup, but treat live-fetch failures as
  environment/network issues, not necessarily code bugs. A residential proxy can
  be supplied via the `HTTPS_PROXY`/`HTTP_PROXY` env vars.
- Block resilience (see README "Handling YouTube blocks"): `YT_BLOCK_RETRIES`
  controls blocked-request retries with session rotation (default 10 with a
  rotating proxy, else 1); `WEBSHARE_PROXY_USERNAME`/`WEBSHARE_PROXY_PASSWORD`
  or `YT_PROXY_URL` (+`YT_PROXY_ROTATING=1`) configure first-class proxies
  (`transcripts/proxies.py`); `APIFY_API_TOKEN` enables the Apify backup
  transcript service (`transcripts/apify.py`), with optional
  `APIFY_ACTOR`/`APIFY_TIMEOUT_SECONDS` overrides.
