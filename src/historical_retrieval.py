"""Local timestamp retrieval of committed original frames."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def frames_at(session, root, target):
    root = Path(root).resolve()
    session = Path(session)
    if session.is_symlink() or session.parent.resolve() != root or not session.name.startswith('session_'):
        raise ValueError('Invalid session')
    meta = session / 'metadata.json'
    folder = session / 'frames'
    if meta.is_symlink() or folder.is_symlink() or meta.stat().st_size > 10_000_000:
        raise ValueError('Unsafe session metadata')
    data = json.loads(meta.read_text(encoding='utf-8'))
    results = []
    for entry in data['frames']:
        name = entry.get('file', '')
        if not re.fullmatch(r'frames/frame_\d+\.png', name):
            continue
        path = session / name
        if path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve():
            continue
        try:
            stamp = datetime.fromisoformat(entry['captured_at'])
            if stamp.tzinfo is None:
                continue
        except (ValueError, KeyError, TypeError):
            continue
        results.append((stamp, path))
    return sorted(results, key=lambda item: abs((item[0] - target).total_seconds()))
