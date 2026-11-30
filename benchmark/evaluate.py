"""Score all saved predictions and write result tables (Markdown + LaTeX + JSON).

    python -m benchmark.evaluate --data benchmark_data --runs benchmark_runs
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.common import load_episodes, load_predictions, summarize

METHODS = [
    ("random", "Random"),
    ("recency", "Recency (last frame)"),
    ("bm25", "BM25 on OCR"),
    ("screensense_original", "ScreenSense rules (original)"),
    ("reranker_logreg", "Learned reranker (LogReg)"),
    ("reranker_mlp", "Learned reranker (MLP)"),
    ("vlm_zeroshot", "Qwen2.5-VL-3B zero-shot"),
    ("vlm_lora", "Qwen2.5-VL-3B + LoRA (ours)"),
    ("hybrid", "Hybrid: MLP + VLM-LoRA (ours)"),
]
TYPES = ["missing_file", "missing_module", "key_error", "value_error", "type_error",
         "name_error", "attribute_error", "node_module"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    args = parser.parse_args()
    val = load_episodes(args.data, "val")
    test = load_episodes(args.data, "test")
    results = {}
    for key, title in METHODS:
        vp, tp = args.runs / "preds" / f"{key}_val.json", args.runs / "preds" / f"{key}_test.json"
        if not tp.is_file():
            continue
        threshold = summarize(val, load_predictions(vp))["threshold"] if vp.is_file() else None
        results[key] = {"title": title, "val": summarize(val, load_predictions(vp)) if vp.is_file() else None,
                        "test": summarize(test, load_predictions(tp), threshold)}

    cols = [("top1", "Top-1"), ("top3", "Top-3"), ("mrr", "MRR"), ("loc", "Loc@0.5"),
            ("line", "Line hit"), ("precision", "Prec."), ("recall", "Rec."), ("f1", "F1")]
    md = [f"Test split: {len(test)} episodes; thresholds for P/R/F1 chosen on val ({len(val)}).", "",
          "| Method | " + " | ".join(c for _, c in cols) + " |",
          "|---|" + "---|" * len(cols)]
    tex = [r"\begin{tabular}{l" + "c" * len(cols) + "}", r"\toprule",
           "Method & " + " & ".join(c for _, c in cols) + r" \\", r"\midrule"]
    for key, r in results.items():
        t = r["test"]
        md.append(f"| {r['title']} | " + " | ".join(f"{t[k]:.1f}" for k, _ in cols) + " |")
        tex.append(r["title"].replace("&", r"\&") + " & " +
                   " & ".join(f"{t[k]:.1f}" for k, _ in cols) + r" \\")
    tex += [r"\bottomrule", r"\end{tabular}"]

    md += ["", "Top-1 by error type (test):", "",
           "| Method | " + " | ".join(TYPES) + " |", "|---|" + "---|" * len(TYPES)]
    for key, r in results.items():
        by = r["test"]["top1_by_type"]
        md.append(f"| {r['title']} | " + " | ".join(f"{by.get(t, 0):.0f}" for t in TYPES) + " |")

    out = args.runs
    (out / "results.md").write_text("\n".join(md) + "\n")
    (out / "results_table.tex").write_text("\n".join(tex) + "\n")
    (out / "results.json").write_text(json.dumps(results, indent=2))
    print("\n".join(md))


if __name__ == "__main__":
    main()
