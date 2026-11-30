"""Run Tesseract once for every benchmark frame and cache the result.

Line boxes use the same Tesseract call and line grouping as ScreenSense's
causal retrieval (``src.causal_retrieval.ocr_boxes``: --psm 11 TSV). The
error frame is also read like the live assistant does (``--psm 3`` text), which
is the query every method receives.

    python -m benchmark.ocr_cache --data benchmark_data --workers 40
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess

# One Tesseract thread per worker process; parallelism comes from the pool.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from multiprocessing import Pool
from pathlib import Path

from src.causal_retrieval import ocr_boxes
from src.ocr_engine import _tesseract_binary


def live_text(path):
    result = subprocess.run([_tesseract_binary(), str(path), "stdout", "-l", "eng", "--psm", "3"],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=60, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def process(session):
    session = Path(session)
    target = session / "ocr_cache.json"
    if target.is_file():
        return session.name, "cached"
    label = json.loads((session / "bench_label.json").read_text())
    frames = {}
    for i, frame in enumerate(label["frames"]):
        try:
            text, boxes = ocr_boxes(session / frame["file"])
        except subprocess.TimeoutExpired:  # retry once on an overloaded machine
            text, boxes = ocr_boxes(session / frame["file"])
        frames[frame["file"]] = {"text": text, "lines": [list(b) for b in boxes]}
    error_file = label["frames"][label["error_frame"]]["file"]
    cache = {"frames": frames, "error_text": live_text(session / error_file)}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache), encoding="utf-8")
    tmp.replace(target)
    return session.name, "done"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    sessions = sorted(p for p in args.data.glob("*/session_*") if p.is_dir())
    print(f"OCR for {len(sessions)} episodes with {args.workers} workers "
          f"(tesseract: {_tesseract_binary()})", flush=True)
    with Pool(args.workers) as pool:
        for n, (name, status) in enumerate(pool.imap_unordered(process, sessions), 1):
            if n % 40 == 0 or n == len(sessions):
                print(f"  {n}/{len(sessions)} {name} {status}", flush=True)


if __name__ == "__main__":
    main()
