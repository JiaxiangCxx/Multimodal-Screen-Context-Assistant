"""Bounded, local OCR retrieval. Never modifies original frames."""
import csv, io, re, subprocess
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
    for r in csv.DictReader(io.StringIO(p.stdout),delimiter='\t'):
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

def retrieve(
    session,
    root,
    current,
    question,
    authorized,
    limit=None,
):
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

        if not matching:
            continue

        causal_score = max(
            causal_line(
                box[0],
                diagnostic,
            )
            for box in matching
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
            matching,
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

    return best[:5], scanned

def retrieve_across_sessions(
    sessions,
    root,
    current,
    question,
    authorized,
    limit=None,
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

    return validated[:5], total_scanned
