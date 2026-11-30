"""Real end-to-end check of ScreenSense on this machine (Windows or macOS).

Run from the project root:
    python -m scripts.end_to_end_check [--output DIR]

It opens a small ScreenSense-owned window, so no other application is captured
(on macOS this also works before Screen Recording permission is granted).
The window replays the StudentAnalytics demo: first the buggy config.py, then
the real traceback produced by running main.py. The check then uses the same
code path as the app's "find the earlier mistake" action:

    approve window -> MultiWindowCoordinator recording -> live OCR evidence
    -> causal retrieval across frames (our on-device Qwen3-VL-2B when installed,
    else the first-version rules) -> offline processing (keyframes,
    temporal events, OCR index, SQLite memory) -> highlighted evidence PNG.

Exit code 0 means the earlier configuration frame was ranked first.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "src" / "Testing_application" / "StudentAnalytics"


def demo_texts():
    """Return (buggy config text, terminal text with the real traceback)."""

    work = Path(tempfile.mkdtemp(prefix="screensense_demo_"))
    try:
        for item in DEMO.iterdir():
            if item.is_file():
                shutil.copy2(item, work / item.name)
        config = work / "config.py"
        text = config.read_text(encoding="utf-8")
        if 'DATA_FILE = "student.csv"' not in text:
            text = text.replace('"students.csv"', '"student.csv"')
            config.write_text(text, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "main.py"], cwd=work, capture_output=True,
            text=True, timeout=60,
        )
        terminal = "$ python main.py\n" + result.stdout + result.stderr
        # Show the shortened traceback a user would see in a terminal.
        for prefix in (str(work.resolve()), str(work)):   # macOS: /var -> /private/var
            terminal = terminal.replace(prefix + os.sep, "")
        return "# config.py\n" + text, terminal
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pump(app, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=None,
                        help="folder for the recording and results (default: temp)")
    args = parser.parse_args()

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QPlainTextEdit

    from src.approval_manager import ApprovalManager
    from src import vlm_locator
    from src.causal_retrieval import retrieve_across_sessions, retrieve_with_model
    from src.intelligence_pipeline import process_session
    from src.live_evidence import get_live_evidence
    from src.platform_support import PLATFORM_NAME
    from src.process_identity import get_process_creation_time
    from src.window_discovery import discover_windows, validate_approved_window
    from src.workflow.multi_window_coordinator import MultiWindowCoordinator

    output = (args.output or Path(tempfile.mkdtemp(prefix="screensense_e2e_"))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    recordings = output / "recordings"
    print(f"Platform: {PLATFORM_NAME}\nOutput:   {output}")

    config_text, terminal_text = demo_texts()
    print("Demo error:", terminal_text.strip().splitlines()[-1])

    app = QApplication.instance() or QApplication(sys.argv)
    editor = QPlainTextEdit()
    editor.setReadOnly(True)
    editor.setWindowTitle("ScreenSense end-to-end check")
    font = QFont("Menlo" if sys.platform == "darwin" else "Consolas", 16)
    editor.setFont(font)
    editor.setStyleSheet("QPlainTextEdit{background:white;color:black;padding:12px}")
    editor.resize(1000, 520)
    editor.setPlainText(config_text)
    editor.show()
    editor.raise_()
    pump(app, 1.5)

    mine = [w for w in discover_windows() if w["pid"] == os.getpid()]
    if not mine:
        print("FAIL: the test window was not discovered.")
        return 1
    window = mine[0]
    print(f"Window:   {window['title']} (id={window['hwnd']}, pid={window['pid']})")

    manager = ApprovalManager(validate_approved_window, get_process_creation_time)
    if not manager.approve(window):
        print("FAIL: window approval was rejected.")
        return 1

    coordinator = MultiWindowCoordinator(
        manager, root=recordings, interval_seconds=0.5, max_frames=60
    )
    coordinator.start([window["hwnd"]])
    try:
        pump(app, 3.0)                      # the mistake is visible on screen
        editor.setPlainText(terminal_text)  # later: the program fails
        pump(app, 3.0)

        current = get_live_evidence(coordinator, window["hwnd"])
        print("\nLive OCR of current screen (last lines):")
        for line in current["ocr_text"].splitlines()[-3:]:
            print("   ", line)

        with coordinator._lock:
            recorder = coordinator._recorders[window["hwnd"]]
        session = Path(recorder.session_dir).resolve()

        def authorized(path):
            return Path(path).resolve() == session and recorder._still_authorized()

        query = dict(sessions=[session], root=session.parent, current=current,
                     question="What earlier mistake caused this error?",
                     authorized=lambda s: authorized(s))
        method, candidates = "first-version rules", []
        if vlm_locator.available():
            started = time.monotonic()
            candidates, scanned = retrieve_with_model(**query, locator=vlm_locator.locate,
                                                      topk=vlm_locator.TOPK)
            if candidates:
                method = f"{vlm_locator.LABEL} ({time.monotonic() - started:.1f} s)"
        if not candidates:
            candidates, scanned = retrieve_across_sessions(**query)
    finally:
        coordinator.stop()
        manager.revoke_all()
        editor.close()
        pump(app, 0.3)

    summary = process_session(session, output / "screensense.db")
    print(f"\nRecorded frames: {summary['frames']} | keyframes: {summary['keyframes']}"
          f" | temporal events: {summary['events']} | OCR frames: {summary['ocr_frames']}")
    print(f"Causal retrieval scanned {scanned} earlier frames, {len(candidates)} candidate(s).")
    print(f"Found by: {method}")

    if not candidates:
        print("FAIL: no causal candidate was retrieved.")
        return 1

    score, captured_at, path, text, boxes = candidates[0]
    print(f"Top candidate: {Path(path).name} at {captured_at.isoformat(timespec='seconds')}"
          f" score={score:.1f}")
    for box in boxes:
        print(f"   highlighted line: {box[0]!r} at x={box[1]} y={box[2]} w={box[3]} h={box[4]}")

    import cv2

    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    for _, x, y, w, h in boxes:
        cv2.rectangle(image, (x - 6, y - 6), (x + w + 6, y + h + 6), (0, 0, 255), 4)
    highlight = output / "evidence_highlight.png"
    cv2.imwrite(str(highlight), image)
    print(f"Highlighted evidence: {highlight}")

    found = any("student.csv" in box[0] and "DATA_FILE" in box[0] for box in boxes)
    print("\nPASS" if found else "\nFAIL: top candidate does not show the DATA_FILE assignment.")
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
