"""Local, rule-based visual event timeline. Original evidence is read-only."""
import json
import os
import tempfile
from pathlib import Path


def _evidence_path(session_dir, frame_path):
    root = Path(session_dir).resolve()
    frames = (root / 'frames').resolve()
    candidate = Path(frame_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    if not candidate.is_relative_to(frames) or candidate.parent != frames or candidate.suffix.lower() != '.png':
        raise ValueError('Frame evidence must be a direct PNG in the session frames directory')
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    return candidate.relative_to(root).as_posix()


def build_temporal_events(session_dir, decisions):
    """Describe visual changes, not inferred clicks/errors or causal actions."""
    events = []
    stable = []
    def flush_stable():
        if not stable:
            return
        first, last = stable[0], stable[-1]
        events.append({'type': 'stable_visual_period',
                       'start_time': str(first.captured_at), 'end_time': str(last.captured_at),
                       'frame_count': len(stable),
                       'evidence': [_evidence_path(session_dir, first.frame_path),
                                    _evidence_path(session_dir, last.frame_path)] if len(stable) > 1
                                   else [_evidence_path(session_dir, first.frame_path)],
                       'description': f'{len(stable)} consecutive frame(s) without a newly selected keyframe'})
        stable.clear()
    for position, decision in enumerate(decisions):
        if decision.selected:
            flush_stable()
            events.append({'type': 'initial_frame' if position == 0 else 'visual_change',
                           'start_time': str(decision.captured_at),
                           'end_time': str(decision.captured_at),
                           'frame_count': 1,
                           'evidence': [_evidence_path(session_dir, decision.frame_path)],
                           'description': 'Initial visual evidence' if position == 0
                           else f'New keyframe selected: {decision.reason}'})
        else:
            stable.append(decision)
    flush_stable()
    return events


def save_temporal_events(session_dir, decisions):
    root = Path(session_dir).resolve()
    events = build_temporal_events(root, decisions)
    document = {'schema_version': 1, 'method': 'rule_based_keyframe_timeline',
                'disclaimer': 'Visual observations only; not proof of user actions or causes.',
                'events': events}
    target = root / 'temporal_events.json'
    fd, temporary = tempfile.mkstemp(prefix='.temporal_events_', suffix='.tmp', dir=root)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(document, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return target, len(events)


def read_temporal_events(session_dir):
    root = Path(session_dir).resolve()
    with (root / 'temporal_events.json').open(encoding='utf-8') as stream:
        document = json.load(stream)
    if document.get('schema_version') != 1 or not isinstance(document.get('events'), list):
        raise ValueError('Invalid temporal event index')
    validated = []
    for entry in document['events']:
        if entry.get('type') not in ('initial_frame', 'visual_change', 'stable_visual_period'):
            raise ValueError('Unknown temporal event type')
        evidence = entry.get('evidence')
        if not isinstance(evidence, list) or not evidence:
            raise ValueError('Missing event evidence')
        paths = [_evidence_path(root, relative) for relative in evidence]
        validated.append({**entry, 'evidence': [root / path for path in paths]})
    return validated
