"""Hybrid: fuse learned-reranker and VLM-LoRA frame scores (weight tuned on val).

Per episode, both score lists are z-normalised over the candidate frames and
combined as (1 - w) * z_mlp + w * z_vlm. The highlighted line comes from the
reranker's best line in the chosen frame (OCR row box).

    python -m benchmark.hybrid --runs benchmark_runs
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from benchmark.common import load_episodes, load_predictions, save_predictions, summarize


def zscores(ranking):
    values = [r["score"] for r in ranking]
    mu = statistics.fmean(values)
    sd = statistics.pstdev(values) or 1.0
    return {r["frame"]: (r["score"] - mu) / sd for r in ranking}


def fuse(mlp, vlm, w):
    preds = {}
    for name, m_rank in mlp.items():
        zm, zv = zscores(m_rank), zscores(vlm[name])
        boxes = {r["frame"]: r["box"] for r in m_rank}
        frames = sorted(set(zm) | set(zv))
        ranking = [{"frame": f, "score": (1 - w) * zm.get(f, -3.0) + w * zv.get(f, -3.0),
                    "box": boxes.get(f)} for f in frames]
        preds[name] = sorted(ranking, key=lambda r: (-r["score"], -r["frame"]))
    return preds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    parser.add_argument("--vlm", default="vlm_lora")
    args = parser.parse_args()
    p = args.runs / "preds"
    val = load_episodes(args.data, "val")
    grid = [i / 10 for i in range(11)]
    scores = []
    for w in grid:
        s = summarize(val, fuse(load_predictions(p / "reranker_mlp_val.json"),
                                load_predictions(p / f"{args.vlm}_val.json"), w))
        scores.append((s["top1"], s["mrr"], -abs(w - 0.5), w))
        print(f"w={w:.1f} val top1={s['top1']:.1f} mrr={s['mrr']:.1f}")
    w = max(scores)[3]
    print("selected w =", w)
    for split in ("val", "test"):
        save_predictions(p / f"hybrid_{split}.json",
                         fuse(load_predictions(p / f"reranker_mlp_{split}.json"),
                              load_predictions(p / f"{args.vlm}_{split}.json"), w))
    (args.runs / "hybrid.json").write_text(json.dumps({"weight": w, "grid": scores}, indent=2))


if __name__ == "__main__":
    main()
