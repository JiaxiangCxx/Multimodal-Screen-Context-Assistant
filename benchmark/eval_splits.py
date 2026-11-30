"""Train / validation / test metrics for every method.

The course asks for accuracy, precision and recall on the training and the test sets.
This script adds training-split predictions for the baselines and the saved rerankers
(VLM training-split predictions come from ``benchmark.vlm infer --split train``), fuses
the hybrid with the weight chosen on validation, and scores all three splits with the
frame-level threshold chosen on validation. It does not change ``results.json``.

    python -m benchmark.eval_splits --data benchmark_data --runs benchmark_runs
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark import baselines
from benchmark.common import load_episodes, load_predictions, save_predictions, summarize
from benchmark.eval_ood import load_reranker
from benchmark.evaluate import METHODS
from benchmark.hybrid import fuse
from benchmark.reranker import build, predict

SPLITS = ("train", "val", "test")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    args = parser.parse_args()
    preds = args.runs / "preds"
    episodes = {s: load_episodes(args.data, s) for s in SPLITS}

    train = episodes["train"]
    for name, fn in [("random", lambda eps: baselines.random_baseline(eps, 0)),
                     ("recency", baselines.recency), ("bm25", baselines.bm25),
                     ("screensense_original", baselines.screensense_original)]:
        save_predictions(preds / f"{name}_train.json", fn(train))
    data = build(train)
    for name in ("reranker_logreg", "reranker_mlp"):
        model, mean, std = load_reranker(args.runs / f"{name}.pt")
        save_predictions(preds / f"{name}_train.json", predict(model, mean, std, data))
    if (preds / "vlm_lora_train.json").is_file():
        weight = json.loads((args.runs / "hybrid.json").read_text())["weight"]
        save_predictions(preds / "hybrid_train.json",
                         fuse(load_predictions(preds / "reranker_mlp_train.json"),
                              load_predictions(preds / "vlm_lora_train.json"), weight))

    results = {}
    for key, title in METHODS:
        if not all((preds / f"{key}_{s}.json").is_file() for s in SPLITS):
            print(f"skip {key}: missing predictions")
            continue
        threshold = summarize(episodes["val"], load_predictions(preds / f"{key}_val.json"))["threshold"]
        results[key] = {"title": title, **{s: summarize(episodes[s], load_predictions(preds / f"{key}_{s}.json"),
                                                        threshold) for s in SPLITS}}
    (args.runs / "results_splits.json").write_text(json.dumps(results, indent=2))

    cols = [("top1", "Top-1"), ("loc", "Loc@.5"), ("precision", "P"), ("recall", "R"), ("f1", "F1")]
    lines = ["| Method | Split | " + " | ".join(c for _, c in cols) + " |", "|---|---|" + "---|" * len(cols)]
    for key, r in results.items():
        for s in SPLITS:
            lines.append(f"| {r['title']} | {s} ({len(episodes[s])}) | " +
                         " | ".join(f"{r[s][k]:.1f}" for k, _ in cols) + " |")
    (args.runs / "results_splits.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
