
"""Persistent SQLite database for ScreenSense."""

import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_key TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_key TEXT NOT NULL UNIQUE,
    application_id INTEGER NOT NULL,
    session_path TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    FOREIGN KEY (application_id)
        REFERENCES applications(id)
);

CREATE TABLE IF NOT EXISTS frames (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    frame_number INTEGER NOT NULL,
    frame_path TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    is_keyframe INTEGER NOT NULL
        CHECK (is_keyframe IN (0, 1)),
    selection_reason TEXT NOT NULL,
    UNIQUE (session_id, frame_number),
    FOREIGN KEY (session_id)
        REFERENCES sessions(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_application
    ON sessions(application_id);

CREATE INDEX IF NOT EXISTS idx_frames_timestamp
    ON frames(captured_at);

CREATE INDEX IF NOT EXISTS idx_frames_session
    ON frames(session_id);
"""


class MemoryDatabase:
    """Manage the persistent ScreenSense SQLite index."""

    def __init__(self, db_path="memory/screensense.db"):
        self.db_path = Path(db_path).resolve()

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.connection = sqlite3.connect(
            str(self.db_path),
            timeout=30,
        )

        self.connection.row_factory = sqlite3.Row

        self.connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        self.connection.execute(
            "PRAGMA busy_timeout = 30000"
        )

        self.connection.executescript(SCHEMA)

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if self.connection.in_transaction:
            if exc_type is None:
                self.connection.commit()
            else:
                self.connection.rollback()

        self.close()

    def upsert_application(
        self,
        application_key,
        display_name,
    ):
        self.connection.execute(
            """
            INSERT INTO applications (
                application_key,
                display_name
            )
            VALUES (?, ?)
            ON CONFLICT(application_key)
            DO UPDATE SET
                display_name = excluded.display_name
            """,
            (application_key, display_name),
        )

        row = self.connection.execute(
            """
            SELECT id
            FROM applications
            WHERE application_key = ?
            """,
            (application_key,),
        ).fetchone()

        return row["id"]

    def upsert_session(
        self,
        session_key,
        application_id,
        session_path,
        started_at,
        ended_at,
        status,
    ):
        self.connection.execute(
            """
            INSERT INTO sessions (
                session_key,
                application_id,
                session_path,
                started_at,
                ended_at,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_key)
            DO UPDATE SET
                application_id = excluded.application_id,
                session_path = excluded.session_path,
                started_at = excluded.started_at,
                ended_at = excluded.ended_at,
                status = excluded.status
            """,
            (
                session_key,
                application_id,
                str(session_path),
                started_at,
                ended_at,
                status,
            ),
        )

        row = self.connection.execute(
            """
            SELECT id
            FROM sessions
            WHERE session_key = ?
            """,
            (session_key,),
        ).fetchone()

        return row["id"]

    def replace_session_frames(
        self,
        session_id,
        frame_entries,
    ):
        """Replace one session's frame records.

        Caller controls the transaction so the entire
        session import can succeed or fail together.
        """

        self.connection.execute(
            """
            DELETE FROM frames
            WHERE session_id = ?
            """,
            (session_id,),
        )

        self.connection.executemany(
            """
            INSERT INTO frames (
                session_id,
                frame_number,
                frame_path,
                captured_at,
                is_keyframe,
                selection_reason
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    session_id,
                    entry["frame_number"],
                    entry["frame_path"],
                    entry["captured_at"],
                    int(entry["is_keyframe"]),
                    entry["selection_reason"],
                )
                for entry in frame_entries
            ],
        )

    def search_frames(
        self,
        application_key=None,
        limit=100,
    ):
        """Search indexed frames across recording sessions."""

        if not 1 <= limit <= 10000:
            raise ValueError(
                "limit must be between 1 and 10000"
            )

        query = """
            SELECT
                f.id,
                f.frame_number,
                f.frame_path,
                f.captured_at,
                f.is_keyframe,
                f.selection_reason,
                s.session_key,
                a.application_key,
                a.display_name
            FROM frames AS f
            JOIN sessions AS s
                ON f.session_id = s.id
            JOIN applications AS a
                ON s.application_id = a.id
        """

        parameters = []

        if application_key is not None:
            query += """
                WHERE a.application_key = ?
            """
            parameters.append(application_key)

        query += """
            ORDER BY
                f.captured_at DESC,
                f.id DESC
            LIMIT ?
        """

        parameters.append(limit)

        return self.connection.execute(
            query,
            parameters,
        ).fetchall()

    def counts(self):
        result = {}

        for table in (
            "applications",
            "sessions",
            "frames",
        ):
            row = self.connection.execute(
                f"SELECT COUNT(*) AS total FROM {table}"
            ).fetchone()

            result[table] = row["total"]

        return result
