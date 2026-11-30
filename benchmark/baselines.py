"""Non-learned methods: random, recency, BM25 and the original ScreenSense.

    python -m benchmark.baselines --data benchmark_data --out benchmark_runs/preds
"""

from __future__ import annotations

import argparse
import math
import random
import re
from collections import Counter
from pathlib import Path

from benchmark.common import QUESTION, load_episodes, save_predictions

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{2,}")


def tokens(text):
    return [t.lower().strip(".") for t in TOKEN.findall(text or "")]


def best_line_box(lines, query_tokens):
    best, best_score = None, 0
    for text, x, y, w, h in lines:
        score = len(set(tokens(text)) & query_tokens)
        if score > best_score:
            best, best_score = [x, y, w, h], score
    return best


def random_baseline(episodes, seed):
    rng = random.Random(seed)
    preds = {}
    for e in episodes:
        order = e.candidates[:]
        rng.shuffle(order)
        preds[e.name] = [{"frame": f, "score": float(len(order) - k),
                          "box": (e.ocr_lines(f)[0][1:] if e.ocr_lines(f) else None)}
                         for k, f in enumerate(order)]
    return preds


def recency(episodes):
    preds = {}
    for e in episodes:
        q = set(tokens(e.error_text))
        preds[e.name] = [{"frame": f, "score": float(f), "box": best_line_box(e.ocr_lines(f), q)}
                         for f in reversed(e.candidates)]
    return preds


def bm25(episodes, k1=1.5, b=0.75):
    docs = [(e, f, tokens(e.ocr_text(f))) for e in episodes for f in e.candidates]
    n = len(docs)
    df = Counter(t for _, _, toks in docs for t in set(toks))
    avg = sum(len(t) for _, _, t in docs) / max(n, 1)
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    preds = {}
    for e in episodes:
        query = set(tokens(e.error_text))
        scored = []
        for f in e.candidates:
            toks = tokens(e.ocr_text(f))
            tf = Counter(toks)
            score = sum(idf.get(t, 0) * tf[t] * (k1 + 1) /
                        (tf[t] + k1 * (1 - b + b * len(toks) / avg)) for t in query if t in tf)
            scored.append({"frame": f, "score": score, "box": best_line_box(e.ocr_lines(f), query)})
        preds[e.name] = sorted(scored, key=lambda r: (-r["score"], -r["frame"]))
    return preds


def screensense_original(episodes):
    """The repository's causal retrieval, unchanged (OCR served from the cache)."""
    import src.causal_retrieval as cr

    cache = {}
    for e in episodes:
        for f in range(len(e.label["frames"])):
            cache[str(e.frame_path(f).resolve())] = (
                e.ocr_text(f), [tuple(line) for line in e.ocr_lines(f)])
    original_ocr = cr.ocr_boxes
    cr.ocr_boxes = lambda path: cache.get(str(Path(path).resolve())) or original_ocr(path)

    class NoMemory:  # keep the benchmark folders read-only
        def __init__(self, *_):
            pass

        def prune(self):
            pass

        def get(self, _):
            return None

        def identify(self, _):
            return None, None

        def put(self, *_, **__):
            return True

    cr.CausalMemory = NoMemory
    preds = {}
    for e in episodes:
        current = {"captured_at": e.captured_at(e.error_index).isoformat(),
                   "ocr_text": e.error_text}
        candidates, _ = cr.retrieve(e.session, e.session.parent, current, QUESTION,
                                    authorized=lambda: True)
        index = {str(e.frame_path(f).resolve()): f for f in e.candidates}
        ranking = []
        for score, _, path, _, matching in candidates:
            best = max(matching, key=lambda box: cr.causal_line(box[0], e.error_text))
            ranking.append({"frame": index[str(Path(path).resolve())], "score": float(score),
                            "box": list(best[1:])})
        preds[e.name] = ranking
    cr.ocr_boxes = original_ocr
    return preds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--out", type=Path, default=Path("benchmark_runs/preds"))
    args = parser.parse_args()
    for split in ("val", "test"):
        episodes = load_episodes(args.data, split)
        for name, fn in [("random", lambda eps: random_baseline(eps, 0)),
                         ("recency", recency), ("bm25", bm25),
                         ("screensense_original", screensense_original)]:
            save_predictions(args.out / f"{name}_{split}.json", fn(episodes))
            print(f"{split}: {name} done", flush=True)


if __name__ == "__main__":
    main()
