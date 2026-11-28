
"""Unit tests for the ScreenSense recording controller.

All capture frames are simulated. No screen is recorded.
"""

import json
import tempfile
import unittest
from pathlib import Path

from src.approval_manager import WindowApproval
from src.continuous_capture import (
    RecordingController,
    RecordingError,
)
from tests.helpers.fake_capture import (
    FakeCapture,
    FakeFrame,
)


class FakeManager:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.approval = WindowApproval(
            hwnd=7,
            pid=8,
            title="Example",
            creation_time=9,
        )

    def is_authorized(self, hwnd):
        return self.allowed and hwnd == 7

    def snapshot(self):
        return [self.approval] if self.allowed else []


class Tests(unittest.TestCase):

    def test_denies_unapproved(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                FakeManager(allowed=False),
                7,
                Path(tmp),
                capture_factory=FakeCapture,
            )

            with self.assertRaises(RecordingError):
                controller.run()

            self.assertEqual(
                list(Path(tmp).iterdir()),
                [],
            )

    def test_binds_exact_hwnd_and_writes_metadata(self):
        captures = []

        def factory(**kwargs):
            capture = FakeCapture(
                frames=1,
                close_after_frames=False,
                **kwargs,
            )
            captures.append(capture)
            return capture

        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                FakeManager(),
                7,
                Path(tmp),
                max_frames=1,
                capture_factory=factory,
            )

            result = controller.run()

            self.assertEqual(
                captures[0].bound_kwargs["window_hwnd"],
                7,
            )
            self.assertIsNone(
                captures[0].bound_kwargs["monitor_index"]
            )
            self.assertIsNone(
                captures[0].bound_kwargs["window_name"]
            )

            metadata = json.loads(
                (result / "metadata.json").read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                metadata["frame_count"],
                1,
            )
            self.assertEqual(
                metadata["status"],
                "frame_limit",
            )
            self.assertTrue(
                (
                    result
                    / "frames"
                    / "frame_000001.png"
                ).exists()
            )
            self.assertEqual(
                controller.state,
                "stopped",
            )

    def test_capture_exception_stops_and_reports_failure(self):
        class BrokenFrame:
            def save_as_image(self, path):
                raise OSError(
                    "simulated image save failure"
                )

        def factory(**kwargs):
            return FakeCapture(
                frames=1,
                close_after_frames=False,
                frame_factory=BrokenFrame,
                **kwargs,
            )

        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                FakeManager(),
                7,
                Path(tmp),
                capture_factory=factory,
            )

            with self.assertRaisesRegex(
                RecordingError,
                "simulated image save failure",
            ):
                controller.run()

            metadata = json.loads(
                (
                    controller.session_dir
                    / "metadata.json"
                ).read_text(encoding="utf-8")
            )

            self.assertEqual(
                metadata["status"],
                "capture_error",
            )
            self.assertEqual(
                metadata["frame_count"],
                0,
            )
            self.assertEqual(
                controller.state,
                "stopped",
            )

    def test_invalid_limits(self):
        with self.assertRaises(ValueError):
            RecordingController(
                FakeManager(),
                7,
                Path("."),
                interval_seconds=0,
            )

    def test_stopped_before_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                FakeManager(),
                7,
                Path(tmp),
                capture_factory=FakeCapture,
            )

            controller.stop()
            result = controller.run()

            metadata = json.loads(
                (result / "metadata.json").read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                metadata["frame_count"],
                0,
            )
            self.assertEqual(
                metadata["status"],
                "user_stopped",
            )


if __name__ == "__main__":
    unittest.main()
