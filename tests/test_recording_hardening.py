
"""Failure and consent regression tests for ScreenSense recording.

All frames are simulated. No actual screen pixels are captured.
"""

import json
import tempfile
import threading
import unittest
from pathlib import Path

from src.approval_manager import WindowApproval
from src.continuous_capture import (
    RecordingController,
    RecordingError,
)
from tests.helpers.fake_capture import FakeCapture, FakeFrame


class Manager:
    def __init__(self):
        self.approval = WindowApproval(
            7, 8, "Approved window", 9
        )

    def is_authorized(self, hwnd):
        return hwnd == 7 and self.approval is not None

    def snapshot(self):
        return [self.approval] if self.approval else []


def make_capture(
    *,
    on_start=None,
    frames=1,
    close_after_frames=True,
    frame_factory=None,
):
    """Return a factory compatible with RecordingController."""

    def factory(**kwargs):
        return FakeCapture(
            on_start=on_start,
            frames=frames,
            close_after_frames=close_after_frames,
            frame_factory=frame_factory,
            **kwargs,
        )

    return factory


class Tests(unittest.TestCase):

    def test_closed_window_finalizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                Manager(),
                7,
                Path(tmp),
                capture_factory=make_capture(),
            )

            folder = controller.run()

            metadata = json.loads(
                (folder / "metadata.json").read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                metadata["status"],
                "window_closed",
            )
            self.assertIsNotNone(
                metadata["ended_at"]
            )
            self.assertEqual(
                metadata["frame_count"],
                1,
            )
            self.assertEqual(
                controller.state,
                "stopped",
            )

    def test_revoke_during_capture_drops_frame(self):
        manager = Manager()

        class RevokingFrame:
            def save_as_image(self, path):
                Path(path).write_bytes(b"temporary")
                manager.approval = None

        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                manager,
                7,
                Path(tmp),
                capture_factory=make_capture(
                    frame_factory=RevokingFrame,
                    close_after_frames=False,
                ),
            )

            folder = controller.run()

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
                0,
            )
            self.assertEqual(
                list((folder / "frames").iterdir()),
                [],
            )

    def test_identity_replaced_between_checks_is_denied(self):
        manager = Manager()
        original = manager.is_authorized
        count = [0]

        def changed(hwnd):
            count[0] += 1

            if count[0] >= 3:
                manager.approval = WindowApproval(
                    7, 99, "Other window", 10
                )

            return original(hwnd)

        manager.is_authorized = changed

        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                manager,
                7,
                Path(tmp),
                capture_factory=make_capture(),
            )

            with self.assertRaisesRegex(
                RecordingError,
                "Authorization lost before capture start",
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
                list(
                    (
                        controller.session_dir
                        / "frames"
                    ).iterdir()
                ),
                [],
            )

    def test_stop_while_window_idle_finalizes_without_new_frame(self):
        first_frame = threading.Event()
        errors = []

        def on_start(capture, control):
            capture.handlers["on_frame_arrived"](
                FakeFrame(),
                control,
            )
            first_frame.set()

            # No further frame callbacks.
            control.wait_for_stop(timeout=5)

        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                Manager(),
                7,
                Path(tmp),
                capture_factory=make_capture(
                    on_start=on_start,
                    close_after_frames=False,
                ),
            )

            def run_recorder():
                try:
                    controller.run()
                except Exception as exc:
                    errors.append(exc)

            worker = threading.Thread(
                target=run_recorder,
                daemon=True,
            )
            worker.start()

            try:
                self.assertTrue(
                    first_frame.wait(timeout=2),
                    "First frame never arrived",
                )

                controller.stop()

                worker.join(timeout=5)

                self.assertFalse(
                    worker.is_alive(),
                    "Stop waited for another frame",
                )

                self.assertFalse(
                    errors,
                    str(errors),
                )

                metadata = json.loads(
                    (
                        controller.session_dir
                        / "metadata.json"
                    ).read_text(encoding="utf-8")
                )

                self.assertEqual(
                    metadata["status"],
                    "user_stopped",
                )
                self.assertEqual(
                    metadata["frame_count"],
                    1,
                )
                self.assertIsNotNone(
                    metadata["ended_at"]
                )

            finally:
                controller.stop()
                worker.join(timeout=5)

    def test_stop_before_first_frame_finalizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = RecordingController(
                Manager(),
                7,
                Path(tmp),
                capture_factory=make_capture(
                    frames=0,
                    close_after_frames=False,
                ),
            )

            controller.stop()
            folder = controller.run()

            metadata = json.loads(
                (folder / "metadata.json").read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                metadata["status"],
                "user_stopped",
            )
            self.assertEqual(
                metadata["frame_count"],
                0,
            )


if __name__ == "__main__":
    unittest.main()
