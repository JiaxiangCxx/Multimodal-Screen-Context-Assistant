"""Accuracy, size and speed of the fine-tuned VLM backbones, on the GPU server and on-device.

    python -m benchmark.eval_ondevice [--ood-data benchmark_ood/codescan]

Server rows: fp16 PyTorch predictions (benchmark.vlm infer). Device rows: 4-bit MLX predictions
and timings from benchmark.vlm_mlx on the Mac, with and without the top-3 reranker prefilter.
P/R/F1 thresholds come from the matching validation run, as everywhere else. Rows whose
predictions are missing are skipped. Writes benchmark_runs/results_ondevice.{json,md} and, for the
paper, tab_ondevice.tex and numbers_ondevice.tex.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.common import load_episodes, load_predictions, summarize

# tag, title, parameters (B, counted when loading in transformers), server and device prediction names
MODELS = [
    ("qwen25vl3b", "Qwen2.5-VL-3B", 3.75, "vlm_lora", "vlm_lora_qwen25vl3b_mlx4"),
    ("qwen3vl2b", "Qwen3-VL-2B", 2.13, "vlm_lora_qwen3vl2b", "vlm_lora_qwen3vl2b_mlx4"),
    ("smolvlm500m", "SmolVLM-500M", 0.51, "vlm_lora_smolvlm500m", "vlm_lora_smolvlm500m_mlx4"),
    ("smolvlm256m", "SmolVLM-256M", 0.26, "vlm_lora_smolvlm256m", "vlm_lora_smolvlm256m_mlx4"),
]
MACRO_TAG = {"qwen25vl3b": "QwenTwoFive", "qwen3vl2b": "QwenThree",
             "smolvlm500m": "SmolFive", "smolvlm256m": "SmolTwo"}
TIMING = ("disk_gb", "weights_gb", "peak_memory_gb", "median_frame_s", "mean_frame_s", "median_vision_s",
          "median_lm_s", "mean_copy_s", "mean_full_s", "mean_full_cached_s", "mean_cascade_s",
          "mean_cascade_cached_s", "machine")
KEEP = ("top1", "top3", "loc", "precision", "recall", "f1")
# mlx-vlm's SmolVLM (Idefics3) port does not reproduce the PyTorch scores of our fine-tuned SmolVLM models,
# even unquantized (16-bit MLX vs fp16 PyTorch on the same token ids and pixels ranked frames differently),
# so their on-device accuracy reflects the runtime, not the model. Their timings are still reported.
DEVICE_ACCURACY_UNRELIABLE = {"smolvlm500m", "smolvlm256m"}


def scored(episodes, preds_dir, name, val, val_preds_dir):
    test_path = preds_dir / f"{name}_test.json"
    if not test_path.is_file():
        return None
    val_path = val_preds_dir / f"{name}_val.json"
    threshold = summarize(val, load_predictions(val_path))["threshold"] if val_path.is_file() else None
    result = summarize(episodes, load_predictions(test_path), threshold)
    return {k: round(result[k], 1) for k in KEEP}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    parser.add_argument("--ood-data", type=Path, default=Path("benchmark_ood/codescan"))
    parser.add_argument("--ood-runs", type=Path, default=Path("benchmark_runs_ood/codescan"))
    args = parser.parse_args()

    val, test = load_episodes(args.data, "val"), load_episodes(args.data, "test")
    ood = load_episodes(args.ood_data, "test") if args.ood_data.is_dir() else None
    preds = args.runs / "preds"
    rows = {}
    for tag, title, params, server, device in MODELS:
        row = {"title": title, "params_b": params,
               "server_test": scored(test, preds, server, val, preds),
               "device_test": scored(test, preds, device, val, preds),
               "device_top3_test": scored(test, preds, device + "_top3", val, preds)}
        if tag in DEVICE_ACCURACY_UNRELIABLE:
            row["device_test_unreliable"] = row.pop("device_test")
            row["device_top3_test_unreliable"] = row.pop("device_top3_test")
            row["device_test"] = row["device_top3_test"] = None
        if ood is not None:
            row["server_ood"] = scored(ood, args.ood_runs / "preds", server, val, preds)
        timing = args.runs / "ondevice" / f"{device}_test.json"
        if timing.is_file():
            t = json.loads(timing.read_text())
            row["device"] = {k: t.get(k) for k in TIMING}
        rows[tag] = row

    def cell(r, key, metric):
        return f"{r[key][metric]:.1f}" if r.get(key) else "–"

    md = ["| Model | Server top-1 | Server Loc@.5 | Real top-1 | Real Loc@.5 | 4-bit size (GB) | Peak mem (GB) "
          "| s / frame | Device top-1 | Device Loc@.5 | Top-3 cascade top-1 | Top-3 Loc@.5 | s / error (all) "
          "| s / error (top-3) |", "|---" * 14 + "|"]
    for r in rows.values():
        d = r.get("device")
        md.append("| " + " | ".join([
            r["title"], cell(r, "server_test", "top1"), cell(r, "server_test", "loc"),
            cell(r, "server_ood", "top1"), cell(r, "server_ood", "loc"),
            f"{d['disk_gb']:.2f}" if d else "–", f"{d['peak_memory_gb']:.2f}" if d else "–",
            f"{d['median_frame_s']:.2f}" if d else "–",
            cell(r, "device_test", "top1"), cell(r, "device_test", "loc"),
            cell(r, "device_top3_test", "top1"), cell(r, "device_top3_test", "loc"),
            f"{d['mean_full_s']:.1f}" if d else "–",
            f"{d['mean_cascade_s']:.1f}" if d and d.get("mean_cascade_s") else "–"]) + " |")
    (args.runs / "results_ondevice.json").write_text(json.dumps(rows, indent=2))
    (args.runs / "results_ondevice.md").write_text("\n".join(md) + "\n")
    write_latex(args.runs, rows)
    print("\n".join(md))


def write_latex(out, rows):
    """tab_ondevice.tex (one-column table) and numbers_ondevice.tex (macros for the text)."""
    def num(v, fmt):
        return format(v, fmt) if v is not None else "--"

    def metric(r, key, m):
        return num(r[key][m], ".1f") if r.get(key) else "--"

    lines = [r"\setlength{\tabcolsep}{2.6pt}",
             r"\begin{tabular}{@{}lr@{\hspace{6pt}}cc@{\hspace{6pt}}cc@{\hspace{6pt}}ccr@{}}", r"\toprule",
             r" & & \multicolumn{2}{c}{Ours, GPU} & \multicolumn{2}{c}{Real, GPU} & "
             r"\multicolumn{3}{c}{Ours, Mac 4-bit} \\",
             r"\cmidrule(lr){3-4}\cmidrule(lr){5-6}\cmidrule(l){7-9}",
             r"Backbone & GB & T-1 & Loc & T-1 & Loc & T-1 & Loc & s/fr. \\", r"\midrule"]
    macros = []
    for tag, r in rows.items():
        d = r.get("device") or {}
        lines.append(" & ".join([
            r["title"], num(d.get("disk_gb"), ".1f"),
            metric(r, "server_test", "top1"), metric(r, "server_test", "loc"),
            metric(r, "server_ood", "top1"), metric(r, "server_ood", "loc"),
            metric(r, "device_test", "top1"), metric(r, "device_test", "loc"),
            num(d.get("median_frame_s"), ".1f")]) + r" \\")
        m = MACRO_TAG[tag]
        values = {"Params": f"{r['params_b']:.2f}"}
        for key, name in (("server_test", "Server"), ("server_ood", "Real"), ("device_test", "Dev"),
                          ("device_top3_test", "Casc")):
            for metric_key, suffix in (("top1", "TopOne"), ("loc", "Loc")):
                if r.get(key):
                    values[name + suffix] = f"{r[key][metric_key]:.1f}"
        for key, name, fmt in (("disk_gb", "Size", ".1f"), ("peak_memory_gb", "Peak", ".1f"),
                               ("median_frame_s", "FrameS", ".1f"), ("median_vision_s", "VisionS", ".1f"),
                               ("median_lm_s", "LmS", ".1f"), ("mean_full_s", "ErrorS", ".0f"),
                               ("mean_full_cached_s", "ErrorCachedS", ".0f"), ("mean_cascade_s", "CascS", ".0f"),
                               ("mean_cascade_cached_s", "CascCachedS", ".0f")):
            if d.get(key) is not None:
                values[name] = format(d[key], fmt)
        macros += [rf"\newcommand{{\Od{m}{k}}}{{{v}}}" for k, v in values.items()]
    lines += [r"\bottomrule", r"\end{tabular}"]
    (out / "tab_ondevice.tex").write_text("\n".join(lines) + "\n")
    (out / "numbers_ondevice.tex").write_text("\n".join(macros) + "\n")


if __name__ == "__main__":
    main()
