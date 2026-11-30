"""Prompt, image sizing and line matching shared by the PyTorch (vlm.py) and MLX (vlm_mlx.py) VLM paths.

No PyTorch import here, so the on-device MLX environment can use it.
"""

from __future__ import annotations

import math
from difflib import SequenceMatcher

from PIL import Image

from benchmark.common import text_rows

MAX_PIXELS = 1024 * 28 * 28

PROMPT = (
    "You are ScreenSense, a screen-history troubleshooting assistant.\n"
    "The user's program just failed. Current error, read from the screen by OCR:\n"
    "<<<\n{error}\n>>>\n"
    "The screenshot above was recorded earlier. Does it show the line of code or "
    "configuration that caused this error? Answer yes or no on the first line. "
    "If yes, copy the causing line exactly on the second line."
)


def error_tail(text, lines=12, chars=900):
    kept = [l for l in text.splitlines() if l.strip()][-lines:]
    return "\n".join(kept)[-chars:]


def load_image(path):
    image = Image.open(path).convert("RGB")
    w, h = image.size
    if w * h > MAX_PIXELS:
        s = math.sqrt(MAX_PIXELS / (w * h))
        image = image.resize((max(28, int(w * s)), max(28, int(h * s))), Image.BICUBIC)
    return image


def match_line(generated, lines):
    """Map copied text to the best OCR line box."""
    wanted = [g.strip().lower() for g in generated.splitlines()
              if g.strip() and g.strip().lower() not in ("yes", "no")]
    best, best_ratio = None, 0.0
    for text, x, y, w, h in text_rows(lines):
        t = text.strip().lower()
        for g in wanted:
            r = SequenceMatcher(None, t, g).ratio()
            if r > best_ratio:
                best, best_ratio = [x, y, w, h], r
    return best if best_ratio >= 0.4 else None
