
"""Coordinate multiple explicitly approved window recordings."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import os
import threading
import uuid

from src.continuous_capture import RecordingController


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class WorkflowError(RuntimeError):
    pass


class MultiWindowCoordinator:
    """Manage multiple window recorders in one workflow."""

    def __init__(
        self,
        manager,
        root="recordings",
        interval_seconds=1.0,
        max_frames=300,
        recorder_factory=RecordingController,
    ):
        self.manager = manager
        self.root = Path(root).resolve()
        self.interval_seconds = interval_seconds
        self.max_frames = max_frames
        self.recorder_factory = recorder_factory

        self.workflow_id = (
            "workflow_" + uuid.uuid4().hex
        )

        self.workflow_dir = (
            self.root / "workflows" / self.workflow_id
        )

        self._lock = threading.RLock()
        # Serializes lifecycle operations such as start and stop.
        self._lifecycle_lock = threading.RLock()
        # Serialize complete stop operations, including worker joins.
        self._stop_lock = threading.Lock()
        self._recorders = {}
        self._threads = {}
        self._results = {}
        self._identities = {}
        self._state = "idle"
        self._started_at = None
        self._ended_at = None

    def _write_manifest(self):
        """Atomically replace the workflow manifest.

        Caller must hold self._lock.
        """
        self.workflow_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        windows = []

        for hwnd, identity in self._identities.items():
            recorder = self._recorders[hwnd]
            result = self._results.get(hwnd, {})

            windows.append({
                "hwnd": identity.hwnd,
                "pid": identity.pid,
                "title": identity.title,
                "creation_time": identity.creation_time,
                "recorder_state": recorder.state,
                "session_dir": (
                    str(recorder.session_dir)
                    if recorder.session_dir is not None
                    else None
                ),
                "outcome": result.get("outcome", "running"),
                "error": result.get("error"),
            })

        data = {
            "schema_version": 1,
            "workflow_id": self.workflow_id,
            "state": self._state,
            "started_at": self._started_at,
            "ended_at": self._ended_at,
            "windows": windows,
        }

        destination = self.workflow_dir / "workflow.json"
        temporary = self.workflow_dir / "workflow.json.tmp"

        try:
            temporary.write_text(
                json.dumps(data, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def _worker(self, hwnd):
        recorder = self._recorders[hwnd]

        try:
            session_dir = recorder.run()

            result = {
                "outcome": "completed",
                "error": None,
                "session_dir": (
                    str(session_dir)
                    if session_dir is not None
                    else None
                ),
            }

        except Exception as exc:
            result = {
                "outcome": "failed",
                "error": str(exc),
                "session_dir": (
                    str(recorder.session_dir)
                    if recorder.session_dir is not None
                    else None
                ),
            }

        with self._lock:
            self._results[hwnd] = result
            self._refresh_state_locked()
            self._write_manifest()

    def _refresh_state_locked(self):
        """Update workflow state after worker completion."""
        if len(self._results) != len(self._recorders):
            return

        if not self._recorders:
            return

        failures = any(
            result["outcome"] == "failed"
            for result in self._results.values()
        )

        self._state = (
            "completed_with_errors"
            if failures
            else "completed"
        )

        if self._ended_at is None:
            self._ended_at = utc_now()

    
    def start(self, hwnds):
        """Start one recorder for each explicitly approved HWND."""
        hwnds = list(hwnds)

        if not hwnds:
            raise WorkflowError(
                "Select at least one approved window"
            )

        if len(hwnds) != len(set(hwnds)):
            raise WorkflowError(
                "Duplicate window handles are not allowed"
            )

        try:
            # Stop cannot snapshot partially initialized workers.
            with self._lifecycle_lock:
                with self._lock:
                    if self._state != "idle":
                        raise WorkflowError(
                            "Workflow has already started"
                        )

                    approvals = {}

                    for hwnd in hwnds:
                        if not self.manager.is_authorized(hwnd):
                            raise WorkflowError(
                                f"Window {hwnd} is not authorized"
                            )

                        identity = next(
                            (
                                item
                                for item in self.manager.snapshot()
                                if item.hwnd == hwnd
                            ),
                            None,
                        )

                        if identity is None:
                            raise WorkflowError(
                                f"Approval missing for window {hwnd}"
                            )

                        approvals[hwnd] = identity

                    recorders = {}

                    for hwnd in hwnds:
                        recorders[hwnd] = self.recorder_factory(
                            manager=self.manager,
                            hwnd=hwnd,
                            root=self.root,
                            interval_seconds=self.interval_seconds,
                            max_frames=self.max_frames,
                        )

                    self._identities = approvals
                    self._recorders = recorders
                    self._started_at = utc_now()
                    self._state = "starting"

                    self._write_manifest()

                    try:
                        for hwnd in hwnds:
                            thread = threading.Thread(
                                target=self._worker,
                                args=(hwnd,),
                                name=f"ScreenSense-{hwnd}",
                                daemon=False,
                            )

                            self._threads[hwnd] = thread
                            thread.start()

                    except Exception as exc:
                        self._state = "stopping"

                        # A thread that failed to start will
                        # never call _worker() or report a result.
                        for failed_hwnd in hwnds:
                            thread = self._threads.get(failed_hwnd)

                            if thread is None or thread.ident is None:
                                self._results[failed_hwnd] = {
                                    "outcome": "failed",
                                    "error": (
                                        "Worker did not start: "
                                        f"{exc}"
                                    ),
                                    "session_dir": None,
                                }

                        self._write_manifest()

                        raise WorkflowError(
                            f"Unable to start all workers: {exc}"
                        ) from exc


                    if self._state == "starting":
                        self._state = "recording"

                    self._write_manifest()

            return self.workflow_id

        except WorkflowError as exc:
            # Only clean up if startup reached the stopping
            # state. Validation failures do not start workers.
            with self._lock:
                cleanup_needed = self._state == "stopping"

            if cleanup_needed:
                # Both locks have been released before waiting.
                self.stop(timeout=10.0)

            raise


    def pause(self):
        with self._lock:
            if self._state != "recording":
                return

            for hwnd, recorder in self._recorders.items():
                if hwnd not in self._results:
                    recorder.pause()

            self._state = "paused"
            self._write_manifest()

    def resume(self):
        with self._lock:
            if self._state != "paused":
                return

            for hwnd, recorder in self._recorders.items():
                if hwnd not in self._results:
                    recorder.resume()

            self._state = "recording"
            self._write_manifest()

    
    def stop(self, timeout=10.0):
        """Request shutdown and wait up to timeout seconds for workers.

        Concurrent Stop calls are serialized. A timeout is measured from
        each caller's entry, including time spent waiting for another Stop.
        """
        import time

        if timeout < 0:
            raise ValueError("timeout cannot be negative")

        deadline = time.monotonic() + timeout

        # Do not allow two Stop callers to race while joining workers or
        # publishing the final manifest. Do not hold _lock during joins.
        with self._stop_lock:
            with self._lifecycle_lock:
                with self._lock:
                    if self._state == "idle":
                        return True

                    if self._state not in ("completed", "completed_with_errors"):
                        self._state = "stopping"

                    self._write_manifest()
                    recorders = list(self._recorders.values())
                    threads = list(self._threads.values())

                for recorder in recorders:
                    try:
                        recorder.stop()
                    except Exception:
                        pass

            for thread in threads:
                if thread is threading.current_thread():
                    continue
                remaining = max(0.0, deadline - time.monotonic())
                if thread.ident is not None:
                    thread.join(remaining)

            all_finished = all(
                thread is not threading.current_thread()
                and (thread.ident is None or not thread.is_alive())
                for thread in threads
            )

            with self._lock:
                if all_finished:
                    self._refresh_state_locked()
                elif self._state not in ("completed", "completed_with_errors"):
                    # The worker may finish after this timeout and finalize
                    # the workflow later via _refresh_state_locked().
                    self._state = "shutdown_incomplete"
                self._write_manifest()

            return all_finished


    def status(self):
        """Return a snapshot of workflow status."""
        with self._lock:
            return {
                "workflow_id": self.workflow_id,
                "state": self._state,
                "started_at": self._started_at,
                "ended_at": self._ended_at,
                "total_windows": len(self._recorders),
                "finished_windows": len(self._results),
                "results": {
                    hwnd: dict(result)
                    for hwnd, result in self._results.items()
                },
            }
