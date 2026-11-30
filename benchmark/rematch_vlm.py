"""Recompute VLM highlight boxes from the saved copied lines (no GPU needed).

Used after changing OCR row grouping: the VLM's ranking and copied text are
unchanged, only the mapping from copied text to an OCR row box is redone.

    python -m benchmark.rematch_vlm --names vlm_zeroshot vlm_lora
"""

import argparse
from pathlib import Path

from benchmark.common import load_episodes, load_predictions, save_predictions
from benchmark.vlm import match_line


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--runs", type=Path, default=Path("benchmark_runs"))
    parser.add_argument("--names", nargs="+", default=["vlm_zeroshot", "vlm_lora"])
    args = parser.parse_args()
    for split in ("val", "test"):
        episodes = {e.name: e for e in load_episodes(args.data, split)}
        for name in args.names:
            path = args.runs / "preds" / f"{name}_{split}.json"
            preds = load_predictions(path)
            for ep, ranking in preds.items():
                top = ranking[0]
                if "copied" in top:
                    top["box"] = match_line(top["copied"], episodes[ep].ocr_lines(top["frame"]))
            save_predictions(path, preds)
            print("rematched", path.name)


if __name__ == "__main__":
    main()
