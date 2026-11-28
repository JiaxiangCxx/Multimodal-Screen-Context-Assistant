"""Offline OCR for selected ScreenSense keyframes (Tesseract, no network)."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from src.temporal_events import _evidence_path


def _tesseract_binary():
    candidate = os.environ.get('SCREENSENSE_TESSERACT') or shutil.which('tesseract')
    if not candidate:
        standard = Path(r'C:\Program Files\Tesseract-OCR\tesseract.exe')
        if standard.is_file():
            candidate = str(standard)
    if not candidate or not Path(candidate).is_file():
        raise RuntimeError('Tesseract OCR not found. Install Tesseract and add it to PATH, or set SCREENSENSE_TESSERACT to tesseract.exe.')
    return str(candidate)


def save_ocr_index(session_dir, decisions):
    root = Path(session_dir).resolve()
    executable = _tesseract_binary()
    entries = []
    for decision in decisions:
        if not decision.selected:
            continue
        relative = _evidence_path(root, decision.frame_path)
        image = root / relative
        try:
            result = subprocess.run([executable, str(image), 'stdout', '-l', 'eng', '--psm', '3'],
                                    capture_output=True, text=True, encoding='utf-8',
                                    errors='replace', timeout=35, check=False,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f'OCR timed out on {relative}') from exc
        if result.returncode:
            raise RuntimeError(f'OCR failed for {relative}: {result.stderr.strip()[:350]}')
        entries.append({'frame': relative, 'captured_at': str(decision.captured_at),
                        'text': result.stdout.strip()})
    document = {'schema_version': 1, 'engine': 'local_tesseract',
                'disclaimer': 'OCR is approximate; verify against the original PNG.',
                'frames': entries}
    fd, temporary = tempfile.mkstemp(prefix='.ocr_', suffix='.tmp', dir=root)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, root / 'ocr_index.json')
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return root / 'ocr_index.json', len(entries)


def read_ocr_index(session_dir):
    root = Path(session_dir).resolve()
    with (root / 'ocr_index.json').open(encoding='utf-8') as stream:
        doc = json.load(stream)
    if doc.get('schema_version') != 1 or not isinstance(doc.get('frames'), list):
        raise ValueError('Invalid OCR index')
    validated = []
    for entry in doc['frames']:
        if not isinstance(entry, dict) or not isinstance(entry.get('text'), str):
            raise ValueError('Invalid OCR entry')
        relative = _evidence_path(root, entry['frame'])
        validated.append({'frame': root / relative, 'captured_at': str(entry.get('captured_at', '')),
                          'text': entry['text']})
    return validated
