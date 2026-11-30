"""Fallback backend (Linux and others).

Live window capture is not available here, but the offline pipeline
(keyframes, OCR, retrieval, evaluation, AI analysis of saved sessions) works.
"""

import os

PLATFORM_NAME = "unsupported"
UI_FONT_FAMILY = "Sans Serif"

_MESSAGE = "Live window capture is supported on Windows and macOS only."


def discover_windows():
    return []


def validate_window_identity(hwnd, expected_pid):
    return False


def get_process_creation_time(pid):
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as stream:
            fields = stream.read().rsplit(")", 1)[1].split()
        return int(fields[19])  # starttime in clock ticks since boot
    except (OSError, IndexError, ValueError):
        return None


def get_process_executable(pid):
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None


def capture_supported():
    return False, _MESSAGE


def default_capture_factory():
    raise RuntimeError(_MESSAGE)
