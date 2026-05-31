#!/bin/bash
# Mass Video Text Editor — Linux/generic launcher.
# Creates a local Python environment on first run, then starts the app.

set -e
cd "$(dirname "$0")"

PYTHON=""
for candidate in python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    echo "Python 3 was not found. Please install Python 3.10+ and try again."
    exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "FFmpeg was not found. Install it (e.g. 'sudo apt install ffmpeg') and try again."
    exit 1
fi

if [ ! -d ".venv" ]; then
    echo "Setting up for first use (this happens only once)…"
    "$PYTHON" -m venv .venv
    ./.venv/bin/pip install --upgrade pip >/dev/null
    ./.venv/bin/pip install -r requirements.txt
fi

exec ./.venv/bin/python -m mass_video_editor
