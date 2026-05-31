#!/bin/bash
# Mass Video Text Editor — macOS launcher.
# Double-click this file in Finder (or run it in Terminal) to start the app.
# On first run it creates a local Python environment and installs dependencies.

set -e
cd "$(dirname "$0")"

# --- Find a Python 3 interpreter -------------------------------------------
PYTHON=""
for candidate in python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    echo "Python 3 was not found. Install it from https://www.python.org/downloads/ and try again."
    read -r -p "Press Enter to close."
    exit 1
fi

# --- Check for FFmpeg -------------------------------------------------------
if ! command -v ffmpeg >/dev/null 2>&1 && [ ! -x /opt/homebrew/bin/ffmpeg ] && [ ! -x /usr/local/bin/ffmpeg ]; then
    echo "FFmpeg was not found."
    echo "Install it with Homebrew:   brew install ffmpeg"
    echo "(Install Homebrew first from https://brew.sh if you don't have it.)"
    read -r -p "Press Enter to close."
    exit 1
fi

# --- Create / reuse the virtual environment --------------------------------
if [ ! -d ".venv" ]; then
    echo "Setting up for first use (this happens only once)…"
    "$PYTHON" -m venv .venv
    ./.venv/bin/pip install --upgrade pip >/dev/null
    ./.venv/bin/pip install -r requirements.txt
fi

# --- Launch -----------------------------------------------------------------
exec ./.venv/bin/python -m mass_video_editor
