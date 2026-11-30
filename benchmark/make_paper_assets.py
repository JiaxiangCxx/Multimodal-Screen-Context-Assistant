"""Paper figures (PDF + PNG) and LaTeX tables for the ScreenSense-Bench study.

    python -m benchmark.make_paper_assets --data benchmark_data --runs benchmark_runs --out paper_assets
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

from benchmark.common import load_episodes, load_predictions, summarize  # noqa: E402

# Validated categorical slots 1-4 (fixed order, one colour per method everywhere).
METHOD_COLORS = {
    "screensense_original": "#2a78d6",
    "bm25": "#eb6834",
    "reranker_mlp": "#1baf7a",
    "vlm_lora": "#eda100",
}
SHORT = {"screensense_original": "ScreenSense rules (orig.)", "bm25": "BM25 on OCR",
         "reranker_mlp": "Learned reranker (MLP)", "vlm_lora": "Qwen2.5-VL + LoRA"}
INK, INK2, MUTED, GRID, AXIS, SURFACE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
GT_COLOR, PRED_COLOR, ERROR_COLOR = "#008300", "#2a78d6", "#d03b3b"
TYPE_NAMES = {"missing_file": "Missing file", "missing_module": "Missing module",
              "key_error": "KeyError (column)", "value_error": "ValueError (cast)",
              "type_error": "TypeError (str→int)", "name_error": "NameError (typo)",
              "attribute_error": "AttributeError (typo)", "node_module": "Node require path"}
TYPES = list(TYPE_NAMES)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8.5,
    "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": INK2,
    "axes.titlecolor": INK, "figure.facecolor": "white", "axes.facecolor": "white",
    "savefig.dpi": 300, "pdf.fonttype": 42,
})


def save(fig, out, name):
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(out / f"{name}.png", bbox_inches="tight", dpi=200)
    plt.close(fig)


def clean_axes(ax, grid_axis="x"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


# ------------------------------------------------------------ method fig --

def fig_method(out):
    fig, ax = plt.subplots(figsize=(6.9, 2.45))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 35)
    ax.axis("off")

    def box(x, y, w, h, title, body, edge=AXIS, fill="#f9f9f7", lw=0.9, tsize=7.0):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2,rounding_size=1.0",
                                    linewidth=lw, edgecolor=edge, facecolor=fill))
        if body:
            ax.text(x + w / 2, y + h - 2.0, title, ha="center", va="top", fontsize=tsize,
                    fontweight="bold", color=INK)
            ax.text(x + w / 2, y + h - 5.6, body, ha="center", va="top", fontsize=5.7,
                    color=INK2, linespacing=1.35)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=6.4,
                    color=INK, linespacing=1.3)

    def arrow(x0, y0, x1, y1):
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=8,
                                     linewidth=0.9, color=MUTED, shrinkA=0, shrinkB=0))

    box(0, 12, 16.5, 19, "Capture", "approved window\nonly; id + PID +\nstart time checks\n\nWGC / Quartz")
    box(19.3, 12, 16.2, 19, "Visual memory", "PNG frames, 1 fps\nSSIM / MAD\nkeyframes\nTesseract OCR,\nrow-grouped boxes")
    box(37.0, 12, 14.5, 19, "Candidates", "frames recorded\nbefore the error\n(this session +\napproved history)")
    box(18.5, 1.5, 33, 7.5, "Query: current error,\nread by live OCR of the active window", "",
        edge=ERROR_COLOR, fill="#fdf3f3")
    ax.add_patch(FancyBboxPatch((55, 1.5), 25, 31, boxstyle="round,pad=0.2,rounding_size=1.0",
                                linewidth=0.8, edgecolor=AXIS, facecolor="white", linestyle=(0, (3, 2))))
    ax.text(67.5, 31.2, "Score every candidate", ha="center", va="top", fontsize=6.6, color=INK2)
    scorers = [(21.0, "Rules (original)", "missing-resource regexes", "screensense_original"),
               (12.0, "Line reranker (MLP)", "20 features, BCE loss", "reranker_mlp"),
               (3.0, "Qwen2.5-VL-3B + LoRA", "P(yes) + copy the line", "vlm_lora")]
    for y, t, b, key in scorers:
        ax.add_patch(FancyBboxPatch((57, y), 21, 7, boxstyle="round,pad=0.2,rounding_size=1.0",
                                    linewidth=1.4, edgecolor=METHOD_COLORS[key], facecolor="white"))
        ax.text(67.5, y + 4.8, t, ha="center", va="center", fontsize=6.2, fontweight="bold", color=INK)
        ax.text(67.5, y + 2.0, b, ha="center", va="center", fontsize=5.9, color=INK2)
    box(83.5, 8, 16.5, 21, "Evidence", "ranked earlier\nframes + the\nhighlighted line\n\nuser reviews; AI\nonly if approved")
    arrow(16.9, 21.5, 18.9, 21.5)
    arrow(35.9, 21.5, 36.6, 21.5)
    arrow(51.9, 21.5, 54.6, 21.5)
    arrow(51.9, 5.25, 54.6, 5.25)
    arrow(80.4, 18.5, 83.1, 18.5)
    save(fig, out, "fig_method")


# ----------------------------------------------------------- dataset fig --

def thumb(path, width=420):
    im = Image.open(path).convert("RGB")
    s = width / im.width
    return im.resize((width, int(im.height * s))), s


def fig_dataset(out, data):
    test = load_episodes(data, "test")
    ep = next(e for e in test if e.error_type == "type_error" and len(e.label["frames"]) >= 7)
    frames = ep.label["frames"]
    n = len(frames)
    W, gap = 6.9, 0.05
    tw = (W - (n - 1) * gap) / n
    w0, h0 = Image.open(ep.frame_path(0)).size
    th = tw * h0 / w0
    crop_h = 1.0
    H = 0.2 + 0.16 + th + 0.26 + 0.2 + 0.3 + crop_h + 0.03
    fig = plt.figure(figsize=(W, H))

    def axes_at(x, y_top, w, h):  # inches from the top-left corner
        return fig.add_axes([x / W, 1 - (y_top + h) / H, w / W, h / H])

    fig.text(0, 1 - 0.13 / H, f"(a) One episode, {TYPE_NAMES[ep.error_type]}: green = frames showing the "
             "causing line (dashed box = label), red = the error frame", fontsize=7, color=INK)
    t0 = ep.captured_at(0)
    for i, fr in enumerate(frames):
        ax = axes_at(i * (tw + gap), 0.36, tw, th)
        im, s = thumb(ep.frame_path(i), width=600)
        ax.imshow(im)
        ax.set_xticks([])
        ax.set_yticks([])
        color = GT_COLOR if fr["is_cause"] else ERROR_COLOR if i == ep.error_index else AXIS
        for sp in ax.spines.values():
            sp.set_edgecolor(color)
            sp.set_linewidth(1.6 if color != AXIS else 0.6)
        if fr["cause_bbox"]:
            x, y, w, h = [v * s for v in fr["cause_bbox"]]
            ax.add_patch(Rectangle((x - 4, y - 4), w + 8, h + 8, fill=False, edgecolor=GT_COLOR,
                                   linewidth=1.0, linestyle="--"))
        dt = int((ep.captured_at(i) - t0).total_seconds())
        kind = "error" if i == ep.error_index else fr["kind"]
        ax.set_title(f"t+{dt}s · {kind}", fontsize=6, color=INK2, pad=2)
    yb = 0.36 + th + 0.26
    fig.text(0, 1 - (yb + 0.13) / H, "(b) Labelled causing lines across error types, themes, fonts "
             "and display scales", fontsize=7, color=INK)
    picks, used_t, used_e = [], set(), set()
    for e in load_episodes(data, "train"):
        r = e.label["render"]
        if r["theme"] in used_t or e.error_type in used_e:
            continue
        used_t.add(r["theme"])
        used_e.add(e.error_type)
        picks.append(e)
        if len(picks) == 4:
            break
    cw = (W - 3 * 0.12) / 4
    for j, e in enumerate(picks):
        f = next(i for i, fr in enumerate(e.label["frames"]) if fr["is_cause"])
        x, y, w, h = e.gt_box(f)
        im = Image.open(e.frame_path(f)).convert("RGB")
        left = max(0, x - 3 * h)
        right = min(im.width, left + int((x + w - left) * 1.25) + 2 * h)
        half = int((right - left) * crop_h / cw / 2)
        top = max(0, y + h // 2 - half)
        crop = im.crop((left, top, right, min(im.height, top + 2 * half)))
        ax = axes_at(j * (cw + 0.12), yb + 0.2 + 0.3, cw, crop_h)
        ax.imshow(crop, aspect="auto")
        ax.add_patch(Rectangle((x - left - 4, y - top - 4), w + 8, h + 8, fill=False, edgecolor=GT_COLOR,
                               linewidth=1.0, linestyle="--"))
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_edgecolor(AXIS)
            sp.set_linewidth(0.6)
        r = e.label["render"]
        ax.set_title(f"{TYPE_NAMES[e.error_type]}\n{r['theme']} · {r['font']} · {r['scale']}×",
                     fontsize=6, color=INK2, pad=2, linespacing=1.2)
    save(fig, out, "fig_dataset")


# ---------------------------------------------------------- per-type fig --

def fig_per_type(out, results):
    methods = [m for m in METHOD_COLORS if m in results]
    fig, ax = plt.subplots(figsize=(3.35, 3.2))
    h = 0.8 / len(methods)
    for k, m in enumerate(methods):
        vals = [results[m]["test"]["top1_by_type"].get(t, 0) for t in TYPES]
        ys = [i + (k - (len(methods) - 1) / 2) * h for i in range(len(TYPES))]
        ax.barh(ys, vals, height=h * 0.82, color=METHOD_COLORS[m], label=SHORT[m], linewidth=0)
    ax.set_yticks(range(len(TYPES)))
    ax.set_yticklabels([TYPE_NAMES[t] for t in TYPES])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Top-1 cause-frame accuracy on test (%)")
    clean_axes(ax, "x")
    ax.legend(loc="upper center", bbox_to_anchor=(0.38, 1.17), ncol=2, frameon=False,
              handlelength=1.0, columnspacing=0.8)
    save(fig, out, "fig_per_type")


# ----------------------------------------------------------------- PR fig --

def pr_curve(episodes, preds):
    pairs = []
    for e in episodes:
        scores = {r["frame"]: r["score"] for r in preds.get(e.name, [])}
        for f in e.candidates:
            pairs.append((scores.get(f, -math.inf), e.is_cause(f)))
    pairs.sort(key=lambda p: -p[0])
    total = sum(y for _, y in pairs)
    tp = fp = 0
    pts = []
    for s, y in pairs:
        if s == -math.inf:
            break
        tp += y
        fp += not y
        pts.append((tp / total, tp / (tp + fp)))
    return pts


def fig_pr(out, data, runs, results):
    test = load_episodes(data, "test")
    fig, ax = plt.subplots(figsize=(3.35, 2.5))
    for m in METHOD_COLORS:
        if m not in results:
            continue
        pts = pr_curve(test, load_predictions(runs / "preds" / f"{m}_test.json"))
        if m == "screensense_original":  # set-valued output: one operating point
            r, p = pts[-1] if pts else (0, 0)
            ax.plot([r], [p], marker="o", markersize=7, color=METHOD_COLORS[m], label=SHORT[m],
                    markeredgecolor="white", markeredgewidth=2, linestyle="none", zorder=5)
            continue
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=METHOD_COLORS[m], linewidth=1.6,
                label=SHORT[m])
    ax.set_xlim(0, 1.02)
    ax.set_ylim(0, 1.03)
    ax.set_xlabel("Recall (cause frames)")
    ax.set_ylabel("Precision")
    clean_axes(ax, "both")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.22), ncol=2, frameon=False,
              handlelength=1.4, columnspacing=1.0)
    save(fig, out, "fig_pr")


# -------------------------------------------------------- training fig --

def fig_training(out, runs):
    rep = json.loads((runs / "reranker_report.json").read_text())
    vlm_log = runs / "vlm_lora" / "train_log.json"
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.0))
    ax = axes[0]
    curve = rep["reranker_mlp"]["loss_curve"]
    ax.plot(range(1, len(curve) + 1), curve, color=METHOD_COLORS["reranker_mlp"], linewidth=1.6)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Weighted BCE (train)")
    ax.set_title("(a) Learned line reranker (MLP)", loc="left")
    clean_axes(ax, "y")
    ax = axes[1]
    if vlm_log.is_file():
        log = json.loads(vlm_log.read_text())["log"]
        ax.plot([l["step"] for l in log], [l["loss"] for l in log], color=METHOD_COLORS["vlm_lora"],
                linewidth=1.6, marker="o", markersize=3)
        ax.set_yscale("log")
    ax.set_xlabel("Optimizer step (4 GPUs × 4 accum)")
    ax.set_ylabel("Answer-token CE (train)")
    ax.set_title("(b) Qwen2.5-VL-3B LoRA fine-tuning", loc="left")
    clean_axes(ax, "y")
    fig.tight_layout(w_pad=2.5)
    save(fig, out, "fig_training")


# ------------------------------------------------------- qualitative fig --

def crop_around(im, box, w_pad=0.55, rows=5):
    x, y, w, h = box
    left = max(0, x - 60)
    right = min(im.width, x + w + int(w_pad * w) + 60)
    top = max(0, y - rows * h * 2)
    bottom = min(im.height, y + h + rows * h * 2)
    return im.crop((left, top, right, bottom)), left, top


def fig_qualitative(out, data, runs):
    test = load_episodes(data, "test")
    ours = load_predictions(runs / "preds" / "vlm_lora_test.json")
    orig = load_predictions(runs / "preds" / "screensense_original_test.json")
    chosen = []
    for t in ("type_error", "name_error"):
        for e in test:
            r = ours.get(e.name, [])
            if e.error_type == t and r and e.is_cause(r[0]["frame"]) and r[0].get("box") \
                    and not orig.get(e.name):
                chosen.append(e)
                break
    # two columns: the query the user sees, and the frame our model retrieves.
    # (the original rules return no frame for any of the chosen episodes; stated in the caption)
    n = len(chosen)
    fig, axes = plt.subplots(n, 2, figsize=(6.9, 1.18 * n + 0.2),
                             gridspec_kw={"width_ratios": [1.55, 1.0]})
    for row, e in enumerate(chosen):
        err = Image.open(e.frame_path(e.error_index)).convert("RGB")
        lines = [l for l in e.ocr_lines(e.error_index)]
        ys = [l[2] for l in lines if any(k in l[0] for k in ("Error", "rror"))]
        y_err = max(ys) if ys else err.height // 2
        crop = err.crop((0, max(0, y_err - int(err.height * 0.17)), int(err.width * 0.72),
                         min(err.height, y_err + int(err.height * 0.04))))
        axes[row, 0].imshow(crop)
        axes[row, 0].set_ylabel(TYPE_NAMES[e.error_type], fontsize=6.5, color=INK2)
        if row == 0:
            axes[row, 0].set_title("Query: error visible to the user", fontsize=7, color=INK)
        top = ours[e.name][0]
        im = Image.open(e.frame_path(top["frame"])).convert("RGB")
        gt = e.gt_box(top["frame"])
        c, left, upper = crop_around(im, gt)
        axes[row, 1].imshow(c)
        for box, color, style in ((gt, GT_COLOR, "--"), (top["box"], PRED_COLOR, "-")):
            x, y, w, h = box
            axes[row, 1].add_patch(Rectangle((x - left - 4, y - upper - 4), w + 8, h + 8, fill=False,
                                             edgecolor=color, linewidth=1.3, linestyle=style))
        dt = int((e.captured_at(e.error_index) - e.captured_at(top["frame"])).total_seconds())
        axes[row, 1].set_title(("Top-1 earlier frame (VLM + LoRA), " if row == 0 else "") +
                               f"\N{MINUS SIGN}{dt} s", fontsize=7, color=INK)
        for ax in axes[row]:
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_edgecolor(AXIS)
                sp.set_linewidth(0.6)
    fig.text(0.5, -0.01, "solid blue = predicted line,  dashed green = annotation",
             ha="center", fontsize=6.5, color=INK2)
    fig.tight_layout(h_pad=0.5, w_pad=0.8)
    save(fig, out, "fig_qualitative")


# ----------------------------------------------------------------- tables --

TABLE_METHODS = [("random", "Random"), ("recency", "Recency (latest frame)"), ("bm25", "BM25 on OCR"),
                 ("screensense_original", "ScreenSense rules~\\cite{screensense}"),
                 ("reranker_logreg", "Learned reranker (LogReg)"), ("reranker_mlp", "Learned reranker (MLP)"),
                 ("vlm_zeroshot", "Qwen2.5-VL-3B zero-shot"), ("vlm_lora", "Qwen2.5-VL-3B + LoRA"),
                 ("hybrid", "Hybrid (MLP + VLM-LoRA)")]


def table_main(out, results):
    cols = [("top1", "Top-1"), ("top3", "Top-3"), ("mrr", "MRR"), ("loc", "Loc@.5"),
            ("precision", "P"), ("recall", "R"), ("f1", "F1")]
    present = [(k, n) for k, n in TABLE_METHODS if k in results]
    best = {c: max(results[k]["test"][c] for k, _ in present) for c, _ in cols}
    lines = [r"\begin{table*}[t]", r"\centering", r"\small",
             r"\begin{tabular}{l" + "c" * len(cols) + "}", r"\toprule",
             r"Method & " + " & ".join(n for _, n in cols) + r" \\", r"\midrule"]
    for i, (k, name) in enumerate(present):
        if k in ("reranker_logreg", "vlm_zeroshot"):
            lines.append(r"\midrule")
        cells = []
        for c, _ in cols:
            v = results[k]["test"][c]
            s = f"{v:.1f}"
            cells.append(rf"\textbf{{{s}}}" if abs(v - best[c]) < 1e-9 else s)
        lines.append(f"{name} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}",
              r"\caption{Cause-frame retrieval and line localization on the ScreenSense-Bench test split "
              r"(72 episodes, 380 candidate frames). Top-$k$/MRR: rank of the first frame that shows the "
              r"causing line. Loc@.5: top-1 frame is correct and its highlighted box has IoU$\geq$0.5 with "
              r"the labelled line. P/R/F1: frame-level classification at the threshold that maximises F1 on "
              r"validation.}", r"\label{tab:main}", r"\end{table*}"]
    (out / "tab_main.tex").write_text("\n".join(lines) + "\n")


def table_per_type(out, results):
    present = [(k, n) for k, n in TABLE_METHODS if k in results and k not in ("random", "recency")]
    short = {"missing_file": "File", "missing_module": "Module", "key_error": "Key",
             "value_error": "Value", "type_error": "Type", "name_error": "Name",
             "attribute_error": "Attr.", "node_module": "Node"}
    lines = [r"\begin{table}[t]", r"\centering", r"\setlength{\tabcolsep}{3pt}", r"\footnotesize",
             r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{l" + "c" * len(TYPES) + "}", r"\toprule",
             "Method & " + " & ".join(short[t] for t in TYPES) + r" \\", r"\midrule"]
    for k, name in present:
        by = results[k]["test"]["top1_by_type"]
        lines.append(name.replace("~\\cite{screensense}", "") + " & " +
                     " & ".join(f"{by.get(t, 0):.0f}" for t in TYPES) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}",
              r"\caption{Top-1 accuracy (\%) per error type on test (9 episodes each).}",
              r"\label{tab:pertype}", r"\end{table}"]
    (out / "tab_per_type.tex").write_text("\n".join(lines) + "\n")


def table_ablation(out, runs):
    path = runs / "ablation.json"
    if not path.is_file():
        return
    abl = json.loads(path.read_text())
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lcccc}", r"\toprule",
             r"Variant & Top-1 & MRR & Loc@.5 & F1 \\", r"\midrule"]
    for name, r in abl["results"].items():
        lines.append(f"{name} & {r['top1']:.1f} & {r['mrr']:.1f} & {r['loc']:.1f} & {r['f1']:.1f}" + r" \\")
        if name == "Full model":
            lines.append(r"\midrule")
    lines += [r"\bottomrule", r"\end{tabular}}",
              rf"\caption{{Ablation of the learned reranker on test (mean of {abl['seeds']} seeds). "
              r"Each row removes one feature group; the last row keeps raw Tesseract fragments "
              r"instead of merging them into text rows.}", r"\label{tab:ablation}", r"\end{table}"]
    (out / "tab_ablation.tex").write_text("\n".join(lines) + "\n")


def table_dataset(out, data):
    rows = []
    for split in ("train", "val", "test"):
        eps = load_episodes(data, split)
        frames = sum(len(e.label["frames"]) for e in eps)
        cand = sum(len(e.candidates) for e in eps)
        causes = sum(sum(f["is_cause"] for f in e.label["frames"]) for e in eps)
        retina = 100 * sum(e.label["render"]["scale"] == 2 for e in eps) / len(eps)
        rows.append((split, len(eps), frames, cand, causes, frames / len(eps), retina))
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r"Split & Episodes & Frames & Candidates & Cause fr. & Fr./ep. & 2$\times$ (\%) \\",
             r"\midrule"]
    for s, n, f, c, k, avg, ret in rows:
        lines.append(f"{s} & {n} & {f} & {c} & {k} & {avg:.1f} & {ret:.0f}" + r" \\")
    tot = [sum(r[i] for r in rows) for i in range(1, 5)]
    lines.append(r"\midrule")
    lines.append(f"total & {tot[0]} & {tot[1]} & {tot[2]} & {tot[3]} & {tot[1] / tot[0]:.1f} & --" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}",
              r"\caption{ScreenSense-Bench statistics. 8 error types $\times$ 40 episodes, stratified "
              r"25/6/9 per type into train/val/test. Candidates are the frames recorded before the error "
              r"frame; cause frames show the line that introduced the bug.}",
              r"\label{tab:dataset}", r"\end{table}"]
    (out / "tab_dataset.tex").write_text("\n".join(lines) + "\n")


def table_hparams(out, runs):
    rep = json.loads((runs / "reranker_report.json").read_text())
    cfg = rep["reranker_mlp"]["config"]
    vlm = runs / "vlm_lora" / "train_log.json"
    va = json.loads(vlm.read_text())["args"] if vlm.is_file() else {}
    n_ex = json.loads(vlm.read_text())["examples"] if vlm.is_file() else "--"
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\begin{tabular}{@{}l>{\raggedright\arraybackslash}p{0.68\columnwidth}@{}}", r"\toprule",
             r"\multicolumn{2}{l}{\textbf{Learned line reranker}} \\",
             r"Input & 20 line/frame features (Sec.~\ref{sec:method}) \\",
             rf"Architecture & MLP $20\to{cfg['hidden']}\to{cfg['hidden']}\to1$, ReLU, dropout 0.1 \\",
             r"Loss & BCE with positive weight $=\#\mathrm{neg}/\#\mathrm{pos}$ \\",
             rf"Optimizer & AdamW, lr {cfg['lr']}, wd {cfg['weight_decay']}, {cfg['epochs']} epochs, batch 512 \\",
             r"Selection & grid over hidden $\{0,32,64\}$, lr, wd; best val Top-1 \\",
             r"\midrule", r"\multicolumn{2}{l}{\textbf{Qwen2.5-VL-3B-Instruct + LoRA}} \\",
             rf"LoRA & rank {va.get('rank', 16)}, $\alpha={2 * va.get('rank', 16)}$, dropout 0.05, LLM q/k/v/o/gate/up/down \\",
             r"Frozen & vision encoder (fp32), LLM base weights (fp16) \\",
             r"Loss & cross-entropy on answer tokens (``yes\textbackslash n$<$line$>$'' / ``no'') \\",
             rf"Data & {n_ex} examples: positives $\times$2, 3 hard negatives per episode \\",
             rf"Optimizer & AdamW, lr {va.get('lr', 1e-4)}, cosine, {va.get('warmup', 10)} warm-up steps, {va.get('epochs', 2)} epochs \\",
             rf"Batch & 4 GPUs $\times$ {va.get('accum', 4)} grad.\ accumulation (Quadro RTX 5000, 16\,GB) \\",
             r"Image & $\leq 1024\cdot28^2$ pixels ($\approx$1.2k tokens) \\",
             r"\bottomrule", r"\end{tabular}",
             r"\caption{Training details and hyper-parameters.}", r"\label{tab:hparams}", r"\end{table}"]
    (out / "tab_hparams.tex").write_text("\n".join(lines) + "\n")


def write_numbers(out, results, runs):
    """LaTeX macros for every number quoted in the paper text."""
    names = {"random": "Random", "recency": "Recency", "bm25": "Bmtf", "screensense_original": "Rules",
             "reranker_logreg": "Logreg", "reranker_mlp": "Mlp", "vlm_zeroshot": "Zs",
             "vlm_lora": "Lora", "hybrid": "Hybrid"}
    metrics = {"top1": "TopOne", "top3": "TopThree", "mrr": "Mrr", "loc": "Loc", "line": "Line",
               "precision": "Prec", "recall": "Rec", "f1": "Fone"}
    lines = ["% generated by benchmark/make_paper_assets.py"]
    for key, short in names.items():
        if key not in results:
            continue
        for m, ms in metrics.items():
            lines.append(rf"\newcommand{{\Num{short}{ms}}}{{{results[key]['test'][m]:.1f}}}")
    for path, prefix in ((runs / "ablation.json", "Abl"),):
        if path.is_file():
            abl = json.loads(path.read_text())["results"]
            tags = {"Full model": "Full", "w/o rule features": "NoRule", "w/o fuzzy matching": "NoFuzzy",
                    "w/o error-identifier overlap": "NoIdent", "w/o frame context": "NoFrame",
                    "w/o line syntax": "NoSyntax", "w/o row grouping (boxes)": "NoRows"}
            for name, tag in tags.items():
                if name in abl:
                    for m in ("top1", "loc", "f1"):
                        lines.append(rf"\newcommand{{\{prefix}{tag}{metrics[m]}}}{{{abl[name][m]:.1f}}}")
    ocr = out / "ocr_quality.json"
    if ocr.is_file():
        q = json.loads(ocr.read_text())["All"]
        lines += [rf"\newcommand{{\OcrCharAcc}}{{{q['char_acc']:.1f}}}",
                  rf"\newcommand{{\OcrExact}}{{{q['exact']:.1f}}}",
                  rf"\newcommand{{\OcrQuotes}}{{{q['quotes_kept']:.1f}}}"]
    hyb = runs / "hybrid.json"
    if hyb.is_file():
        lines.append(rf"\newcommand{{\HybridWeight}}{{{json.loads(hyb.read_text())['weight']:.1f}}}")
    log = runs / "vlm_lora" / "train_log.json"
    if log.is_file():
        t = json.loads(log.read_text())
        lines.append(rf"\newcommand{{\LoraExamples}}{{{t['examples']}}}")
        lines.append(rf"\newcommand{{\LoraMinutes}}{{{round(t['log'][-1]['elapsed_s'] / 60)}}}")
    (out / "numbers.tex").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    parser.add_argument("--out", type=Path, default=Path("paper_assets"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    results = json.loads((args.runs / "results.json").read_text())
    fig_method(args.out)
    fig_dataset(args.out, args.data)
    fig_per_type(args.out, results)
    fig_pr(args.out, args.data, args.runs, results)
    fig_training(args.out, args.runs)
    if (args.runs / "preds" / "vlm_lora_test.json").is_file():
        fig_qualitative(args.out, args.data, args.runs)
    table_main(args.out, results)
    table_per_type(args.out, results)
    table_ablation(args.out, args.runs)
    table_dataset(args.out, args.data)
    table_hparams(args.out, args.runs)
    write_numbers(args.out, results, args.runs)
    print("wrote", sorted(p.name for p in args.out.iterdir()))


if __name__ == "__main__":
    main()
