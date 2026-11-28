"""Local evidence retrieval from an active ScreenSense recording."""

import json
import subprocess
from pathlib import Path

from src.ocr_engine import _tesseract_binary


class LiveEvidenceError(RuntimeError):
    pass


def get_live_evidence(coordinator, hwnd):
    """Return latest committed screenshot and locally extracted OCR."""

    with coordinator._lock:
        recorder = coordinator._recorders.get(hwnd)

    if recorder is None:
        raise LiveEvidenceError("No active recorder for this window.")

    if recorder.stop_event.is_set() or recorder.pause_event.is_set():
        raise LiveEvidenceError("Recording is stopped or paused.")

    if not recorder._still_authorized():
        raise LiveEvidenceError("Window authorization is no longer valid.")

    session_dir = recorder.session_dir
    if session_dir is None:
        raise LiveEvidenceError("Recording has not started capturing frames.")

    session_dir = Path(session_dir).resolve()
    metadata_path = session_dir / "metadata.json"

    try:
        with metadata_path.open(encoding="utf-8") as stream:
            metadata = json.load(stream)
    except (OSError, ValueError) as exc:
        raise LiveEvidenceError("Recording metadata is not ready.") from exc

    if metadata.get("status") != "recording":
        raise LiveEvidenceError("Recording is not active.")

    frames = metadata.get("frames", [])
    if not frames:
        raise LiveEvidenceError(
            "No frames captured yet. Keep the approved window visible."
        )

    latest = frames[-1]
    relative = latest.get("file")

    if not isinstance(relative, str):
        raise LiveEvidenceError("Invalid frame metadata.")

    relative_path = Path(relative)

    if (
        relative_path.is_absolute()
        or len(relative_path.parts) != 2
        or relative_path.parts[0] != "frames"
        or relative_path.suffix.lower() != ".png"
    ):
        raise LiveEvidenceError("Unsafe frame path.")

    frames_root = (session_dir / "frames").resolve()
    screenshot_path = (session_dir / relative_path).resolve()

    if (
        not screenshot_path.is_relative_to(frames_root)
        or not screenshot_path.is_file()
    ):
        raise LiveEvidenceError("Captured frame is unavailable.")

    if not recorder._still_authorized():
        raise LiveEvidenceError("Window authorization changed.")

    executable = _tesseract_binary()

    try:
        result = subprocess.run(
            [
                executable,
                str(screenshot_path),
                "stdout",
                "-l",
                "eng",
                "--psm",
                "3",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=35,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise LiveEvidenceError("Live OCR timed out.") from exc

    if result.returncode != 0:
        raise LiveEvidenceError("Live OCR failed.")

    if not recorder._still_authorized():
        raise LiveEvidenceError("Window authorization changed during OCR.")

    return {
        "screenshot_path": str(screenshot_path),
        "ocr_text": result.stdout.strip(),
        "captured_at": str(latest.get("captured_at", "")),
    }