"""Film a real run of the ScreenSense desktop app for the demo page (docs/app/app_run.mp4).

    .venv/bin/python -m scripts.record_app_demo [--no-ai] [--out docs/app/app_run.mp4]

What is real: the app (src/, its windows, dialogs and buttons), the recording of the editor window,
OCR, step 1 with our fine-tuned Qwen3-VL-2B in 4 bits on this computer, and step 2 with Claude
(the approved evidence is sent; needs ANTHROPIC_API_KEY in the environment or the gitignored .env).
The script only clicks the app's own buttons, with waits so a viewer can follow.

What is staged: the "editor" is a small window drawn by this script that shows the StudentAnalytics
sample (src/Testing_application/StudentAnalytics) with the planted typo, and a terminal panel with
the real traceback of `python main.py`. The app is run from a scratch copy of the repository, so it
starts with an empty recordings folder, and its window list shows only this process's windows, so
no other window on the screen appears in the video. Frames are taken with QWidget.grab(); the window
title bars, captions and mouse pointer are drawn by this script. The video plays 2x faster (--speedup),
waiting for the two models 4x faster with the real time printed, and the title cards at normal speed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "src" / "Testing_application" / "StudentAnalytics"
WORK = Path(os.environ.get("TMPDIR", "/tmp")) / "screensense_app_demo"
FPS = 10
FAST = 4


def load_env(path=ROOT / ".env"):
    """API keys from the gitignored .env (never printed)."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY") and value and name not in os.environ:
            os.environ[name] = value


def make_copy():
    copy = WORK / "app"
    if WORK.exists():
        shutil.rmtree(WORK)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "recordings", "captures", "*.db")
    shutil.copytree(ROOT / "src", copy / "src", ignore=skip)
    (copy / "benchmark").mkdir()
    for f in (ROOT / "benchmark").glob("*.py"):
        shutil.copy2(f, copy / "benchmark" / f.name)
    for name in (".tools", "ondevice_models", ".venv-vlm"):
        if (ROOT / name).exists():
            (copy / name).symlink_to(ROOT / name)
    return copy


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "app" / "app_run.mp4")
    parser.add_argument("--no-ai", action="store_true", help="stop after step 1 (nothing is sent)")
    parser.add_argument("--speedup", type=int, default=2,
                        help="play the normal parts this many times faster (model waits are always 4x)")
    args = parser.parse_args()

    from scripts.end_to_end_check import demo_texts
    config_text, terminal_text = demo_texts()          # real traceback of the buggy sample
    traceback = terminal_text.split("\n", 1)[1].rstrip()

    load_env()
    os.environ.pop("ANTHROPIC_BASE_URL", None)     # the public API, not a proxy inherited from this shell
    os.environ.setdefault("SCREENSENSE_DEBUG", "1")
    os.environ["SCREENSENSE_VLM_PYTHON"] = str(ROOT / ".venv-vlm" / "bin" / "python")
    os.environ["SCREENSENSE_VLM_MODEL"] = str(ROOT / "ondevice_models" / "qwen3vl2b_lora_mlx4")
    copy = make_copy()
    sys.path.insert(0, str(copy))
    for name in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        del sys.modules[name]

    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication

    import src.screensense_app as app_module
    from src import vlm_locator

    assert Path(vlm_locator.__file__).is_relative_to(copy), "app must run from the scratch copy"
    if not vlm_locator.available():
        raise SystemExit("On-device model not found (ondevice_models/qwen3vl2b_lora_mlx4, .venv-vlm)")

    original_discover = app_module.discover_windows
    app_module.discover_windows = lambda: [w for w in original_discover() if w["pid"] == os.getpid()]

    qapp = QApplication.instance() or QApplication(sys.argv)
    settings = QSettings("ScreenSense", "FloatingAssistant")
    saved_position = settings.value("position")

    from scripts.app_demo_film import Director, Editor, Film

    files = {p.name: p.read_text() for p in sorted(SAMPLE.iterdir()) if p.is_file()}
    files["config.py"] = config_text.split("\n", 1)[1]
    editor = Editor(files, traceback)
    dash = app_module.ScreenSense()
    film = Film(qapp.primaryScreen().availableGeometry(), args.out, FPS, FAST, args.speedup)
    director = Director(qapp, film, dash, editor, with_ai=not args.no_ai)

    def finish(code):
        film.close()
        if saved_position is None:
            settings.remove("position")
        else:
            settings.setValue("position", saved_position)
        settings.sync()
        print(director.report())
        sys.stdout.flush()
        os._exit(code)

    director.finished.connect(finish)
    QTimer.singleShot(300, director.start)
    qapp.exec()


if __name__ == "__main__":
    main()
