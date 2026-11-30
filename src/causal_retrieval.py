"""Bounded, local OCR retrieval. Never modifies original frames."""
import csv, io, os, re, subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from .historical_retrieval import frames_at
from .ocr_engine import _tesseract_binary
from .causal_memory import CausalMemory
import math

from difflib import SequenceMatcher
from .causal_memory import CausalMemory
from .causal_reasoning import classify_evidence

def terms(text):
    # Prefer literals and identifiers over generic prose.
    literals = re.findall(r"[\w.-]+\.[a-zA-Z0-9]{1,8}\b", text)
    identifiers = re.findall(r'\b[A-Za-z_][A-Za-z_0-9]{3,}\b', text)
    stop = {'error','file','line','python','traceback','most','likely','what','where','mistake','screen','current','previous','that','this','with','from','directory','open','found','name','your','have','cause','show','please','should','could','would','there','when','which','into','recent','explain'}
    weights = {x.lower(): 8 for x in literals}
    for x,n in Counter(x.lower() for x in identifiers).most_common(60):
        if x not in stop: weights.setdefault(x, min(3,n))
    return weights


def rank(text, weights):
    lower = text.lower()
    return sum(w for t,w in weights.items() if re.search(r'(?<![\w.])'+re.escape(t)+r'(?![\w.])',lower))


def ocr_boxes(path):
    p = subprocess.run([_tesseract_binary(),str(path),'stdout','-l','eng','--psm','11','tsv'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: return '', []
    lines = {}
    for r in csv.DictReader(io.StringIO(p.stdout),delimiter='\t',quoting=csv.QUOTE_NONE):  # OCR text may contain quotes
        if not (r.get('text') or '').strip(): continue
        try:
            key=tuple(r[k] for k in ('page_num','block_num','par_num','line_num'))
            x,y,w,h=(int(r[k]) for k in ('left','top','width','height'))
            lines.setdefault(key,[]).append((r['text'],x,y,w,h))
        except (ValueError,KeyError): continue
    boxes=[]
    for words in lines.values():
        x=min(w[1] for w in words); y=min(w[2] for w in words)
        boxes.append((' '.join(w[0] for w in words),x,y,max(w[1]+w[3] for w in words)-x,max(w[2]+w[4] for w in words)-y))
    return '\n'.join(b[0] for b in boxes),boxes


def causal_line(line, current):

    assessment = classify_evidence(
        line,
        current,
    )

    if assessment.role != "possible_cause":
        return 0

    return assessment.score

def tokenize(text):
    return set(
        re.findall(
            r"[a-zA-Z_][a-zA-Z_0-9.]{2,}",
            text.lower(),
        )
    )


def query_similarity(text, query):
    text_tokens = tokenize(text)
    query_tokens = tokenize(query)

    if not text_tokens or not query_tokens:
        return 0.0

    common = text_tokens & query_tokens

    lexical_score = len(common) / math.sqrt(
        len(text_tokens) * len(query_tokens)
    )

    fuzzy_scores = []

    for query_token in query_tokens:

        if len(query_token) < 5:
            continue

        candidates = [
            token
            for token in text_tokens
            if abs(len(token) - len(query_token)) <= 3
        ]

        if not candidates:
            continue

        similarity = max(
            SequenceMatcher(
                None,
                query_token,
                token,
            ).ratio()
            for token in candidates
        )

        if similarity >= 0.85:
            fuzzy_scores.append(similarity)

    fuzzy_score = (
        sum(fuzzy_scores) / len(query_tokens)
        if fuzzy_scores
        else 0.0
    )

    return (
        0.75 * lexical_score
        + 0.25 * fuzzy_score
    )

def distinct_screens(frames, threshold=1.5):
    """Drop frames that repeat the last kept screen (recording at 1 FPS repeats a static window).

    Compares 64x40 grey thumbnails; only screens that changed are OCR'd and ranked.
    """
    import cv2
    import numpy as np

    kept, last = [], None
    for captured_at, path in frames:
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            continue
        small = cv2.resize(image, (64, 40), interpolation=cv2.INTER_AREA).astype(np.float32)
        if last is not None and float(np.abs(small - last).mean()) < threshold:
            continue
        kept.append((captured_at, path))
        last = small
    return kept


def retrieve(
    session,
    root,
    current,
    question,
    authorized,
    limit=None,
    keep_all=False,
):
    """Rank earlier frames of one session.

    By default (our first-version rules) only frames with a rule-matched causal line are kept.
    keep_all=True keeps every scanned frame with all its OCR rows, ranked by the same text scores;
    retrieve_with_model uses it as the prefilter for the on-device model.
    """
    session = Path(session).resolve()
    root = Path(root).resolve()

    if session == root or not session.is_relative_to(root):
        raise ValueError("Invalid recording session.")

    if not authorized():
        raise RuntimeError("Recording authorization expired.")

    stamp = datetime.fromisoformat(
        current["captured_at"]
    )

    diagnostic = current["ocr_text"]

    query = f"{diagnostic}\n{question or ''}"

    weights = terms(query)

    memory = CausalMemory(session)

    memory.prune()

    frames = sorted(
        (t, p)
        for t, p in frames_at(session, root, stamp)
        if t < stamp
    )

    if keep_all:
        frames = distinct_screens(frames)

    indexed = {}

    try:
        from .ocr_engine import read_ocr_index

        indexed = {
            str(Path(e["frame"]).resolve()): e["text"]
            for e in read_ocr_index(session)
        }

    except (OSError, ValueError, KeyError):
        pass

    def preliminary_score(frame):

        t, p = frame

        text = indexed.get(
            str(Path(p).resolve()),
            "",
        )

        causal_score = max(
            (
                causal_line(line, diagnostic)
                for line in text.splitlines()
            ),
            default=0,
        )

        relevance = rank(text, weights)

        return causal_score, relevance

    frames.sort(
        key=preliminary_score,
        reverse=True,
    )

    best = []
    scanned = 0

    for captured_at, path in frames:

        if not authorized():
            raise RuntimeError(
                "Recording authorization expired."
            )

        if limit is not None and scanned >= limit:
            break

        path = Path(path).resolve()

        if not path.is_relative_to(session):
            continue

        if not path.is_file():
            continue

        try:

            cached = memory.get(path)

            if cached is not None:

                text, boxes = cached

            else:

                _, fingerprint = memory.identify(path)

                text, boxes = ocr_boxes(path)

                if not authorized():
                    raise RuntimeError(
                        "Recording authorization expired."
                    )

                if text and boxes:

                    stored = memory.put(
                        path,
                        text,
                        boxes,
                        expected_fingerprint=fingerprint,
                    )

                    if not stored:
                        continue

        except (
            OSError,
            ValueError,
            subprocess.TimeoutExpired,
        ):
            continue

        scanned += 1

        if not text or not boxes:
            continue

        matching = [
            box
            for box in boxes
            if causal_line(
                box[0],
                diagnostic,
            ) > 0
        ]

        # Do not present an unrelated screenshot
        # merely because its keywords are similar.

        if not matching and not keep_all:
            continue

        causal_score = max(
            (
                causal_line(
                    box[0],
                    diagnostic,
                )
                for box in matching
            ),
            default=0,
        )

        relevance_score = min(
            rank(text, weights),
            20,
        )

        similarity_score = (
            query_similarity(text, query) * 10
        )

        final_score = (
            causal_score
            + relevance_score
            + similarity_score
        )

        best.append((
            final_score,
            captured_at,
            path,
            text,
            list(boxes) if keep_all else matching,
        ))

    if not authorized():
        raise RuntimeError(
            "Recording authorization expired."
        )

    best.sort(
        key=lambda candidate: (
            -candidate[0],
            candidate[1],
        )
    )

    return (best if keep_all else best[:5]), scanned

def retrieve_across_sessions(
    sessions,
    root,
    current,
    question,
    authorized,
    limit=None,
    keep_all=False,
):
    root = Path(root).resolve()

    all_candidates = []

    total_scanned = 0

    visited = set()

    eligible_sessions = set()

    for session in sessions:

        session = Path(session).resolve()

        if session in visited:
            continue

        visited.add(session)

        if session == root:
            continue

        if not session.is_relative_to(root):
            continue

        if not session.is_dir():
            continue

        if not authorized(session):
            continue

        eligible_sessions.add(session)

        remaining = (
            None
            if limit is None
            else max(0, limit - total_scanned)
        )

        if remaining == 0:
            break

        def session_authorized(s=session):
            return authorized(s)

        candidates, scanned = retrieve(
            session=session,
            root=root,
            current=current,
            question=question,
            authorized=session_authorized,
            limit=remaining,
            keep_all=keep_all,
        )

        if not session_authorized():
            raise RuntimeError(
                "Historical authorization expired."
            )

        total_scanned += scanned

        all_candidates.extend(candidates)

    validated = []

    for candidate in all_candidates:

        path = Path(candidate[2]).resolve()

        if not path.is_file():
            continue

        allowed = any(
            path.is_relative_to(session)
            and authorized(session)
            for session in eligible_sessions
        )

        if allowed:
            validated.append(candidate)

    validated.sort(
        key=lambda candidate: (
            -candidate[0],
            candidate[1],
        )
    )

    return (validated if keep_all else validated[:5]), total_scanned


ERROR_LINE = re.compile(r"(Error|Exception)\b|Cannot find module|Traceback", re.IGNORECASE)


def error_signature(current_text):
    """The last error line on the current screen, e.g. 'FileNotFoundError: ... student.csv'."""
    lines = [l.strip() for l in current_text.splitlines() if ERROR_LINE.search(l)]
    return lines[-1] if lines else ""


def retrieve_with_model(
    sessions,
    root,
    current,
    question,
    authorized,
    locator,
    topk=3,
):
    """Learned path, the cascade from our evaluation: the line reranker keeps the top-k screenshots,
    the on-device vision-language model picks one and copies the line.

    Screenshots that already show the current error message, and repeats of the same screen, are not
    candidates. Without the reranker weights, the app's text ranking keeps the top k. Returns (candidates, scanned) like retrieve_across_sessions; each candidate's box
    list holds the one OCR row the model's copied line matches. Empty when the model finds no
    screenshot it answers "yes" for, or cannot place the line.
    """
    pool, scanned = retrieve_across_sessions(
        sessions=sessions, root=root, current=current, question=question,
        authorized=authorized, keep_all=True,
    )
    signature = error_signature(current["ocr_text"]).lower()
    seen, screens = set(), []
    for candidate in pool:
        rows = [box[0].strip().lower() for box in candidate[4]]
        if signature and any(SequenceMatcher(None, row, signature).ratio() >= 0.85 for row in rows):
            continue
        key = "\n".join(rows)
        if key in seen:
            continue
        seen.add(key)
        screens.append(candidate)

    from . import line_reranker

    if line_reranker.available():
        screens.sort(key=lambda c: c[1])                 # time order: age is one of the clues
        ranked = line_reranker.LineReranker().rank_screens(
            current["ocr_text"], [(c[3], c[4]) for c in screens])
        kept = [screens[i] for _, i, _ in ranked[:topk]]
    else:
        kept = screens[:topk]                           # pool is sorted by text score
    debug = os.environ.get("SCREENSENSE_DEBUG")
    if debug:
        print(f"[model path] scanned {scanned}, screens {[Path(c[2]).name for c in screens]}, "
              f"signature {signature!r}, kept {[Path(c[2]).name for c in kept]}", flush=True)
    if not kept:
        return [], scanned

    ranking = locator(current["ocr_text"], [(c[2], c[4]) for c in kept])
    if debug:
        print(f"[model path] ranking {[(r['index'], round(r['score'], 1), r['box']) for r in ranking]}", flush=True)
    top = ranking[0]
    if top["score"] <= 0 or not top["box"]:
        return [], scanned
    x, y, w, h = top["box"]
    chosen = kept[top["index"]]
    row = max(chosen[4], key=lambda b: (min(b[1] + b[3], x + w) - max(b[1], x) > 0)
              * (min(b[2] + b[4], y + h) - max(b[2], y)))
    line = (top["copied"].splitlines() or [row[0]])[0].strip() or row[0]
    candidates = [(top["score"], chosen[1], chosen[2], chosen[3], [(line, x, y, w, h)])]
    for r in ranking[1:]:
        other = kept[r["index"]]
        candidates.append((r["score"], other[1], other[2], other[3], []))
    return candidates, scanned
