#!/usr/bin/env bash
# Idempotent dependency setup for the YouTube Transcript Exporter.
# Runs after the repository is checked out; safe to run repeatedly.
set -euo pipefail

cd "$(dirname "$0")/.."

# The base image ships python3 but not the venv/ensurepip module, so install
# it once. Skipped on later runs where ensurepip is already importable.
if ! python3 -c "import ensurepip" >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq python3-venv
fi

# Create the virtualenv only if it is missing or incomplete.
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi

.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt
