
"""Tests for the ScreenSense multi-window coordinator."""

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from src.approval_manager import ApprovalManager
from src.workflow.multi_window_coordinator import (
    MultiWindowCoordinator,
    WorkflowError,
)


class FakeRecorder:
    """Simulate the existing RecordingController."""

    def __init__(
        self,
        manager,
        hwnd,
        root,
        interval_seconds=1.0,
        max_frames=300,
    ):
        self.manager = manager
        self.hwnd = hwnd
        self.root = Path(root)
        self.state = "idle"
        self.session_dir = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

    def run(self):
        if not self.manager.is_authorized(self.hwnd):
            raise RuntimeError("Authorization missing")

        self.state = "recording"

        self.session_dir = (
            self.root / f"fake_session_{self.hwnd}"
        )

        while not self._stop_event.wait(0.01):
            if not self.manager.is_authorized(self.hwnd):
                break

        self.state = "stopped"
        return self.session_dir

    def pause(self):
        if self.state == "recording":
            self._pause_event.set()
            self.state = "paused"

    def resume(self):
        if self.state == "paused":
            self._pause_event.clear()
            self.state = "recording"

    def stop(self):
        self._stop_event.set()


class FailingRecorder(FakeRecorder):
    def run(self):
        raise RuntimeError("Simulated capture failure")


class TestMultiWindowCoordinator(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.manager = ApprovalManager(
            validate=lambda data: True,
            process_creation_time=lambda pid: pid + 1000,
        )

        for hwnd in (101, 202):
            approved = self.manager.approve({
                "hwnd": hwnd,
                "pid": hwnd + 10,
                "title": f"Test Window {hwnd}",
            })

            self.assertTrue(approved)

    def tearDown(self):
        self.temp.cleanup()

    def create_coordinator(
        self,
        recorder_factory=FakeRecorder,
    ):
        return MultiWindowCoordinator(
            manager=self.manager,
            root=self.root,
            recorder_factory=recorder_factory,
        )

    def test_reject_unapproved_window(self):
        coordinator = self.create_coordinator()

        with self.assertRaises(WorkflowError):
            coordinator.start([999])

        self.assertEqual(
            coordinator.status()["state"],
            "idle",
        )

    def test_reject_duplicate_window(self):
        coordinator = self.create_coordinator()

        with self.assertRaises(WorkflowError):
            coordinator.start([101, 101])

    def test_multiple_windows_start_and_stop(self):
        coordinator = self.create_coordinator()

        workflow_id = coordinator.start([101, 202])

        self.assertTrue(
            workflow_id.startswith("workflow_")
        )

        self.assertEqual(
            coordinator.status()["total_windows"],
            2,
        )

        stopped = coordinator.stop(timeout=5)

        self.assertTrue(stopped)

        status = coordinator.status()

        self.assertEqual(
            status["finished_windows"],
            2,
        )

        self.assertEqual(
            status["state"],
            "completed",
        )

    def test_pause_and_resume(self):
        coordinator = self.create_coordinator()

        coordinator.start([101, 202])

        try:
            # Allow simulated worker threads to enter run().
            time.sleep(0.05)

            coordinator.pause()

            self.assertEqual(
                coordinator.status()["state"],
                "paused",
            )

            coordinator.resume()

            self.assertEqual(
                coordinator.status()["state"],
                "recording",
            )

        finally:
            self.assertTrue(
                coordinator.stop(timeout=5)
            )

    def test_manifest_created(self):
        coordinator = self.create_coordinator()

        coordinator.start([101, 202])

        self.assertTrue(
            coordinator.stop(timeout=5)
        )

        manifest_path = (
            coordinator.workflow_dir / "workflow.json"
        )

        self.assertTrue(manifest_path.exists())

        data = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )

        self.assertEqual(
            data["schema_version"],
            1,
        )

        self.assertEqual(
            len(data["windows"]),
            2,
        )

        self.assertEqual(
            data["state"],
            "completed",
        )

    def test_capture_failure_recorded(self):
        coordinator = self.create_coordinator(
            recorder_factory=FailingRecorder
        )

        coordinator.start([101])

        self.assertTrue(
            coordinator.stop(timeout=5)
        )

        status = coordinator.status()

        self.assertEqual(
            status["state"],
            "completed_with_errors",
        )

        self.assertEqual(
            status["results"][101]["outcome"],
            "failed",
        )


    def test_stop_requested_during_startup(self):
        """Stop must wait for startup and stop every worker."""
        startup_entered = threading.Event()
        release_startup = threading.Event()
        stop_finished = threading.Event()
        errors = []
        results = []

        class SlowStartupRecorder(FakeRecorder):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)

                if self.hwnd == 202:
                    startup_entered.set()

                    if not release_startup.wait(timeout=5):
                        raise RuntimeError(
                            "Startup was not released"
                        )

        coordinator = self.create_coordinator(
            recorder_factory=SlowStartupRecorder
        )

        def start_workflow():
            try:
                coordinator.start([101, 202])
            except Exception as exc:
                errors.append(exc)

        def stop_workflow():
            try:
                results.append(
                    coordinator.stop(timeout=5)
                )
            except Exception as exc:
                errors.append(exc)
            finally:
                stop_finished.set()

        start_thread = threading.Thread(
            target=start_workflow,
            daemon=True,
        )

        stop_thread = threading.Thread(
            target=stop_workflow,
            daemon=True,
        )

        try:
            start_thread.start()

            self.assertTrue(
                startup_entered.wait(timeout=2),
                "Startup did not reach window 202",
            )

            stop_thread.start()

            # Stop must not finish while startup is blocked.
            self.assertFalse(
                stop_finished.wait(timeout=0.1),
                "Stop finished before startup was released",
            )

        finally:
            release_startup.set()

            start_thread.join(timeout=5)
            stop_thread.join(timeout=5)

            # Cleanup if an assertion or worker failed.
            coordinator.stop(timeout=5)

        self.assertFalse(
            start_thread.is_alive(),
            "Start thread did not finish",
        )

        self.assertFalse(
            stop_thread.is_alive(),
            "Stop thread did not finish",
        )

        self.assertFalse(errors, str(errors))

        self.assertEqual(results, [True])

        status = coordinator.status()

        self.assertEqual(
            status["finished_windows"],
            2,
        )

        self.assertEqual(
            status["state"],
            "completed",
        )

        self.assertFalse(
            any(
                thread.is_alive()
                for thread in coordinator._threads.values()
            ),
            "A recording worker is still running",
        )

    def test_partial_worker_startup_failure_cleanup(self):
        """Already-started workers must stop if a later start fails."""
        coordinator = self.create_coordinator()

        real_start = threading.Thread.start
        start_count = [0]

        def simulated_start(thread):
            if thread.name.startswith("ScreenSense-"):
                start_count[0] += 1

                if start_count[0] == 2:
                    raise RuntimeError(
                        "Simulated second worker startup failure"
                    )

            return real_start(thread)

        with patch.object(
            threading.Thread,
            "start",
            simulated_start,
        ):
            with self.assertRaisesRegex(
                WorkflowError,
                "Unable to start all workers",
            ):
                coordinator.start([101, 202])

        status = coordinator.status()

        self.assertEqual(start_count[0], 2)

        self.assertFalse(
            any(
                thread.is_alive()
                for thread in coordinator._threads.values()
            ),
            "A recording thread remained active",
        )

        self.assertEqual(
            status["finished_windows"],
            2,
        )

        self.assertEqual(
        status["state"],
        "completed_with_errors",
        )

        self.assertEqual(
            status["results"][202]["outcome"],
            "failed",
        )

        self.assertIn(
            "Simulated second worker startup failure",
            status["results"][202]["error"],
        )

        manifest_path = (
            coordinator.workflow_dir / "workflow.json"
        )

        self.assertTrue(manifest_path.exists())

        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )

        self.assertEqual(
        manifest["state"],
        "completed_with_errors",
        )

        failed_windows = [
            window
            for window in manifest["windows"]
            if window["hwnd"] == 202
        ]

        self.assertEqual(len(failed_windows), 1)

        self.assertEqual(
            failed_windows[0]["outcome"],
            "failed",
        )

    def test_simultaneous_stop_requests(self):
        """Two concurrent Stop requests must finish safely."""
        coordinator = self.create_coordinator()
        coordinator.start([101, 202])

        # Wait until both fake recorders enter run().
        deadline = time.monotonic() + 2

        while time.monotonic() < deadline:
            if all(
                recorder.state == "recording"
                for recorder in coordinator._recorders.values()
            ):
                break

            time.sleep(0.01)

        self.assertTrue(
            all(
                recorder.state == "recording"
                for recorder in coordinator._recorders.values()
            ),
            "Recorders did not enter the recording state",
        )

        barrier = threading.Barrier(3)
        results = []
        errors = []
        results_lock = threading.Lock()

        def request_stop():
            try:
                barrier.wait(timeout=3)

                result = coordinator.stop(timeout=5)

                with results_lock:
                    results.append(result)

            except Exception as exc:
                with results_lock:
                    errors.append(exc)

        stop_threads = [
            threading.Thread(
                target=request_stop,
                name=f"ConcurrentStop-{i}",
                daemon=True,
            )
            for i in range(2)
        ]

        try:
            for thread in stop_threads:
                thread.start()

            # Release both Stop requests together.
            barrier.wait(timeout=3)

            for thread in stop_threads:
                thread.join(timeout=5)

            self.assertFalse(
                any(
                    thread.is_alive()
                    for thread in stop_threads
                ),
                "A Stop request did not finish",
            )

            self.assertFalse(errors, str(errors))

            self.assertEqual(
                sorted(results),
                [True, True],
            )

            status = coordinator.status()

            self.assertEqual(
                status["finished_windows"],
                2,
            )

            self.assertEqual(
                status["state"],
                "completed",
            )

            self.assertFalse(
                any(
                    thread.is_alive()
                    for thread in coordinator._threads.values()
                ),
                "A recording worker remained active",
            )

            manifest = json.loads(
                (
                    coordinator.workflow_dir / "workflow.json"
                ).read_text(encoding="utf-8")
            )

            self.assertEqual(
                manifest["state"],
                "completed",
            )

            self.assertEqual(
                len(manifest["windows"]),
                2,
            )

        finally:
            # Ensure cleanup even if an assertion fails.
            coordinator.stop(timeout=5)

            for thread in stop_threads:
                thread.join(timeout=1)

    def test_shutdown_timeout_then_eventual_completion(self):
        """Timeout must report an active worker, then allow finalization."""
        release_worker = threading.Event()
        worker_entered = threading.Event()

        class SlowStoppingRecorder(FakeRecorder):
            def run(self):
                self.state = "recording"
                worker_entered.set()
                # Deliberately ignore stop until the test releases us.
                release_worker.wait(timeout=5)
                self.state = "stopped"
                return self.root / f"fake_session_{self.hwnd}"

        coordinator = self.create_coordinator(SlowStoppingRecorder)
        coordinator.start([101])
        self.assertTrue(worker_entered.wait(timeout=2))
        try:
            self.assertFalse(coordinator.stop(timeout=0.02))
            self.assertEqual(coordinator.status()["state"], "shutdown_incomplete")
            self.assertEqual(coordinator.status()["finished_windows"], 0)
            manifest = json.loads(
                (coordinator.workflow_dir / "workflow.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["state"], "shutdown_incomplete")
        finally:
            release_worker.set()
            self.assertTrue(coordinator.stop(timeout=5))
        self.assertEqual(coordinator.status()["state"], "completed")
        self.assertEqual(coordinator.status()["finished_windows"], 1)

    def test_concurrent_stop_with_timeout_and_recovery(self):
        """A timed-out Stop must not prevent a later successful Stop."""
        release_worker = threading.Event()
        worker_entered = threading.Event()
        first_done = threading.Event()
        results = []
        errors = []

        class DelayedRecorder(FakeRecorder):
            def run(self):
                self.state = "recording"
                worker_entered.set()
                release_worker.wait(timeout=5)
                self.state = "stopped"
                return self.root / f"fake_session_{self.hwnd}"

        coordinator = self.create_coordinator(DelayedRecorder)
        coordinator.start([101])
        self.assertTrue(worker_entered.wait(timeout=2))

        def first_stop():
            try:
                results.append(coordinator.stop(timeout=0.02))
            except Exception as exc:
                errors.append(exc)
            finally:
                first_done.set()

        thread = threading.Thread(target=first_stop, daemon=True)
        try:
            thread.start()
            self.assertTrue(first_done.wait(timeout=2))
            self.assertEqual(results, [False])
            self.assertEqual(coordinator.status()["state"], "shutdown_incomplete")
        finally:
            release_worker.set()
            thread.join(timeout=2)
            self.assertTrue(coordinator.stop(timeout=5))
        self.assertFalse(errors, str(errors))
        self.assertEqual(coordinator.status()["state"], "completed")

if __name__ == "__main__":
    unittest.main()
