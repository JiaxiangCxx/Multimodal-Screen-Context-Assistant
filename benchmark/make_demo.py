"""Export a few test episodes and the predictions of each method for the web demo (docs/index.html).

    python -m benchmark.make_demo            # writes docs/demo/episodes.js and docs/demo/frames/

One episode per error type where the fine-tuned VLM is right and our first-version rules are not (when such an
episode exists), plus one episode where the VLM finds the right screenshot but misplaces the box. Only our
own rendered ScreenSense-Bench frames are exported; nothing is re-run, the page replays saved predictions.
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from PIL import Image

from benchmark.common import iou, load_episodes, load_predictions

METHODS = [
    ("screensense_original", "First-version rules", "Our first version: hand-written text rules over OCR"),
    ("bm25", "BM25 text search", "Ranks screenshots by words shared with the error"),
    ("reranker_mlp", "Line reranker (ours)", "Small network over 20 clues per OCR line"),
    ("vlm_lora", "Qwen2.5-VL-3B + LoRA", "Fine-tuned vision-language model, GPU server"),
    ("vlm_lora_qwen3vl2b_mlx4_top3", "Qwen3-VL-2B, 4-bit on a Mac",
     "Same recipe, compressed to 4 bits, run on an 8 GB MacBook (top-3 prefilter)"),
]
TYPE_LABEL = {"missing_file": "FileNotFoundError", "missing_module": "ModuleNotFoundError",
              "key_error": "KeyError", "value_error": "ValueError", "type_error": "TypeError",
              "name_error": "NameError", "attribute_error": "AttributeError",
              "node_module": "Node.js: Cannot find module"}


def verdict(e, ranking):
    if not ranking:
        return {"frame": None, "box": None, "copied": None, "right_frame": False, "right_line": False}
    top = ranking[0]
    f = top["frame"]
    right = e.is_cause(f)
    return {"frame": f, "box": top.get("box"), "copied": (top.get("copied") or "").split("\n")[0] or None,
            "right_frame": right, "right_line": right and iou(top.get("box"), e.gt_box(f)) >= 0.5}


def export(e, preds, out, failure=False):
    times = [datetime.fromisoformat(f["captured_at"]) for f in e.metadata["frames"]]
    t_err = times[e.error_index]
    dest = out / "frames" / e.name
    dest.mkdir(parents=True, exist_ok=True)
    frames = []
    for i in list(e.candidates) + [e.error_index]:
        shutil.copy(e.frame_path(i), dest / Path(e.frame_file(i)).name)
        frames.append({"src": f"demo/frames/{e.name}/{Path(e.frame_file(i)).name}",
                       "t": round((times[i] - t_err).total_seconds()),
                       "is_cause": e.is_cause(i), "gt_box": e.gt_box(i),
                       "what": e.label["frames"][i].get("content", "")})
    size = Image.open(e.frame_path(e.error_index)).size
    return {"name": e.name, "error_type": e.error_type, "type_label": TYPE_LABEL[e.error_type],
            "error_message": e.label["error_message"], "command": e.label.get("command", ""),
            "cause_line": e.label["cause_line_text"], "cause_file": e.label.get("cause_file", ""),
            "size": list(size), "frames": frames, "failure": failure,
            "methods": {k: verdict(e, preds[k].get(e.name, [])) for k, _, _ in METHODS}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="benchmark_data")
    p.add_argument("--runs", default="benchmark_runs")
    p.add_argument("--out", default="docs/demo")
    args = p.parse_args()
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    episodes = load_episodes(Path(args.data), "test")
    preds = {k: load_predictions(Path(args.runs) / "preds" / f"{k}_test.json") for k, _, _ in METHODS}

    def v(e, k):
        return verdict(e, preds[k].get(e.name, []))

    chosen = []
    for t in TYPE_LABEL:
        pool = [e for e in episodes if e.error_type == t
                and v(e, "vlm_lora")["right_line"] and v(e, "vlm_lora_qwen3vl2b_mlx4_top3")["right_line"]]
        contrast = [e for e in pool if not v(e, "screensense_original")["right_frame"]]
        if pool:
            chosen.append(export((contrast or pool)[0], preds, out))
    misses = [e for e in episodes if v(e, "vlm_lora")["right_frame"] and not v(e, "vlm_lora")["right_line"]]
    if misses:
        chosen.append(export(misses[0], preds, out, failure=True))

    answers = out.parent / "demo_explanations.json"   # Step 2 answers saved by benchmark.demo_explain
    if answers.exists():
        saved = json.loads(answers.read_text())
        for c in chosen:
            if c["name"] in saved:
                a = saved[c["name"]]
                c["explanation"] = {"answer": a["answer"], "model": a["model"], "date": a["date"],
                                    "screenshot": a["screenshot"]}

    def pct(k, field):
        return round(100 * sum(v(e, k)[field] for e in episodes) / len(episodes), 1)

    meta = {"methods": [{"key": k, "label": lab, "about": about,
                         "top1": pct(k, "right_frame"), "loc": pct(k, "right_line")} for k, lab, about in METHODS],
            "test_episodes": len(episodes)}
    print({m["key"]: (m["top1"], m["loc"]) for m in meta["methods"]})
    (out / "episodes.js").write_text("window.DEMO = " + json.dumps({"meta": meta, "episodes": chosen}) + ";\n")
    print(f"exported {len(chosen)} episodes to {out}")
    for c in chosen:
        print(c["name"], {k: (m["frame"], m["right_frame"], m["right_line"]) for k, m in c["methods"].items()})


if __name__ == "__main__":
    main()
