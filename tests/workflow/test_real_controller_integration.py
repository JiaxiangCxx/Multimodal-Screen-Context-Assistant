"""Integration tests: real RecordingController + coordinator, simulated native capture.

No real desktop/window capture occurs. Approval is explicit and local to tests.
"""
import json
import tempfile
import threading
import time
import unittest
from collections import namedtuple
from pathlib import Path

from src.continuous_capture import RecordingController
from src.workflow.multi_window_coordinator import MultiWindowCoordinator

Identity = namedtuple('Identity', 'hwnd pid title creation_time')


class ApprovalStub:
    def __init__(self):
        self._lock = threading.Lock()
        self._approved = {
            hwnd: Identity(hwnd, hwnd + 100, f'Approved {hwnd}', hwnd + 1000)
            for hwnd in (101, 202)
        }

    def is_authorized(self, hwnd):
        with self._lock:
            return hwnd in self._approved

    def snapshot(self):
        with self._lock:
            return list(self._approved.values())

    def revoke(self, hwnd):
        with self._lock:
            self._approved.pop(hwnd, None)


class FrameStub:
    def __init__(self, fail=False):
        self.fail = fail

    def save_as_image(self, path):
        if self.fail:
            raise OSError('simulated PNG write failure')
        Path(path).write_bytes(b'original simulated frame')


class ControlStub:
    def __init__(self):
        self._finished = threading.Event()

    def stop(self):
        self._finished.set()

    def is_finished(self):
        return self._finished.is_set()


class CaptureStub:
    def __init__(self, *, window_hwnd, monitor_index, window_name,
                 cursor_capture, fail_hwnd=None):
        if window_hwnd not in (101, 202) or monitor_index is not None or window_name is not None:
            raise AssertionError('Capture must bind to an approved HWND only')
        self.hwnd = window_hwnd
        self.fail_hwnd = fail_hwnd
        self.handlers = {}

    def event(self, handler):
        self.handlers[handler.__name__] = handler
        return handler

    def start_free_threaded(self):
        control = ControlStub()
        def deliver():
            self.handlers['on_frame_arrived'](
                FrameStub(fail=self.hwnd == self.fail_hwnd), control
            )
        threading.Thread(target=deliver, daemon=True).start()
        return control


class RealControllerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = ApprovalStub()

    def make_coordinator(self, fail_hwnd=None):
        def recorder_factory(**kwargs):
            return RecordingController(
                **kwargs,
                capture_factory=lambda **capture_kwargs: CaptureStub(
                    **capture_kwargs, fail_hwnd=fail_hwnd
                ),
            )
        return MultiWindowCoordinator(
            manager=self.manager, root=self.root,
            interval_seconds=0.2, max_frames=10,
            recorder_factory=recorder_factory,
        )

    def wait_for(self, predicate, seconds=3):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        self.fail('Timed out waiting for capture condition')

    def test_two_real_controllers_have_separate_sessions(self):
        coordinator = self.make_coordinator()
        try:
            coordinator.start([101, 202])
            self.wait_for(lambda: all(r.frames >= 1 for r in coordinator._recorders.values()))
        finally:
            self.assertTrue(coordinator.stop(timeout=5))
        status = coordinator.status()
        self.assertEqual(status['state'], 'completed')
        dirs = [Path(status['results'][h]['session_dir']) for h in (101, 202)]
        self.assertNotEqual(dirs[0], dirs[1])
        for hwnd, directory in zip((101, 202), dirs):
            metadata = json.loads((directory / 'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(metadata['hwnd'], hwnd)
            self.assertGreaterEqual(metadata['frame_count'], 1)
            self.assertTrue((directory / 'frames/frame_000001.png').exists())
        manifest = json.loads((coordinator.workflow_dir / 'workflow.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['state'], 'completed')
        self.assertEqual({w['hwnd'] for w in manifest['windows']}, {101, 202})

    def test_capture_failure_is_isolated_and_reported(self):
        coordinator = self.make_coordinator(fail_hwnd=101)
        try:
            coordinator.start([101, 202])
            self.wait_for(lambda: 101 in coordinator.status()['results'])
            self.wait_for(lambda: coordinator._recorders[202].frames >= 1)
        finally:
            self.assertTrue(coordinator.stop(timeout=5))
        status = coordinator.status()
        self.assertEqual(status['state'], 'completed_with_errors')
        self.assertEqual(status['results'][101]['outcome'], 'failed')
        self.assertIn('simulated PNG write failure', status['results'][101]['error'])
        self.assertEqual(status['results'][202]['outcome'], 'completed')
        failure_dir = Path(status['results'][101]['session_dir'])
        metadata = json.loads((failure_dir / 'metadata.json').read_text(encoding='utf-8'))
        self.assertEqual(metadata['status'], 'capture_error')
        self.assertEqual(metadata['frame_count'], 0)

    def test_revoking_one_window_does_not_stop_other(self):
        coordinator = self.make_coordinator()
        try:
            coordinator.start([101, 202])
            self.wait_for(lambda: all(r.frames >= 1 for r in coordinator._recorders.values()))
            self.manager.revoke(101)
            self.wait_for(lambda: 101 in coordinator.status()['results'])
            self.assertNotIn(202, coordinator.status()['results'])
            self.assertTrue(coordinator._threads[202].is_alive())
        finally:
            self.assertTrue(coordinator.stop(timeout=5))
        self.assertEqual(coordinator.status()['finished_windows'], 2)


if __name__ == '__main__':
    unittest.main()
