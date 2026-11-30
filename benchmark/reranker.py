"""Learned line-level reranker (MLP, BCE loss) for causal error localization.

Every OCR line of every candidate frame gets a feature vector describing how it
relates to the current error text. A small MLP predicts P(line is the cause);
a frame's score is the max over its lines and the arg-max line is highlighted.
Hyper-parameters are selected on the validation split (Top-1, then MRR).

    python -m benchmark.reranker --data benchmark_data --out benchmark_runs
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import torch
from torch import nn

from benchmark.common import iou, line_hit, load_episodes, row_box, save_predictions, summarize
from src.causal_reasoning import classify_evidence
from src.causal_retrieval import query_similarity, rank, terms

STOP = {"traceback", "most", "recent", "call", "last", "file", "line", "module", "error",
        "errno", "the", "not", "defined", "object", "has", "attribute", "did", "you", "mean",
        "such", "directory", "named", "cannot", "find", "require", "stack", "code", "with",
        "for", "self", "return", "import", "from", "python", "main", "node", "internal",
        "modules", "loader", "throw", "err", "invalid", "literal", "base", "could", "convert",
        "string", "float", "int", "str", "interpreted", "integer", "home", "users", "usr",
        "lib", "site", "packages", "workspace", "dev", "projects", "code", "alex", "sam",
        "lee", "user", "macbook"}
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
QUOTED = re.compile(r"['\"‘’“”`]([^'\"‘’“”`]{2,60})['\"‘’“”`]")
ASSIGN = re.compile(r"\b([A-Za-z_][\w.]*)\s*=(?!=)")
FEATURES = ["rule_cause", "rule_error", "rule_trigger", "is_assign", "is_import",
            "exact_quoted", "fuzzy_quoted", "near_miss", "lhs_in_error", "lhs_fuzzy",
            "overlap_ratio", "overlap_count", "line_len", "is_comment", "has_quote",
            "lhs_upper", "frame_traceback", "frame_recency", "frame_rank", "frame_sim"]


def error_keys(error_text):
    lines = [l for l in error_text.splitlines() if l.strip()]
    tail = " ".join(l for l in lines if re.search(r"Error|error|Exception|Cannot find", l)) \
        or " ".join(lines[-2:])
    quoted = {q.strip().lower() for q in QUOTED.findall(tail)}
    quoted |= {q.split("/")[-1] for q in quoted if "/" in q}
    idents = {t.lower() for t in IDENT.findall(error_text)} - STOP
    return quoted, idents


def line_features(text, error_text, quoted, idents, frame_ctx):
    a = classify_evidence(text, error_text)
    lower = text.lower()
    toks = {t.lower() for t in IDENT.findall(text)}
    words = set(re.findall(r"[\w./-]{3,}", lower))
    exact = any(q in lower for q in quoted)
    fuzzy = max((SequenceMatcher(None, q, w).ratio() for q in quoted for w in words
                 if abs(len(q) - len(w)) <= 3), default=0.0)
    m = ASSIGN.search(text)
    lhs = m.group(1).split(".")[-1].lower() if m else ""
    lhs_fuzzy = max((SequenceMatcher(None, lhs, i).ratio() for i in idents
                     if lhs and abs(len(i) - len(lhs)) <= 3), default=0.0)
    overlap = toks & idents
    return [
        a.score / 100 if a.role == "possible_cause" else 0.0,
        float(a.role == "error"),
        float(a.role == "possible_trigger"),
        float(bool(m)),
        float(bool(re.search(r"\b(import|require|from)\b", text))),
        float(exact),
        fuzzy,
        float(0.75 <= fuzzy < 1.0),
        float(bool(lhs) and lhs in idents),
        lhs_fuzzy,
        len(overlap) / (1 + len(toks)),
        min(len(overlap), 5) / 5,
        min(len(text), 120) / 120,
        float(text.lstrip().startswith(("#", "//"))),
        float(bool(re.search(r"['\"`]", text))),
        float(bool(lhs) and m.group(1).split(".")[-1].isupper()),
        *frame_ctx,
    ]


def episode_rows(e):
    """Yield (frame, box, features, label) for every OCR line of every candidate."""
    quoted, idents = error_keys(e.error_text)
    query = f"{e.error_text}\n"
    weights = terms(query)
    n = len(e.candidates)
    rows = []
    for f in e.candidates:
        lines = e.ocr_lines(f)
        text = e.ocr_text(f)
        traceback = float(any(classify_evidence(l[0], e.error_text).role == "error" for l in lines))
        ctx = [traceback, (n - 1 - f) / max(n - 1, 1), min(rank(text, weights), 20) / 20,
               query_similarity(text, query)]
        gt = e.gt_box(f) if e.is_cause(f) else None
        for line_text, x, y, w, h in lines:
            box = [x, y, w, h]
            label = float(gt is not None and line_hit(box, gt))
            rows.append((f, box, line_features(line_text, e.error_text, quoted, idents, ctx), label))
    return rows


def build(episodes):
    data = []
    for e in episodes:
        rows = episode_rows(e)
        data.append((e, rows))
    return data


class MLP(nn.Module):
    def __init__(self, dim, hidden):
        super().__init__()
        self.net = (nn.Linear(dim, 1) if hidden == 0 else
                    nn.Sequential(nn.Linear(dim, hidden), nn.ReLU(), nn.Dropout(0.1),
                                  nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, 1)))

    def forward(self, x):
        return self.net(x).squeeze(-1)


def tensors(data):
    x = torch.tensor([r[2] for _, rows in data for r in rows], dtype=torch.float32)
    y = torch.tensor([r[3] for _, rows in data for r in rows], dtype=torch.float32)
    return x, y


def train(train_data, hidden, lr, weight_decay, epochs, seed=0):
    torch.manual_seed(seed)
    x, y = tensors(train_data)
    mean, std = x.mean(0), x.std(0).clamp_min(1e-6)
    model = MLP(x.shape[1], hidden)
    pos_weight = ((y == 0).sum() / (y == 1).sum().clamp_min(1)).clamp_max(50)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    xn = (x - mean) / std
    history = []
    for epoch in range(epochs):
        model.train()
        perm = torch.randperm(len(xn))
        total = 0.0
        for i in range(0, len(xn), 512):
            idx = perm[i:i + 512]
            opt.zero_grad()
            loss = loss_fn(model(xn[idx]), y[idx])
            loss.backward()
            opt.step()
            total += loss.item() * len(idx)
        history.append(total / len(xn))
    model.eval()
    return model, mean, std, history


def predict(model, mean, std, data):
    preds = {}
    with torch.no_grad():
        for e, rows in data:
            best = {}
            if rows:
                x = torch.tensor([r[2] for r in rows], dtype=torch.float32)
                logits = model((x - mean) / std).tolist()
                for (f, box, _, _), s in zip(rows, logits):
                    if f not in best or s > best[f][0]:
                        best[f] = (s, box)
            ranking = [{"frame": f, "score": s, "box": row_box(e.ocr_lines(f), b)}
                       for f, (s, b) in best.items()]
            preds[e.name] = sorted(ranking, key=lambda r: (-r["score"], -r["frame"]))
    return preds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--out", type=Path, default=Path("benchmark_runs"))
    args = parser.parse_args()

    splits = {s: build(load_episodes(args.data, s)) for s in ("train", "val", "test")}
    x, y = tensors(splits["train"])
    print(f"train lines: {len(y)} positives: {int(y.sum())} features: {len(FEATURES)}")

    grid = list(itertools.product([0, 32, 64], [1e-3, 3e-3], [0.0, 1e-3], [60]))
    results = []
    for hidden, lr, wd, epochs in grid:
        model, mean, std, hist = train(splits["train"], hidden, lr, wd, epochs)
        val = summarize([e for e, _ in splits["val"]], predict(model, mean, std, splits["val"]))
        results.append({"hidden": hidden, "lr": lr, "weight_decay": wd, "epochs": epochs,
                        "val_top1": val["top1"], "val_mrr": val["mrr"], "val_loc": val["loc"],
                        "final_train_loss": hist[-1]})
        print(f"  hidden={hidden:<3} lr={lr:<6} wd={wd:<6} val top1={val['top1']:.1f} "
              f"mrr={val['mrr']:.1f} loc={val['loc']:.1f} loss={hist[-1]:.4f}", flush=True)

    def pick(family):
        rows = [r for r in results if family(r["hidden"])]
        return max(rows, key=lambda r: (r["val_top1"], r["val_mrr"], r["val_loc"]))

    report = {"features": FEATURES, "grid": results}
    for name, family in [("reranker_logreg", lambda h: h == 0), ("reranker_mlp", lambda h: h > 0)]:
        best = pick(family)
        model, mean, std, hist = train(splits["train"], best["hidden"], best["lr"],
                                       best["weight_decay"], best["epochs"])
        for split in ("val", "test"):
            save_predictions(args.out / "preds" / f"{name}_{split}.json",
                             predict(model, mean, std, splits[split]))
        torch.save({"state": model.state_dict(), "mean": mean, "std": std, "config": best,
                    "features": FEATURES}, args.out / f"{name}.pt")
        report[name] = {"config": best, "loss_curve": hist}
        if best["hidden"] == 0:
            weights = model.net.weight.detach().squeeze(0) / std
            report[name]["weights"] = dict(zip(FEATURES, [round(float(w), 4) for w in weights]))
        print(f"{name}: selected {best}")
    (args.out / "reranker_report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
