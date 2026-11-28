
"""Phase 3 integration tests using simulated asynchronous capture.

Tests recording, history, authorization, pause/resume,
deletion, and MP4 export.

No real screen pixels are captured.
"""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from src.approval_manager import WindowApproval
from src.continuous_capture import RecordingController
from src.recording_library import (
    list_sessions,
    load_session,
    delete_session,
    export_mp4,
    LibraryError,
)
from tests.helpers.fake_capture import FakeCapture, FakeFrame


class Approvals:
    def __init__(self):
        self.approval = WindowApproval(
            42, 1234, "Test window", 777
        )

    def is_authorized(self, hwnd):
        return hwnd == 42 and self.approval is not None

    def snapshot(self):
        return [self.approval] if self.approval else []


class Phase3IntegrationTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.root = Path(self.tmp.name) / "recordings"
        self.manager = Approvals()
        self.captures = []

    def capture_factory(
        self,
        *,
        on_start=None,
        frames=1,
        close_after_frames=True,
        frame_factory=None,
    ):
        def factory(**kwargs):
            capture = FakeCapture(
                on_start=on_start,
                frames=frames,
                close_after_frames=close_after_frames,
                frame_factory=frame_factory,
                **kwargs,
            )

            self.captures.append(capture)
            return capture

        return factory

    def record(self, capture_factory=None):
        controller = RecordingController(
            self.manager,
            42,
            self.root,
            capture_factory=(
                capture_factory
                if capture_factory is not None
                else self.capture_factory()
            ),
        )

        folder = controller.run()
        return controller, folder

    def test_record_to_history_to_delete(self):
        controller, folder = self.record()

        capture = self.captures[0]

        self.assertEqual(
            capture.bound_kwargs["window_hwnd"],
            42,
        )
        self.assertIsNone(
            capture.bound_kwargs["monitor_index"]
        )
        self.assertIsNone(
            capture.bound_kwargs["window_name"]
        )

        sessions, warnings = list_sessions(self.root)

        self.assertFalse(warnings)
        self.assertEqual(len(sessions), 1)

        session = sessions[0]

        self.assertEqual(
            session.status,
            "window_closed",
        )
        self.assertEqual(
            len(session.frames),
            1,
        )

        self.assertEqual(
            session.frames[0].read_bytes(),
            b"simulated-png",
        )

        self.assertIsNotNone(session.ended_at)

        self.assertEqual(
            controller.state,
            "stopped",
        )

        delete_session(session.path, self.root)

        self.assertEqual(
            list_sessions(self.root),
            ([], []),
        )

    def test_revoke_prevents_next_frame_and_finalizes(self):
        def revoke_during_capture(capture, control):
            capture.handlers["on_frame_arrived"](
                FakeFrame(),
                control,
            )

            self.manager.approval = None

            capture.handlers["on_frame_arrived"](
                FakeFrame(),
                control,
            )

        controller, folder = self.record(
            capture_factory=self.capture_factory(
                on_start=revoke_during_capture,
            )
        )

        metadata = json.loads(
            (folder / "metadata.json").read_text(
                encoding="utf-8"
            )
        )

        self.assertEqual(
            metadata["status"],
            "authorization_lost",
        )
        self.assertEqual(
            metadata["frame_count"],
            1,
        )
        self.assertEqual(
            len(load_session(folder, self.root).frames),
            1,
        )
        self.assertTrue(
            controller.stop_event.is_set()
        )

    def test_pause_then_resume(self):
        """Check pause/resume without relying on timing gaps."""
        controller = RecordingController(
            self.manager,
            42,
            self.root,
            capture_factory=None,
        )

        def exercise(capture, control):
            capture.handlers["on_frame_arrived"](
                FakeFrame(),
                control,
            )

            self.assertEqual(
                controller.frames,
                1,
            )

            controller.pause()

            self.assertEqual(
                controller.state,
                "paused",
            )

            capture.handlers["on_frame_arrived"](
                FakeFrame(),
                control,
            )

            self.assertEqual(
                controller.frames,
                1,
            )

            controller.resume()

            self.assertEqual(
                controller.state,
                "recording",
            )

            capture.handlers["on_closed"]()

        controller.capture_factory = self.capture_factory(
            on_start=exercise
        )

        folder = controller.run()

        session = load_session(folder, self.root)

        self.assertEqual(
            session.status,
            "window_closed",
        )
        self.assertEqual(
            controller.frames,
            1,
        )

    def test_export_invokes_ffmpeg_without_modifying_source_frames(self):
        _, folder = self.record()

        session = load_session(folder, self.root)
        original = session.frames[0].read_bytes()

        output = Path(self.tmp.name) / "export.mp4"

        def fake_run(command, **kwargs):
            self.assertIn("-fps_mode", command)
            self.assertIn("vfr", command)
            self.assertIn("-nostdin", command)

            output.write_bytes(b"simulated-mp4")

            class Result:
                returncode = 0
                stderr = ""

            return Result()

        with patch(
            "src.recording_library.subprocess.run",
            side_effect=fake_run,
        ):
            self.assertEqual(
                export_mp4(session, output),
                output,
            )

        self.assertEqual(
            session.frames[0].read_bytes(),
            original,
        )

    def test_export_rejects_inside_session(self):
        _, folder = self.record()

        session = load_session(folder, self.root)

        with self.assertRaises(LibraryError):
            export_mp4(
                session,
                folder / "export.mp4",
            )


if __name__ == "__main__":
    unittest.main()
