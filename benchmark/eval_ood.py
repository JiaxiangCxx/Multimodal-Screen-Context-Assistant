"""Evaluate all methods, trained on ScreenSense-Bench, on an out-of-distribution set.

Nothing is re-trained or re-tuned: the rerankers are loaded from
``benchmark_runs/reranker_*.pt``, the hybrid uses the weight selected on the
in-distribution validation split, and the frame-level threshold of every method is
the one chosen on the in-distribution validation split. VLM predictions are produced
beforehand with ``benchmark.vlm infer --data <ood> --runs <ood_runs>``.

    python -m benchmark.eval_ood --data benchmark_ood/codescan --runs benchmark_runs_ood/codescan
"""

from __future__ import annotations

import argparse
import json
from difflib import SequenceMatcher
from pathlib import Path

import torch

from benchmark import baselines
from benchmark.common import (iou, load_episodes, load_predictions, save_predictions,
                               summarize, text_rows)
from benchmark.hybrid import fuse
from benchmark.reranker import MLP, build, predict

METHODS = [("random", "Random"), ("recency", "Recency"), ("bm25", "BM25 on OCR"),
           ("screensense_original", "First-version rules"),
           ("reranker_logreg", "Reranker (LogReg)"), ("reranker_mlp", "Reranker (MLP)"),
           ("vlm_zeroshot", "Qwen2.5-VL-3B zero-shot"), ("vlm_lora", "Qwen2.5-VL-3B + LoRA"),
           ("hybrid", "Hybrid (MLP + LoRA)")]


def load_reranker(path):
    ckpt = torch.load(path, map_location="cpu")
    model = MLP(len(ckpt["features"]), ckpt["config"]["hidden"])
    model.load_state_dict(ckpt["state"])
    model.eval()
    return model, ckpt["mean"], ckpt["std"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_ood/codescan"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs_ood/codescan"))
    parser.add_argument("--id-data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--id-runs", type=Path, default=Path("benchmark_runs"))
    args = parser.parse_args()
    preds_dir = args.runs / "preds"
    episodes = load_episodes(args.data, "test")
    print(f"OOD episodes: {len(episodes)}", flush=True)

    for name, fn in [("random", lambda eps: baselines.random_baseline(eps, 0)),
                     ("recency", baselines.recency), ("bm25", baselines.bm25),
                     ("screensense_original", baselines.screensense_original)]:
        save_predictions(preds_dir / f"{name}_test.json", fn(episodes))
    data = build(episodes)
    for name in ("reranker_logreg", "reranker_mlp"):
        model, mean, std = load_reranker(args.id_runs / f"{name}.pt")
        save_predictions(preds_dir / f"{name}_test.json", predict(model, mean, std, data))
    weight = json.loads((args.id_runs / "hybrid.json").read_text())["weight"]
    if (preds_dir / "vlm_lora_test.json").is_file():
        save_predictions(preds_dir / "hybrid_test.json",
                         fuse(load_predictions(preds_dir / "reranker_mlp_test.json"),
                              load_predictions(preds_dir / "vlm_lora_test.json"), weight))

    id_val = load_episodes(args.id_data, "val")
    results = {}
    for key, label in METHODS:
        path = preds_dir / f"{key}_test.json"
        if not path.is_file():
            print(f"  missing predictions for {key}, skipped")
            continue
        threshold = summarize(id_val, load_predictions(args.id_runs / "preds" / f"{key}_val.json"))["threshold"]
        results[key] = summarize(episodes, load_predictions(path), threshold)
        results[key]["label"] = label
    (args.runs / "results_ood.json").write_text(json.dumps(results, indent=2))

    cols = ["top1", "top3", "mrr", "loc", "precision", "recall", "f1"]
    lines = ["| Method | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for key, r in results.items():
        lines.append(f"| {r['label']} | " + " | ".join(f"{r[c]:.1f}" for c in cols) + " |")
    types = sorted({e.error_type for e in episodes})
    lines += ["", "| Method | " + " | ".join(types) + " |", "|" + "---|" * (len(types) + 1)]
    for key, r in results.items():
        lines.append(f"| {r['label']} | " + " | ".join(f"{r['top1_by_type'].get(t, 0):.0f}" for t in types) + " |")
    (args.runs / "results_ood.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    write_latex(args, episodes, results)


MACRO = {"random": "Random", "recency": "Recency", "bm25": "Bmtf", "screensense_original": "Rules",
         "reranker_logreg": "Logreg", "reranker_mlp": "Mlp", "vlm_zeroshot": "Zs",
         "vlm_lora": "Lora", "hybrid": "Hybrid"}


def macro(key):
    return MACRO[key]


def write_latex(args, episodes, results):
    """tab_ood.tex and numbers_ood.tex for the paper (numbers are never typed by hand)."""
    id_results = json.loads((args.id_runs / "results.json").read_text())
    shown = [k for k in ("bm25", "screensense_original", "reranker_mlp", "vlm_zeroshot",
                         "vlm_lora", "hybrid") if k in results]
    best = {c: max(results[k][c] for k in shown) for c in ("top1", "mrr", "loc", "f1")}
    rows = []
    for k in shown:
        r = results[k]
        cells = [rf"\textbf{{{r[c]:.1f}}}" if abs(r[c] - best[c]) < 1e-9 else f"{r[c]:.1f}"
                 for c in ("top1", "mrr", "loc", "f1")]
        delta = r["top1"] - id_results[k]["test"]["top1"] if k in id_results else float("nan")
        name = r["label"].replace("ScreenSense rules", r"ScreenSense rules~\cite{screensense}")
        rows.append(f"{name} & " + " & ".join(cells) + f" & {delta:+.1f} \\\\")
    n_frames = sum(len(e.candidates) for e in episodes)
    tex = [r"\begin{table}[t]", r"\centering", r"\small", r"\resizebox{\columnwidth}{!}{%",
           r"\begin{tabular}{lccccc}", r"\toprule",
           r"Method & Top-1 & MRR & Loc@.5 & F1 & $\Delta$Top-1 \\", r"\midrule",
           *rows, r"\bottomrule", r"\end{tabular}}",
           r"\caption{\textbf{Out-of-distribution evaluation} on real Visual Studio Code "
           rf"screenshots from CodeSCAN~\cite{{codescan}} ({len(episodes)} episodes, {n_frames} "
           r"candidate frames). All models are trained on \bench only; thresholds and the hybrid "
           r"weight are taken from the \bench validation split. $\Delta$Top-1: change with "
           r"respect to the \bench test split.}",
           r"\label{tab:ood}", r"\end{table}"]
    (args.runs / "tab_ood.tex").write_text("\n".join(tex) + "\n")
    types = sorted({e.error_type for e in episodes})
    lines = ["% generated by benchmark/eval_ood.py",
             rf"\newcommand{{\OodEpisodes}}{{{len(episodes)}}}",
             rf"\newcommand{{\OodCandidates}}{{{n_frames}}}",
             rf"\newcommand{{\OodRepos}}{{{len({e.label['repo'] for e in episodes})}}}",
             rf"\newcommand{{\OodFonts}}{{{len({e.label.get('codescan_font') for e in episodes})}}}",
             rf"\newcommand{{\OodTypes}}{{{len(types)}}}"]
    for k, r in results.items():
        for c, suffix in (("top1", "TopOne"), ("mrr", "Mrr"), ("loc", "Loc"), ("f1", "Fone")):
            lines.append(rf"\newcommand{{\Ood{macro(k)}{suffix}}}{{{r[c]:.1f}}}")
    diag = diagnostics(args, episodes)
    (args.runs / "diagnostics_ood.json").write_text(json.dumps(diag, indent=2))
    lines += [rf"\newcommand{{\OodOcrRowRecall}}{{{diag['ood_ocr_row_recall']:.1f}}}",
              rf"\newcommand{{\IdOcrRowRecall}}{{{diag['id_ocr_row_recall']:.1f}}}",
              rf"\newcommand{{\OodLoraCopyExact}}{{{diag['lora_copy_exact']:.1f}}}",
              rf"\newcommand{{\OodLoraCopyClose}}{{{diag['lora_copy_close']:.1f}}}",
              rf"\newcommand{{\OodLoraLocBound}}{{{diag['lora_loc_upper_bound']:.1f}}}"]
    (args.runs / "numbers_ood.tex").write_text("\n".join(lines) + "\n")


def ocr_row_recall(episodes):
    """% of episodes whose (first) cause frame has an OCR text row with IoU >= 0.5 to the label."""
    hits = 0
    for e in episodes:
        f = next(i for i in e.candidates if e.is_cause(i))
        rows = text_rows(e.ocr_lines(f))
        hits += max((iou(r[1:], e.gt_box(f)) for r in rows), default=0.0) >= 0.5
    return 100.0 * hits / len(episodes)


def diagnostics(args, episodes):
    """Separate reading (copied line) from OCR boxes for the fine-tuned VLM."""
    preds = load_predictions(args.runs / "preds" / "vlm_lora_test.json")
    correct = exact = close = bound = 0
    for e in episodes:
        top = preds[e.name][0]
        if not e.is_cause(top["frame"]):
            continue
        correct += 1
        line = e.label["cause_line_text"].strip()
        copied = (top.get("copied") or "").strip().split("\n")[0].strip()
        exact += copied == line
        close += SequenceMatcher(None, copied, line).ratio() >= 0.8
        rows = text_rows(e.ocr_lines(top["frame"]))
        bound += max((iou(r[1:], e.gt_box(top["frame"])) for r in rows), default=0.0) >= 0.5
    return {"lora_correct_top1": correct,
            "lora_copy_exact": 100.0 * exact / max(correct, 1),
            "lora_copy_close": 100.0 * close / max(correct, 1),
            "lora_loc_upper_bound": 100.0 * bound / len(episodes),
            "ood_ocr_row_recall": ocr_row_recall(episodes),
            "id_ocr_row_recall": ocr_row_recall(load_episodes(args.id_data, "test"))}


if __name__ == "__main__":
    main()
