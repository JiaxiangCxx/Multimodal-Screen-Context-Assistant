
"""Unit tests for ScreenSense persistent memory."""

import tempfile
import unittest
from pathlib import Path

from src.database.memory_db import MemoryDatabase


class TestMemoryDatabase(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

        self.db_path = (
            Path(self.temp.name) / "screensense.db"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_database_creation(self):
        with MemoryDatabase(self.db_path) as db:
            self.assertEqual(
                db.counts(),
                {
                    "applications": 0,
                    "sessions": 0,
                    "frames": 0,
                },
            )

    def test_persistence_after_reopen(self):
        with MemoryDatabase(self.db_path) as db:
            app_id = db.upsert_application(
                "app:vscode",
                "VS Code",
            )

            session_id = db.upsert_session(
                "session_example",
                app_id,
                "recordings/session_example",
                "2026-11-19T10:00:00+00:00",
                "2026-11-19T10:05:00+00:00",
                "user_stopped",
            )

            db.replace_session_frames(
                session_id,
                [{
                    "frame_number": 1,
                    "frame_path": "frame_000001.png",
                    "captured_at": (
                        "2026-11-19T10:00:01+00:00"
                    ),
                    "is_keyframe": True,
                    "selection_reason": "initial_frame",
                }],
            )

        # Reopen the database in a new connection.
        with MemoryDatabase(self.db_path) as db:
            self.assertEqual(
                db.counts()["frames"],
                1,
            )

            results = db.search_frames(
                application_key="app:vscode"
            )

            self.assertEqual(len(results), 1)

            self.assertEqual(
                results[0]["session_key"],
                "session_example",
            )

    def test_cross_session_search(self):
        with MemoryDatabase(self.db_path) as db:
            app_id = db.upsert_application(
                "app:vscode",
                "VS Code",
            )

            for number in (1, 2):
                session_id = db.upsert_session(
                    f"session_{number}",
                    app_id,
                    f"recordings/session_{number}",
                    (
                        f"2026-11-1{number}"
                        "T10:00:00+00:00"
                    ),
                    None,
                    "user_stopped",
                )

                db.replace_session_frames(
                    session_id,
                    [{
                        "frame_number": 1,
                        "frame_path": (
                            f"frame_session_{number}.png"
                        ),
                        "captured_at": (
                            f"2026-11-1{number}"
                            "T10:00:01+00:00"
                        ),
                        "is_keyframe": True,
                        "selection_reason": "initial_frame",
                    }],
                )

            db.connection.commit()

            results = db.search_frames(
                application_key="app:vscode"
            )

            self.assertEqual(len(results), 2)

    def test_reindex_does_not_duplicate_frames(self):
        with MemoryDatabase(self.db_path) as db:
            app_id = db.upsert_application(
                "app:test",
                "Test Application",
            )

            session_id = db.upsert_session(
                "session_repeat",
                app_id,
                "recordings/session_repeat",
                "2026-11-19T10:00:00+00:00",
                None,
                "user_stopped",
            )

            entry = [{
                "frame_number": 1,
                "frame_path": "frame_000001.png",
                "captured_at": (
                    "2026-11-19T10:00:01+00:00"
                ),
                "is_keyframe": True,
                "selection_reason": "initial_frame",
            }]

            db.replace_session_frames(
                session_id, entry
            )

            db.replace_session_frames(
                session_id, entry
            )

            self.assertEqual(
                db.counts()["frames"],
                1,
            )


if __name__ == "__main__":
    unittest.main()
