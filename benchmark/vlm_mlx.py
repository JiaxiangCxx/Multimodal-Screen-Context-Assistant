"""On-device inference on Apple silicon with MLX: the same scoring and grounding as benchmark/vlm.py.

A LoRA-fine-tuned model is merged into its base (python -m benchmark.vlm export) and converted to
4-bit MLX weights on the GPU server (mlx_vlm convert -q --q-bits 4). This script then runs it locally:

    .venv-vlm/bin/python -m benchmark.vlm_mlx --model ondevice_models/qwen25vl3b_lora_mlx4 \
        --name vlm_lora_qwen25vl3b_mlx4 --split test --prefilter reranker_mlp --topk 3

Every candidate frame is scored (so the full ranking is comparable with the server run). With
--prefilter, the predictions of a cascade are written as well: the prefilter keeps its top-k frames,
only those are scored by the VLM, and the latency of the cascade counts only those k frames.

Each frame is timed in two parts: the vision encoder (independent of the error, so the app could run it
at capture time and keep the visual tokens) and the language-model pass that reads the error.
MLX's buffer cache is disabled by default: on an 8 GB Mac it otherwise grows until macOS swaps,
which made the vision encoder ~10x slower in our first runs.

Outputs: RUNS/preds/NAME_SPLIT.json, RUNS/preds/NAME_topK_SPLIT.json and
RUNS/ondevice/NAME_SPLIT.json (per-frame times, peak memory, model size, machine).
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import time
from pathlib import Path

import mlx.core as mx
from mlx_vlm import generate, load
from mlx_vlm.utils import prepare_inputs

from benchmark.common import load_episodes, load_predictions, save_predictions
from benchmark.vlm_common import PROMPT, error_tail, load_image, match_line


def dir_size_gb(path):
    return sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file()) / 1e9


def machine():
    info = {"platform": platform.platform(), "python": platform.python_version(), "mlx": mx.__version__}
    try:
        info["chip"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                      capture_output=True, text=True).stdout.strip()
        info["memory_gb"] = int(subprocess.run(["sysctl", "-n", "hw.memsize"],
                                               capture_output=True, text=True).stdout) / 2**30
    except (OSError, ValueError):
        pass
    return info


class Scorer:
    def __init__(self, path):
        self.model, self.processor = load(path)
        if getattr(self.processor, "chat_template", None) is None:  # mlx-vlm's SmolVLM processor skips it
            self.processor.chat_template = (Path(path) / "chat_template.jinja").read_text()
        self.tok = getattr(self.processor, "tokenizer", self.processor)
        self.yes = self.tok.encode("yes", add_special_tokens=False)[0]
        self.no = self.tok.encode("no", add_special_tokens=False)[0]

    def prompt(self, error):
        messages = [{"role": "user", "content": [
            {"type": "image"}, {"type": "text", "text": PROMPT.format(error=error)}]}]
        return self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def _reset_rope(self):
        lm = getattr(self.model, "language_model", self.model)
        for attr in ("_position_ids", "_rope_deltas"):
            if hasattr(lm, attr):
                setattr(lm, attr, None)

    def score(self, image, error):
        """logit(yes) - logit(no) for the first answer token, plus (vision s, language-model s)."""
        inputs = prepare_inputs(self.processor, images=[image], prompts=[self.prompt(error)])
        extra = {k: v for k, v in inputs.items() if k not in ("input_ids", "pixel_values", "attention_mask")}
        self._reset_rope()
        t0 = time.perf_counter()
        feats = self.model.get_input_embeddings(inputs["input_ids"], inputs["pixel_values"], **extra)
        mx.eval(feats.inputs_embeds)
        t1 = time.perf_counter()
        self.model.get_input_embeddings = lambda *a, **k: feats  # the forward pass reuses these features
        try:
            out = self.model(inputs["input_ids"], pixel_values=inputs["pixel_values"],
                             mask=inputs["attention_mask"], logits_to_keep=1, **extra)
        finally:
            del self.model.get_input_embeddings
        logits = getattr(out, "logits", out)[0, -1].astype(mx.float32)
        s = logits[self.yes] - logits[self.no]
        mx.eval(s)
        t2 = time.perf_counter()
        mx.clear_cache()
        return float(s.item()), t1 - t0, t2 - t1

    def copy_line(self, image, error, max_tokens=48):
        self._reset_rope()
        result = generate(self.model, self.processor, self.prompt(error) + "yes\n", image=[image],
                          max_tokens=max_tokens, temperature=0.0, verbose=False)
        mx.clear_cache()
        return getattr(result, "text", result)


def ranked(rows):
    return sorted(rows, key=lambda r: (-r["score"], -r["frame"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--split", default="test")
    parser.add_argument("--data", default="benchmark_data")
    parser.add_argument("--runs", default="benchmark_runs")
    parser.add_argument("--prefilter", default=None, help="prediction name used as prefilter, e.g. reranker_mlp")
    parser.add_argument("--topk", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None, help="first N episodes only (smoke test)")
    parser.add_argument("--per-type", type=int, default=None, help="first N episodes of each error type")
    parser.add_argument("--cache-limit-gb", type=float, default=0.0)
    args = parser.parse_args()

    mx.set_cache_limit(int(args.cache_limit_gb * 1e9))
    runs = Path(args.runs)
    episodes = load_episodes(Path(args.data), args.split)[:args.limit]
    if args.per_type:
        seen = {}
        episodes = [e for e in episodes if seen.setdefault(e.error_type, []).append(e) or
                    len(seen[e.error_type]) <= args.per_type]
    pre = load_predictions(runs / "preds" / f"{args.prefilter}_{args.split}.json") if args.prefilter else None

    mx.reset_peak_memory()
    t0 = time.perf_counter()
    scorer = Scorer(args.model)
    load_s = time.perf_counter() - t0
    mx.eval(scorer.model.parameters())
    weights_gb = mx.get_active_memory() / 1e9

    full, cascade, timing = {}, {}, []
    start = time.perf_counter()
    for n, e in enumerate(episodes, 1):
        error = error_tail(e.error_text)
        rows, vision_s, lm_s = [], {}, {}
        for f in e.candidates:
            score, vision_s[f], lm_s[f] = scorer.score(load_image(e.frame_path(f)), error)
            rows.append({"frame": f, "score": score, "box": None})
        frame_s = {f: vision_s[f] + lm_s[f] for f in vision_s}
        rows = ranked(rows)
        copies = {}

        def ground(frame):
            if frame not in copies:
                t = time.perf_counter()
                text = scorer.copy_line(load_image(e.frame_path(frame)), error)
                copies[frame] = (text.strip(), match_line(text, e.ocr_lines(frame)), time.perf_counter() - t)
            return copies[frame]

        copied, box, copy_s = ground(rows[0]["frame"])
        rows[0].update(box=box, copied=copied)
        full[e.name] = rows
        # "cached": visual features computed at capture time, so only the language model runs at error time
        # (the copy step re-encodes the image inside mlx_vlm.generate; that vision time is subtracted).
        entry = {"episode": e.name, "frames": len(rows), "frame_s": [frame_s[r["frame"]] for r in rows],
                 "vision_s": [vision_s[r["frame"]] for r in rows], "lm_s": [lm_s[r["frame"]] for r in rows],
                 "copy_s": copy_s, "full_s": sum(frame_s.values()) + copy_s,
                 "full_cached_s": sum(lm_s.values()) + max(0.0, copy_s - vision_s[rows[0]["frame"]])}

        if pre is not None:
            kept = [r["frame"] for r in pre[e.name][:args.topk]]
            by_frame = {r["frame"]: r["score"] for r in rows}
            top = ranked([{"frame": f, "score": by_frame[f], "box": None} for f in kept])
            floor = min(r["score"] for r in top) - 100.0
            rest = [{"frame": r["frame"], "score": floor - k, "box": None}
                    for k, r in enumerate(pre[e.name][args.topk:])]
            copied, box, copy_s_k = ground(top[0]["frame"])
            top[0].update(box=box, copied=copied)
            cascade[e.name] = top + rest
            entry["cascade_s"] = sum(frame_s[f] for f in kept) + copy_s_k
            entry["cascade_cached_s"] = (sum(lm_s[f] for f in kept)
                                         + max(0.0, copy_s_k - vision_s[top[0]["frame"]]))
        timing.append(entry)
        if n % 10 == 0 or n == len(episodes):
            print(f"{n}/{len(episodes)} {time.perf_counter() - start:.0f}s "
                  f"peak {mx.get_peak_memory() / 1e9:.2f} GB", flush=True)

    suffix = f"_top{args.topk}" if pre is not None else ""
    save_predictions(runs / "preds" / f"{args.name}_{args.split}.json", full)
    if pre is not None:
        save_predictions(runs / "preds" / f"{args.name}{suffix}_{args.split}.json", cascade)
    frames = [s for t in timing for s in t["frame_s"]]

    def mean(key):
        vals = [t[key] for t in timing if key in t]
        return sum(vals) / len(vals) if vals else None

    def median(key):
        vals = sorted(v for t in timing for v in t[key])
        return vals[len(vals) // 2]
    report = {
        "model": args.model, "name": args.name, "split": args.split, "episodes": len(episodes),
        "prefilter": args.prefilter, "topk": args.topk if pre is not None else None,
        "disk_gb": dir_size_gb(args.model), "weights_gb": weights_gb,
        "peak_memory_gb": mx.get_peak_memory() / 1e9, "load_s": load_s,
        "median_frame_s": median("frame_s"), "mean_frame_s": sum(frames) / len(frames),
        "median_vision_s": median("vision_s"), "median_lm_s": median("lm_s"),
        "mean_copy_s": mean("copy_s"),
        "mean_full_s": mean("full_s"), "mean_full_cached_s": mean("full_cached_s"),
        "mean_cascade_s": mean("cascade_s"), "mean_cascade_cached_s": mean("cascade_cached_s"),
        "machine": machine(), "episodes_timing": timing,
    }
    out = runs / "ondevice" / f"{args.name}_{args.split}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k not in ("episodes_timing", "machine")}, indent=2))


if __name__ == "__main__":
    main()
