"""ScreenSense Batch 9 - Persistent local OCR memory."""

import hashlib
import json
import sqlite3

from contextlib import contextmanager
from pathlib import Path


class CausalMemory:

    CACHE_VERSION = 1

    def __init__(self, session):
        self.session = Path(session).resolve()

        if not self.session.is_dir():
            raise ValueError("Invalid recording session.")

        self.db_path = self.session / "causal_memory.sqlite3"
        if self.db_path.is_symlink():
            raise ValueError("Invalid OCR cache path.")
        self.initialize()

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(
            str(self.db_path),
            timeout=10,
        )
        connection.execute("PRAGMA secure_delete = ON")

        try:
            yield connection
            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    def initialize(self):
        with self.connect() as conn:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS frame_memory (
                    frame_path TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    ocr_text TEXT NOT NULL,
                    boxes_json TEXT NOT NULL,
                    cache_version INTEGER NOT NULL
                )
            """)

    def identify(self, path):
        path = Path(path).resolve()

        if not path.is_relative_to(self.session):
            raise ValueError(
                "Frame is outside the authorized session."
            )

        if not path.is_file():
            raise FileNotFoundError(path)

        relative = path.relative_to(
            self.session
        ).as_posix()

        digest = hashlib.sha256()

        with path.open("rb") as file:
            for chunk in iter(
                lambda: file.read(65536),
                b"",
            ):
                digest.update(chunk)

        return relative, digest.hexdigest()

    def get(self, path):
        key, fingerprint = self.identify(path)

        with self.connect() as conn:
            row = conn.execute("""
                SELECT ocr_text, boxes_json
                FROM frame_memory
                WHERE frame_path = ?
                  AND fingerprint = ?
                  AND cache_version = ?
            """, (
                key,
                fingerprint,
                self.CACHE_VERSION,
            )).fetchone()

        if row is None:
            return None

        try:
            boxes = [
                tuple(box)
                for box in json.loads(row[1])
            ]

            return row[0], boxes

        except (ValueError, TypeError):
            return None

    def put(
        self,
        path,
        text,
        boxes,
        expected_fingerprint=None,
    ):
        key, fingerprint = self.identify(path)

        if (
            expected_fingerprint is not None
            and fingerprint != expected_fingerprint
        ):
            return False

        with self.connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO frame_memory (
                    frame_path,
                    fingerprint,
                    ocr_text,
                    boxes_json,
                    cache_version
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                key,
                fingerprint,
                text,
                json.dumps(boxes),
                self.CACHE_VERSION,
            ))

        return True

    def prune(self):
        removed = 0

        with self.connect() as conn:
            rows = conn.execute("""
                SELECT frame_path
                FROM frame_memory
            """).fetchall()

            for (relative,) in rows:

                path = (
                    self.session / relative
                ).resolve()

                valid = (
                    path.is_relative_to(self.session)
                    and path.is_file()
                )

                if not valid:
                    conn.execute("""
                        DELETE FROM frame_memory
                        WHERE frame_path = ?
                    """, (relative,))

                    removed += 1

        return removed

    def clear(self):
        with self.connect() as conn:
            conn.execute("DELETE FROM frame_memory")

        with self.connect() as conn:
            conn.execute("VACUUM")

    def statistics(self):
        with self.connect() as conn:
            count = conn.execute("""
                SELECT COUNT(*)
                FROM frame_memory
            """).fetchone()[0]

        return {
            "cached_frames": count,
            "database_path": str(self.db_path),
            "database_size_bytes": (
                self.db_path.stat().st_size
                if self.db_path.exists()
                else 0
            ),
        }

def clear_historical_memory(root):

    root = Path(root).resolve()

    removed = 0

    if not root.is_dir():
        return removed

    for session in root.iterdir():

        if session.is_symlink():
            continue

        if not session.is_dir():
            continue

        if not session.name.startswith("session_"):
            continue

        if session.resolve().parent != root:
            continue

        for name in (
            "causal_memory.sqlite3",
            "causal_memory.sqlite3-journal",
            "causal_memory.sqlite3-wal",
            "causal_memory.sqlite3-shm",
        ):

            path = session / name

            if path.is_symlink():
                continue

            if path.is_file():

                path.unlink()

                removed += 1

    return removed