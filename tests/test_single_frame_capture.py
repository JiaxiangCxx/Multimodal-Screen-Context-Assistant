"""Fake capture backend tests; no actual Windows frames are created in CI."""
import tempfile
import unittest
from pathlib import Path
from src.approval_manager import ApprovalManager
from src.single_frame_capture import capture_one_frame, CaptureDenied


class FakeControl:
    def stop(self):
        pass


class FakeFrame:
    def save_as_image(self, path):
        Path(path).write_bytes(b'fake image bytes for isolated unit test')


class FakeCapture:
    def __init__(self, **kwargs):
        assert kwargs['window_hwnd'] == 100
        assert kwargs['monitor_index'] is None
        assert kwargs['window_name'] is None
        self.callbacks = {}

    def event(self, fn):
        self.callbacks[fn.__name__] = fn
        return fn

    def start(self):
        self.callbacks['on_frame_arrived'](FakeFrame(), FakeControl())
        self.callbacks['on_closed']()


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.valid = True
        self.manager = ApprovalManager(lambda d: self.valid, lambda pid: 1234)
        self.window = {'hwnd': 100, 'pid': 42, 'title': 'Test Window'}

    def test_unapproved_fails_without_instantiating_capture(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CaptureDenied):
                capture_one_frame(self.manager, 100, Path(d), FakeCapture)
            self.assertFalse(list(Path(d).iterdir()))

    def test_approved_frame_saved_to_explicit_output(self):
        self.assertTrue(self.manager.approve(self.window))
        with tempfile.TemporaryDirectory() as d:
            result = capture_one_frame(self.manager, 100, Path(d), FakeCapture)
            self.assertTrue(result.image_path.exists())
            self.assertEqual(result.pid, 42)
            self.assertEqual(len(list(Path(d).glob('*.png'))), 1)

    def test_revoked_fails(self):
        self.manager.approve(self.window)
        self.manager.revoke(100)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CaptureDenied):
                capture_one_frame(self.manager, 100, Path(d), FakeCapture)

    def test_invalidated_fails(self):
        self.manager.approve(self.window)
        self.valid = False
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CaptureDenied):
                capture_one_frame(self.manager, 100, Path(d), FakeCapture)

    def test_invalidation_during_frame_removes_temporary_file(self):
        self.manager.approve(self.window)
        outer = self
        class InvalidatingFrame:
            def save_as_image(self, path):
                Path(path).write_bytes(b'partial')
                outer.valid = False
        class InvalidatingCapture(FakeCapture):
            def start(self):
                self.callbacks['on_frame_arrived'](InvalidatingFrame(), FakeControl())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CaptureDenied):
                capture_one_frame(self.manager, 100, Path(d), InvalidatingCapture)
            self.assertFalse(list(Path(d).iterdir()))


if __name__ == '__main__':
    unittest.main()
