"""Feature-group ablation for the learned reranker (selected MLP config).

    python -m benchmark.ablation --data benchmark_data --runs benchmark_runs
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.common import load_episodes, summarize
from benchmark import reranker as rr

GROUPS = {
    "Full model": [],
    "w/o rule features": ["rule_cause", "rule_error", "rule_trigger"],
    "w/o fuzzy matching": ["fuzzy_quoted", "near_miss", "lhs_fuzzy"],
    "w/o error-identifier overlap": ["exact_quoted", "lhs_in_error", "overlap_ratio", "overlap_count"],
    "w/o frame context": ["frame_traceback", "frame_recency", "frame_rank", "frame_sim"],
    "w/o line syntax": ["is_assign", "is_import", "is_comment", "has_quote", "lhs_upper", "line_len"],
}


def drop(data, names):
    keep = [i for i, f in enumerate(rr.FEATURES) if f not in names]
    return [(e, [(f, box, [x[i] for i in keep], y) for f, box, x, y in rows]) for e, rows in data]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args()
    config = json.loads((args.runs / "reranker_report.json").read_text())["reranker_mlp"]["config"]
    data = {s: rr.build(load_episodes(args.data, s)) for s in ("train", "test")}
    test_eps = [e for e, _ in data["test"]]
    results = {}
    for name, names in GROUPS.items():
        runs = []
        for seed in range(args.seeds):
            model, mean, std, _ = rr.train(drop(data["train"], names), config["hidden"], config["lr"],
                                           config["weight_decay"], config["epochs"], seed=seed)
            runs.append(summarize(test_eps, rr.predict(model, mean, std, drop(data["test"], names))))
        avg = {k: sum(r[k] for r in runs) / len(runs) for k in ("top1", "mrr", "loc", "f1")}
        results[name] = avg
        print(f"{name:<32} top1={avg['top1']:.1f} mrr={avg['mrr']:.1f} loc={avg['loc']:.1f} f1={avg['f1']:.1f}",
              flush=True)

    # Localisation without merging Tesseract fragments into full text rows.
    original_row_box = rr.row_box
    rr.row_box = lambda lines, box: box
    runs = []
    for seed in range(args.seeds):
        model, mean, std, _ = rr.train(data["train"], config["hidden"], config["lr"],
                                       config["weight_decay"], config["epochs"], seed=seed)
        runs.append(summarize(test_eps, rr.predict(model, mean, std, data["test"])))
    rr.row_box = original_row_box
    results["w/o row grouping (boxes)"] = {k: sum(r[k] for r in runs) / len(runs)
                                           for k in ("top1", "mrr", "loc", "f1")}
    print("w/o row grouping (boxes)", results["w/o row grouping (boxes)"])
    (args.runs / "ablation.json").write_text(json.dumps({"seeds": args.seeds, "results": results}, indent=2))


if __name__ == "__main__":
    main()
