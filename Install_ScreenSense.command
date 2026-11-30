#!/bin/bash
# ScreenSense installer for macOS. Double-click in Finder or run in Terminal.
# Windows users: run Install_ScreenSense.bat instead.
set -u
cd "$(dirname "$0")" || exit 1

pause_and_exit() {
    echo
    read -r -p "Press Return to close..." _
    exit "$1"
}

fail() {
    echo
    echo "Installation failed: $1"
    pause_and_exit 1
}

echo "========================================"
echo "    ScreenSense Installation (macOS)"
echo "========================================"

echo
echo "[1/5] Checking Python 3.12..."
PY=""
for candidate in python3.12 /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 \
        /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PY="$(command -v "$candidate")"
        break
    fi
done
[ -n "$PY" ] || fail "Python 3.12 not found. Install it with 'brew install python@3.12' or from https://www.python.org/downloads/"
"$PY" --version

echo
echo "[2/5] Preparing virtual environment..."
if [ ! -x ".venv/bin/python" ]; then
    "$PY" -m venv .venv || fail "Virtual environment creation failed."
fi
PYTHON=".venv/bin/python"

echo
echo "[3/5] Installing dependencies (prebuilt wheels only)..."
"$PYTHON" -m pip install --upgrade pip || fail "Pip upgrade failed."
"$PYTHON" -m pip install --only-binary=:all: -r requirements-macos.txt \
    || fail "Dependency installation failed."

echo
echo "[4/5] Checking external tools..."
find_tesseract() {
    for t in "${SCREENSENSE_TESSERACT:-}" "$(command -v tesseract 2>/dev/null)" \
            ".tools/tesseract/bin/tesseract" /opt/homebrew/bin/tesseract /usr/local/bin/tesseract; do
        if [ -n "$t" ] && [ -x "$t" ]; then
            echo "$t"
            return 0
        fi
    done
    return 1
}

find_conda() {
    for c in "$(command -v conda 2>/dev/null)" "$(command -v mamba 2>/dev/null)" \
            "$HOME/miniforge3/bin/conda" "$HOME/miniconda3/bin/conda" "$HOME/anaconda3/bin/conda" \
            /opt/homebrew/Caskroom/miniforge/base/bin/conda /opt/anaconda3/bin/conda /opt/miniconda3/bin/conda; do
        if [ -n "$c" ] && [ -x "$c" ]; then
            echo "$c"
            return 0
        fi
    done
    return 1
}

MISSING=""
if TESS="$(find_tesseract)"; then
    echo "Tesseract OCR: Available ($TESS)"
else
    echo "Tesseract OCR: Not found - installing a prebuilt copy into .tools/tesseract ..."
    if CONDA="$(find_conda)"; then
        "$CONDA" create -y -q -p .tools/tesseract -c conda-forge --override-channels tesseract
    elif command -v brew >/dev/null 2>&1; then
        brew install tesseract
    fi
    if TESS="$(find_tesseract)"; then
        echo "Tesseract OCR: Available ($TESS)"
    else
        echo "Tesseract OCR: Not found. Install it with 'brew install tesseract' or conda-forge."
        MISSING="$MISSING Tesseract"
    fi
fi

if command -v ffmpeg >/dev/null 2>&1 || [ -x /opt/homebrew/bin/ffmpeg ] || [ -x /usr/local/bin/ffmpeg ]; then
    echo "FFmpeg: Available"
else
    echo "FFmpeg: Not found (optional, only needed to export recordings as MP4)."
fi

echo
echo "[5/5] Validating dependencies..."
"$PYTHON" -m pip check || fail "Dependency validation failed."
"$PYTHON" -c "import src.platform_support as p; print('Platform backend:', p.PLATFORM_NAME)" \
    || fail "ScreenSense could not load its macOS backend."

echo
if [ -n "$MISSING" ]; then
    echo "Python setup completed. Missing external tools:$MISSING"
    pause_and_exit 1
fi

echo "========================================"
echo "ScreenSense installation successful!"
echo "========================================"
echo
echo "Before recording other apps, allow screen capture once:"
echo "  System Settings > Privacy & Security > Screen Recording"
echo "  -> enable Terminal (or the app you launch ScreenSense from), then reopen it."
echo
echo "Double-click Launch_ScreenSense.command to start ScreenSense."
pause_and_exit 0
