"""Our line reranker inside the app: 20 clues per OCR line and a small MLP.

The features are the ones benchmark/reranker.py trains on (that module imports them from here), and
the weights are the trained MLP from benchmark_runs/reranker_mlp.pt, exported to NumPy with
benchmark/export_reranker.py, so the app needs no PyTorch. A screenshot's score is the best score of
its lines. In the app it keeps the top 3 screenshots for the on-device vision-language model, the same
cascade as in our evaluation.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .causal_reasoning import classify_evidence
from .causal_retrieval import query_similarity, rank, terms

WEIGHTS = Path(__file__).resolve().parent / "line_reranker.npz"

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


def frame_context(lines, text, error_text, index, count):
    """Screenshot-level clues shared by its lines: traceback on screen, age, word overlap with the error."""
    query = f"{error_text}\n"
    traceback = float(any(classify_evidence(l[0], error_text).role == "error" for l in lines))
    return [traceback, (count - 1 - index) / max(count - 1, 1),
            min(rank(text, terms(query)), 20) / 20, query_similarity(text, query)]


class LineReranker:
    """MLP 20 -> 64 -> 64 -> 1 (ReLU) on standardized features, in NumPy."""

    def __init__(self, path=WEIGHTS):
        w = np.load(path)
        self.layers = [(w["w0"], w["b0"]), (w["w1"], w["b1"]), (w["w2"], w["b2"])]
        self.mean, self.std = w["mean"], w["std"]

    def score(self, features):
        h = (np.asarray(features, np.float32) - self.mean) / self.std
        for k, (weight, bias) in enumerate(self.layers):
            h = h @ weight.T + bias
            if k < len(self.layers) - 1:
                h = np.maximum(h, 0)
        return h[:, 0]

    def rank_screens(self, error_text, screens):
        """screens: [(OCR text, OCR rows)] in time order. Returns [(score, index, best row)], best first."""
        quoted, idents = error_keys(error_text)
        ranked = []
        for i, (text, lines) in enumerate(screens):
            if not lines:
                continue
            ctx = frame_context(lines, text, error_text, i, len(screens))
            scores = self.score([line_features(l[0], error_text, quoted, idents, ctx) for l in lines])
            best = int(np.argmax(scores))
            ranked.append((float(scores[best]), i, lines[best]))
        return sorted(ranked, key=lambda r: (-r[0], -r[1]))


def available():
    return WEIGHTS.is_file()
