"""Shared loading and metrics for ScreenSense-Bench.

A prediction for one episode is a ranking of candidate frames (frames before
the error frame), best first: ``[{"frame": i, "score": s, "box": [x,y,w,h]|None}]``.
Frames missing from a ranking were not retrieved.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

QUESTION = "What earlier mistake caused this error?"


@dataclass
class Episode:
    name: str
    split: str
    session: Path
    label: dict
    ocr: dict
    metadata: dict

    @property
    def error_type(self):
        return self.label["error_type"]

    @property
    def error_index(self):
        return self.label["error_frame"]

    @property
    def candidates(self):
        return list(range(self.error_index))

    def frame_file(self, i):
        return self.label["frames"][i]["file"]

    def frame_path(self, i):
        return self.session / self.frame_file(i)

    def is_cause(self, i):
        return bool(self.label["frames"][i]["is_cause"])

    def gt_box(self, i):
        return self.label["frames"][i]["cause_bbox"]

    def ocr_lines(self, i):
        return self.ocr["frames"][self.frame_file(i)]["lines"]

    def ocr_text(self, i):
        return self.ocr["frames"][self.frame_file(i)]["text"]

    @property
    def error_text(self):
        return self.ocr["error_text"]

    def captured_at(self, i):
        return datetime.fromisoformat(self.metadata["frames"][i]["captured_at"])


def load_episodes(data, split):
    data = Path(data)
    episodes = []
    for session in sorted((data / split).glob("session_*")):
        label = json.loads((session / "bench_label.json").read_text())
        ocr_path = session / "ocr_cache.json"
        ocr = json.loads(ocr_path.read_text()) if ocr_path.is_file() else None
        metadata = json.loads((session / "metadata.json").read_text())
        episodes.append(Episode(session.name, split, session, label, ocr, metadata))
    return episodes


def iou(a, b):
    if not a or not b:
        return 0.0
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def text_rows(lines):
    """Merge Tesseract fragments that sit on the same visual row into one line.

    --psm 11 splits a code line at wide gaps (``CSV_PATH`` | ``= "x.csv"``);
    pure line-number fragments from an editor gutter are dropped.
    """
    frags = [l for l in lines if not re.fullmatch(r"\d{1,4}", str(l[0]).strip())]
    frags.sort(key=lambda l: (l[2] + l[4] / 2, l[1]))
    rows = []
    for text, x, y, w, h in frags:
        cy = y + h / 2
        for r in rows:
            # Same row if the boxes overlap vertically. Quote-only fragments such as
            # '"10"' have short boxes at the top of the row, so centres alone miss them.
            overlap = min(r["y1"], y + h) - max(r["y0"], y)
            if overlap >= 0.3 * min(h, r["h"]) or abs(r["cy"] - cy) <= 0.6 * max(h, r["h"]):
                r["parts"].append((x, text))
                r["x0"], r["y0"] = min(r["x0"], x), min(r["y0"], y)
                r["x1"], r["y1"] = max(r["x1"], x + w), max(r["y1"], y + h)
                break
        else:
            rows.append({"cy": cy, "h": h, "x0": x, "y0": y, "x1": x + w, "y1": y + h,
                         "parts": [(x, text)]})
    return [[" ".join(t for _, t in sorted(r["parts"])), r["x0"], r["y0"],
             r["x1"] - r["x0"], r["y1"] - r["y0"]] for r in rows]


def row_box(lines, box):
    """Expand a fragment box to the full text row that contains it."""
    if not box:
        return box
    cy = box[1] + box[3] / 2
    for _, x, y, w, h in text_rows(lines):
        if y <= cy <= y + h and x <= box[0] + box[2] / 2 <= x + w:
            return [x, y, w, h]
    return box


def line_hit(pred, gt):
    """Predicted box marks the right text line (looser than IoU)."""
    if not pred or not gt:
        return False
    if iou(pred, gt) >= 0.3:
        return True
    px, py, pw, ph = pred
    gx, gy, gw, gh = gt
    center = py + ph / 2
    x_overlap = min(px + pw, gx + gw) - max(px, gx)
    return gy <= center <= gy + gh and x_overlap > 0.5 * min(pw, gw)


def episode_metrics(episode, ranking):
    frames = [r["frame"] for r in ranking]
    causes = [i for i, f in enumerate(frames) if episode.is_cause(f)]
    first = causes[0] + 1 if causes else None
    top = ranking[0] if ranking else None
    top_is_cause = bool(top) and episode.is_cause(top["frame"])
    gt = episode.gt_box(top["frame"]) if top_is_cause else None
    return {
        "top1": float(first == 1),
        "top3": float(first is not None and first <= 3),
        "mrr": 1.0 / first if first else 0.0,
        "loc": float(top_is_cause and iou(top.get("box"), gt) >= 0.5),
        "line": float(top_is_cause and line_hit(top.get("box"), gt)),
        "retrieved": float(bool(ranking)),
    }


def frame_scores(episode, ranking):
    scores = {r["frame"]: r["score"] for r in ranking}
    return [(scores.get(i, -math.inf), episode.is_cause(i)) for i in episode.candidates]


def best_threshold(pairs):
    """Threshold on frame scores that maximises F1 (chosen on validation)."""
    values = sorted({s for s, _ in pairs if s != -math.inf})
    best = (-1.0, math.inf)
    for t in values:
        f1 = prf(pairs, t)[2]
        if f1 > best[0]:
            best = (f1, t)
    return best[1]


def prf(pairs, threshold):
    tp = sum(1 for s, y in pairs if s >= threshold and y)
    fp = sum(1 for s, y in pairs if s >= threshold and not y)
    fn = sum(1 for s, y in pairs if s < threshold and y)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def summarize(episodes, predictions, threshold=None):
    rows = [episode_metrics(e, predictions.get(e.name, [])) for e in episodes]
    keys = rows[0].keys() if rows else []
    result = {k: 100.0 * sum(r[k] for r in rows) / len(rows) for k in keys}
    pairs = [p for e in episodes for p in frame_scores(e, predictions.get(e.name, []))]
    if threshold is None:
        threshold = best_threshold(pairs)
    p, r, f = prf(pairs, threshold)
    result.update({"precision": 100 * p, "recall": 100 * r, "f1": 100 * f,
                   "threshold": threshold})
    by_type = {}
    for e, row in zip(episodes, rows):
        by_type.setdefault(e.error_type, []).append(row["top1"])
    result["top1_by_type"] = {k: 100.0 * sum(v) / len(v) for k, v in sorted(by_type.items())}
    return result


def save_predictions(path, predictions):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(predictions))


def load_predictions(path):
    return json.loads(Path(path).read_text())
