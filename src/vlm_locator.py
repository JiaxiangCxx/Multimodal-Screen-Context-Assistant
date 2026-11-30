"""Learned cause finder for the app: our fine-tuned Qwen3-VL-2B, 4-bit, running on this computer.

Same cascade as in our evaluation: our line reranker (src/line_reranker.py) keeps the top 3 earlier
screenshots; the vision-language model (the LoRA model from the report, merged and converted to 4-bit
MLX) reads the current error, picks the screenshot that shows the causing line and copies that line;
the copy is matched to an OCR row to place the box. Nothing leaves the computer.

The model needs Apple silicon and its own Python environment (.venv-vlm with mlx-vlm, see
benchmark/README.md), so it runs as a subprocess (src/vlm_worker.py). When the model or that
environment is missing, or SCREENSENSE_VLM=off, the app uses our first-version rules instead.
SCREENSENSE_VLM_MODEL and SCREENSENSE_VLM_PYTHON override the default paths.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = Path(os.environ.get("SCREENSENSE_VLM_MODEL", ROOT / "ondevice_models" / "qwen3vl2b_lora_mlx4"))
PYTHON = Path(os.environ.get("SCREENSENSE_VLM_PYTHON", ROOT / ".venv-vlm" / "bin" / "python"))
LABEL = "our fine-tuned Qwen3-VL-2B (4-bit)"
TOPK = 3
MARKER = "SCREENSENSE_JSON "


def available():
    if os.environ.get("SCREENSENSE_VLM", "on").strip().lower() in ("off", "0", "false", "no"):
        return False
    return MODEL.is_dir() and PYTHON.is_file()


def locate(error_text, frames, timeout=300):
    """Rank earlier screenshots with the on-device model.

    frames: [(screenshot path, OCR boxes as (text, x, y, w, h))]
    Returns [{"index", "score", "box", "copied"}], best first; "box" is [x, y, w, h] or None.
    """
    request = {"model": str(MODEL), "error": error_text,
               "frames": [{"path": str(Path(p).resolve()), "lines": [list(b) for b in boxes]}
                          for p, boxes in frames]}
    process = subprocess.run([str(PYTHON), "-m", "src.vlm_worker"], input=json.dumps(request),
                             capture_output=True, text=True, cwd=ROOT, timeout=timeout,
                             env={**os.environ, "TOKENIZERS_PARALLELISM": "false"})
    answers = [l for l in process.stdout.splitlines() if l.startswith(MARKER)]
    if process.returncode or not answers:
        detail = (process.stderr.strip().splitlines() or ["no answer"])[-1]
        raise RuntimeError(f"On-device model failed: {detail}")
    return json.loads(answers[-1][len(MARKER):])["ranking"]
