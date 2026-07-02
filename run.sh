#!/usr/bin/env bash
# Start the development server with auto-reload.
set -euo pipefail

cd "$(dirname "$0")"

if [ -d .venv ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

exec uvicorn app.main:app --reload --host 0.0.0.0 --port "${PORT:-8000}"
