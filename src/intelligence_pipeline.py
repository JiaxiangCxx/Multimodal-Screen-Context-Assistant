"""Offline, consent-scoped processing of completed ScreenSense sessions.

Original PNGs and metadata are never modified. SQLite and keyframe JSON are
regenerable derived indexes, not source evidence.
"""
import json
from pathlib import Path

from src.frame_filter import FrameLoader
from src.keyframe_selector import select_keyframes
from src.keyframe_index import save_keyframe_index
from src.database.memory_db import MemoryDatabase
from src.database.session_indexer import index_session
from src.temporal_events import save_temporal_events, read_temporal_events
from src.ocr_engine import save_ocr_index, read_ocr_index


def process_session(session_dir, db_path):
    session_dir = Path(session_dir).resolve()
    records = FrameLoader(session_dir).load_frames()
    decisions = select_keyframes(records)
    save_keyframe_index(session_dir, decisions)
    event_path, event_count = save_temporal_events(session_dir, decisions)
    ocr_path, ocr_count = save_ocr_index(session_dir, decisions)
    with MemoryDatabase(db_path) as db:
        index_session(db, session_dir)
    return {'session': session_dir.name, 'frames': len(records),
            'keyframes': sum(d.selected for d in decisions),
            'index_path': str(session_dir / 'keyframe_index.json'),
            'events': event_count, 'event_index_path': str(event_path),
            'ocr_frames': ocr_count, 'ocr_index_path': str(ocr_path)}


def read_selected_keyframes(session_dir):
    session_dir = Path(session_dir).resolve()
    index_path = session_dir / 'keyframe_index.json'
    with index_path.open(encoding='utf-8') as stream:
        document = json.load(stream)
    if document.get('schema_version') != 1 or not isinstance(document.get('frames'), list):
        raise ValueError('Invalid keyframe index')
    paths = []
    frames_root = (session_dir / 'frames').resolve()
    for entry in document['frames']:
        if entry.get('selected') is not True:
            continue
        relative = Path(entry['file'])
        if (relative.is_absolute() or len(relative.parts) != 2 or
                relative.parts[0] != 'frames' or relative.suffix.lower() != '.png'):
            raise ValueError('Unsafe keyframe path')
        full = (session_dir / relative).resolve()
        if not full.is_relative_to(frames_root) or not full.is_file():
            raise ValueError('Keyframe missing or outside session')
        paths.append(full)
    return paths
