"""Local-only, bounded recording library. Never follows session symlinks."""
from __future__ import annotations
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class LibraryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Session:
    path: Path
    title: str
    started_at: str
    ended_at: str | None
    status: str
    frames: tuple[Path, ...]
    interval_seconds: float
    bytes_used: int

    @property
    def duration_seconds(self):
        try:
            start = datetime.fromisoformat(self.started_at)
            end = datetime.fromisoformat(self.ended_at) if self.ended_at else datetime.now(start.tzinfo)
            return max(0, (end - start).total_seconds())
        except (TypeError, ValueError):
            return 0.0


def _contained(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def load_session(folder: Path, root: Path) -> Session:
    root = Path(root).resolve()
    folder = Path(folder)
    if folder.is_symlink() or folder.parent.resolve() != root or not folder.name.startswith('session_') or not folder.is_dir():
        raise LibraryError('Invalid recording session path')
    meta = folder / 'metadata.json'
    if meta.is_symlink() or not meta.is_file() or meta.stat().st_size > 10_000_000:
        raise LibraryError('Missing or oversized session metadata')
    try:
        data = json.loads(meta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise LibraryError(f'Unreadable metadata: {exc}') from exc
    frames = []
    for entry in data.get('frames', []):
        name = entry.get('file') if isinstance(entry, dict) else None
        if not isinstance(name, str):
            continue
        rel = Path(name)
        if rel.is_absolute() or len(rel.parts) != 2 or rel.parts[0] != 'frames' or not rel.name.startswith('frame_') or rel.suffix.lower() != '.png':
            continue
        target = folder / rel
        if target.is_symlink() or not _contained(target, folder) or not target.is_file():
            continue
        frames.append(target)
    total = 0
    for file in folder.rglob('*'):
        if file.is_symlink():
            continue
        if file.is_file() and _contained(file, folder):
            total += file.stat().st_size
    try:
        interval = max(.2, float(data.get('interval_seconds', 1)))
    except (TypeError, ValueError):
        interval = 1.0
    return Session(folder, str(data.get('title', 'Unknown window')),
                   str(data.get('started_at', '')), data.get('ended_at'),
                   str(data.get('status', 'unknown')), tuple(frames), interval, total)


def list_sessions(root: Path) -> tuple[list[Session], list[str]]:
    root = Path(root)
    if not root.exists():
        return [], []
    sessions, warnings = [], []
    for folder in root.iterdir():
        if not folder.name.startswith('session_') or not folder.is_dir() or folder.is_symlink():
            continue
        try:
            sessions.append(load_session(folder, root))
        except (LibraryError, OSError) as exc:
            warnings.append(f'{folder.name}: {exc}')
    sessions.sort(key=lambda s: s.started_at, reverse=True)
    return sessions, warnings


def delete_session(folder: Path, root: Path):
    session = load_session(folder, root)
    shutil.rmtree(session.path)


def export_mp4(session: Session, output: Path, ffmpeg: str = 'ffmpeg') -> Path:
    """Export authentic saved frames at session's nominal capture interval.

    Requires ffmpeg on PATH; preserves originals, creates a separate MP4.
    """
    if not session.frames:
        raise LibraryError('This session has no frames')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.resolve().is_relative_to(session.path.resolve()):
        raise LibraryError('Export outside the session directory')
    # concat demuxer supports original nonuniform frame sizes only if dimensions match;
    # ffmpeg will report errors instead of silently altering original evidence.
    with tempfile.TemporaryDirectory(prefix='screensense_export_') as temp:
        concat = Path(temp) / 'frames.txt'
        def quote(path):
            return str(path).replace('\\', '/').replace("'", "'\\''")
        lines = []
        for f in session.frames:
            lines += [f"file '{quote(f.resolve())}'", f'duration {session.interval_seconds:.6f}']
        lines.append(f"file '{quote(session.frames[-1].resolve())}'")
        concat.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                   '-safe', '0', '-f', 'concat', '-i', str(concat), '-fps_mode', 'vfr',
                   '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264',
                   '-pix_fmt', 'yuv420p', str(output)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LibraryError(f'FFmpeg unavailable or timed out: {exc}') from exc
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            output.unlink(missing_ok=True)
            raise LibraryError(f'FFmpeg export failed: {result.stderr[-1200:]}')
    return output
