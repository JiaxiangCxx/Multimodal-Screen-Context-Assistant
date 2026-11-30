#!/bin/bash
# Start ScreenSense on macOS. Double-click in Finder or run in Terminal.
# Windows users: run Launch_ScreenSense.bat instead.
cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "ScreenSense is not installed."
    echo "Please run Install_ScreenSense.command first."
    read -r -p "Press Return to close..." _
    exit 1
fi

# Finder-launched shells have a minimal PATH; make Homebrew tools (ffmpeg) visible.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
if [ -z "${SCREENSENSE_TESSERACT:-}" ] && [ -x ".tools/tesseract/bin/tesseract" ]; then
    export SCREENSENSE_TESSERACT="$PWD/.tools/tesseract/bin/tesseract"
fi

echo "Starting ScreenSense..."
if ! .venv/bin/python -m src.screensense_app; then
    echo
    echo "ScreenSense encountered an error."
    read -r -p "Press Return to close..." _
    exit 1
fi
