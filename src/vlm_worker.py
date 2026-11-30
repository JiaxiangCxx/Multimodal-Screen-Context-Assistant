"""On-device worker for the app's learned cause finder (runs in .venv-vlm, Apple silicon, MLX).

Called by src/vlm_locator.py as a subprocess, never imported by the app itself:

    .venv-vlm/bin/python -m src.vlm_worker < request.json

Request: {"model": dir, "error": current error OCR text,
          "frames": [{"path": screenshot, "lines": [[text, x, y, w, h], ...]}, ...]}
Answer (last stdout line, after the "SCREENSENSE_JSON " marker):
    {"ranking": [{"index", "score", "box", "copied"}, ...]}  best first; only the best has a box.

Scoring and line copying are the same code as the evaluation in benchmark/vlm_mlx.py: the fine-tuned
model answers "does this earlier screenshot show the causing line?" (score = logit(yes) - logit(no)),
and for the best screenshot copies the line, which is matched to an OCR row to place the box.
"""

from __future__ import annotations

import json
import re
import sys
from difflib import SequenceMatcher

import mlx.core as mx

from benchmark.vlm_common import error_tail, load_image, match_line
from benchmark.vlm_mlx import Scorer


def tighten(box, copied, lines):
    """Shrink a matched row to the OCR fragments of the copied line.

    match_line joins every fragment at the same height into one row (needed because sparse OCR
    splits a code line at wide gaps), which also pulls in a file list or gutter beside the code.
    Only fragments that occur in the copied line are kept.
    """
    if not box:
        return box
    wanted = [g.strip().lower() for g in copied.splitlines() if g.strip().lower() not in ("", "yes", "no")]
    if not wanted:
        return box
    target = wanted[0]
    x, y, w, h = box
    keep = []
    for text, lx, ly, lw, lh in lines:
        frag = str(text).strip().lower()
        if not frag or re.fullmatch(r"\d{1,4}", frag) or ly + lh <= y or ly >= y + h:
            continue
        if frag in target or SequenceMatcher(None, frag, target).ratio() >= 0.6:
            keep.append((lx, ly, lx + lw, ly + lh))
    if not keep:
        return box
    x0, y0 = min(k[0] for k in keep), min(k[1] for k in keep)
    return [x0, y0, max(k[2] for k in keep) - x0, max(k[3] for k in keep) - y0]


def main():
    request = json.load(sys.stdin)
    mx.set_cache_limit(0)               # an 8 GB Mac otherwise swaps (see benchmark/vlm_mlx.py)
    scorer = Scorer(request["model"])
    error = error_tail(request["error"])
    rows = []
    for index, frame in enumerate(request["frames"]):
        score, _, _ = scorer.score(load_image(frame["path"]), error)
        rows.append({"index": index, "score": score, "box": None, "copied": None})
    rows.sort(key=lambda r: -r["score"])
    if rows:
        best = request["frames"][rows[0]["index"]]
        copied = scorer.copy_line(load_image(best["path"]), error)
        rows[0]["copied"] = copied.strip()
        lines = [tuple(line) for line in best["lines"]]
        rows[0]["box"] = tighten(match_line(copied, lines), copied, lines)
    print("SCREENSENSE_JSON " + json.dumps({"ranking": rows}), flush=True)


if __name__ == "__main__":
    main()
