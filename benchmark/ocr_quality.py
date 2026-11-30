"""How well does Tesseract read the causing line? (explains rule-based failures)

    python -m benchmark.ocr_quality --data benchmark_data --out paper_assets
"""

from __future__ import annotations

import argparse
import json
from difflib import SequenceMatcher
from pathlib import Path

from benchmark.common import load_episodes, text_rows


def levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--out", type=Path, default=Path("paper_assets"))
    args = parser.parse_args()
    rows = []
    for split in ("train", "val", "test"):
        for e in load_episodes(args.data, split):
            gt = e.label["cause_line_text"]
            f = next(i for i in e.candidates if e.is_cause(i))
            best = max(text_rows(e.ocr_lines(f)),
                       key=lambda r: SequenceMatcher(None, r[0], gt).ratio(), default=["", 0, 0, 0, 0])
            text = best[0]
            quotes_gt = sum(c in "'\"" for c in gt)
            r = e.label["render"]
            rows.append({
                "cer": levenshtein(text, gt) / max(len(gt), 1),
                "exact": text == gt,
                "quotes_kept": quotes_gt == 0 or sum(c in "'\"" for c in text) == quotes_gt,
                "group_dark": r["theme"] in ("dark", "monokai"),
                "scale": r["scale"],
            })
    def agg(sel):
        sub = [r for r in rows if sel(r)]
        return {"n": len(sub), "char_acc": 100 * (1 - sum(min(r["cer"], 1) for r in sub) / len(sub)),
                "exact": 100 * sum(r["exact"] for r in sub) / len(sub),
                "quotes_kept": 100 * sum(r["quotes_kept"] for r in sub) / len(sub)}
    groups = {"All": lambda r: True, "Light themes": lambda r: not r["group_dark"],
              "Dark themes": lambda r: r["group_dark"], "1x scale": lambda r: r["scale"] == 1,
              "2x (Retina) scale": lambda r: r["scale"] == 2}
    result = {k: agg(v) for k, v in groups.items()}
    for k, v in result.items():
        print(f"{k:<18} n={v['n']:<4} char acc={v['char_acc']:.1f}  exact line={v['exact']:.1f}  "
              f"straight quotes kept={v['quotes_kept']:.1f}")
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lrccc}", r"\toprule",
             r"Subset & $n$ & Char.\ acc. & Exact line & Quotes kept \\", r"\midrule"]
    for k, v in result.items():
        lines.append(f"{k} & {v['n']} & {v['char_acc']:.1f} & {v['exact']:.1f} & {v['quotes_kept']:.1f}" + r" \\")
        if k == "All":
            lines.append(r"\midrule")
    lines += [r"\bottomrule", r"\end{tabular}}",
              r"\caption{Tesseract reading of the labelled causing line (best-matching OCR row; all 320 "
              r"episodes). ``Quotes kept'': straight quotes survive OCR, which the original rules require.}",
              r"\label{tab:ocr}", r"\end{table}"]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "tab_ocr.tex").write_text("\n".join(lines) + "\n")
    (args.out / "ocr_quality.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
