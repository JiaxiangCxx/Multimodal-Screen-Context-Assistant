"""ScreenSense Phase 3.3: consent-bound, one-window PNG frame sequence.

Development implementation: capture binding and identity checks are not atomic.
Recording runs in a worker thread; no monitor capture fallback exists.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import os
import sys
import threading
import time
import uuid

from .approval_manager import ApprovalManager
from .platform_support import capture_supported, default_capture_factory


class RecordingError(RuntimeError):
    pass


class RecordingController:
    def __init__(self, manager: ApprovalManager, hwnd: int, root: Path,
                 interval_seconds: float = 1.0, max_frames: int = 300,
                 capture_factory=None):
        if interval_seconds < 0.2 or max_frames < 1:
            raise ValueError('Invalid recording limits')
        self.manager, self.hwnd = manager, hwnd
        self.root = Path(root)
        self.interval_seconds, self.max_frames = interval_seconds, max_frames
        self.capture_factory = capture_factory
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.frames = 0
        self.state = 'idle'
        self.session_dir = None
        self.error = None
        self._lock = threading.RLock()
        self._approved_identity = None
        self._capture_control = None
        self._capture_control_lock = threading.Lock()

    def _still_authorized(self):
        """Fail closed if the originally approved PID or creation time changes."""
        if not self.manager.is_authorized(self.hwnd):
            return False
        return any(a == self._approved_identity for a in self.manager.snapshot())

    def pause(self):
        with self._lock:
            if self.state == 'recording':
                self.pause_event.set()
                self.state = 'paused'

    def resume(self):
        with self._lock:
            if self.state == 'paused':
                self.pause_event.clear()
                self.state = 'recording'

    
    def stop(self):
        print("[DEBUG] Stop requested", flush=True)

        self.stop_event.set()

        with self._capture_control_lock:
            control = self._capture_control

        print(
            f"[DEBUG] Capture control available: {control is not None}",
            flush=True
        )

        if control is not None:
            try:
                print("[DEBUG] Calling control.stop()", flush=True)
                control.stop()
                print("[DEBUG] control.stop() returned", flush=True)
            except Exception as exc:
                print(f"[DEBUG] Stop error: {exc}", flush=True)
                self.error = self.error or f"Unable to stop capture: {exc}"

    def _write_metadata(self, data):
        target = self.session_dir / 'metadata.json'
        temp = self.session_dir / 'metadata.json.tmp'
        temp.write_text(json.dumps(data, indent=2), encoding='utf-8')
        os.replace(temp, target)

    def run(self):
        """Blocking call: invoke in a worker, never on the GUI thread."""
        if self.capture_factory is None:
            supported, reason = capture_supported()
            if not supported:
                raise RecordingError(reason)
        if not self.manager.is_authorized(self.hwnd):
            raise RecordingError('Selected window is not approved')
        approval = next((a for a in self.manager.snapshot() if a.hwnd == self.hwnd), None)
        if approval is None:
            raise RecordingError('Approval disappeared')
        self._approved_identity = approval
        factory = self.capture_factory
        if factory is None:
            try:
                factory = default_capture_factory()
            except (ImportError, RuntimeError) as exc:
                raise RecordingError(str(exc)) from exc
        # Explicit HWND binding; no monitor or desktop fallback.
        try:
            capture = factory(cursor_capture=False, monitor_index=None,
                              window_name=None, window_hwnd=self.hwnd)
        except Exception as exc:
            raise RecordingError(f'Unable to bind approved window: {exc}') from exc
        if not self._still_authorized():
            raise RecordingError('Window identity changed before recording')
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
        self.session_dir = self.root / f'session_{stamp}_{uuid.uuid4().hex[:6]}'
        self.session_dir.mkdir(parents=True, exist_ok=False)
        frames_dir = self.session_dir / 'frames'
        frames_dir.mkdir()
        start_time = datetime.now(timezone.utc).isoformat()
        metadata = {'format': 'timestamped_png_sequence', 'status': 'recording',
                    'started_at': start_time, 'ended_at': None,
                    'hwnd': approval.hwnd, 'pid': approval.pid,
                    'title': approval.title, 'frames': [],
                    'interval_seconds': self.interval_seconds,
                    'max_frames': self.max_frames}
        self._write_metadata(metadata)
        self.state = 'recording'
        last_saved = 0.0
        stop_reason = 'user_stopped'

        @capture.event
        def on_frame_arrived(frame, control):
            nonlocal last_saved, stop_reason
            try:
                # Keep the latest control so the GUI can stop an idle window.
                with self._capture_control_lock:
                    self._capture_control = control
                if self.stop_event.is_set():
                    control.stop(); return
                if not self._still_authorized():
                    stop_reason = 'authorization_lost'
                    self.stop_event.set(); control.stop(); return
                if self.pause_event.is_set():
                    return
                now = time.monotonic()
                if now - last_saved < self.interval_seconds:
                    return
                # Verify identity before and after saving, and never commit a
                # frame when authorization is no longer valid.
                name = f'frame_{self.frames + 1:06d}.png'
                partial = frames_dir / f'{name}.partial.png'
                final = frames_dir / name
                try:
                    frame.save_as_image(str(partial))
                    if not self._still_authorized():
                        stop_reason = 'authorization_lost'
                        self.stop_event.set(); control.stop(); return
                    if not partial.exists() or partial.stat().st_size == 0:
                        raise RecordingError('Empty frame')
                    os.replace(partial, final)
                    self.frames += 1
                    metadata['frames'].append({'file': f'frames/{name}',
                        'captured_at': datetime.now(timezone.utc).isoformat()})
                    self._write_metadata(metadata)
                    last_saved = now
                    if self.frames >= self.max_frames:
                        stop_reason = 'frame_limit'
                        self.stop_event.set(); control.stop()
                finally:
                    partial.unlink(missing_ok=True)
            except Exception as exc:
                self.error = str(exc)
                stop_reason = 'capture_error'
                self.stop_event.set()
                control.stop()

        @capture.event
        def on_closed():
            nonlocal stop_reason
            stop_reason = 'window_closed'
            self.stop_event.set()

        
        control = None
        capture_finished = False

        try:
            if not self._still_authorized():
                raise RecordingError(
                    'Authorization lost before capture start'
                )

            print("[DEBUG] Starting free-threaded capture", flush=True)
            control = capture.start_free_threaded()

            with self._capture_control_lock:
                self._capture_control = control

            print("[DEBUG] Capture session started", flush=True)

            while not self.stop_event.is_set():
                if control.is_finished():
                    break

                if not self._still_authorized():
                    stop_reason = 'authorization_lost'
                    self.stop_event.set()
                    break

                self.stop_event.wait(0.1)

            if not control.is_finished():
                print("[DEBUG] Requesting capture shutdown", flush=True)
                control.stop()

            # Wait for a bounded period, without blocking the GUI.
            deadline = time.monotonic() + 3.0

            while not control.is_finished():
                if time.monotonic() >= deadline:
                    self.error = self.error or (
                        'Capture shutdown timed out'
                    )
                    stop_reason = 'capture_error'
                    break

                time.sleep(0.05)

            capture_finished = control.is_finished()

            if capture_finished:
                print("[DEBUG] Capture session exited", flush=True)
            else:
                print("[DEBUG] Capture shutdown timed out", flush=True)

        except Exception as exc:
            self.error = self.error or str(exc)
            stop_reason = 'capture_error'

            # No native capture was started, so there is
            # no active capture to wait for.
            if control is None:
                capture_finished = True

        finally:
            if capture_finished:
                with self._capture_control_lock:
                    self._capture_control = None

                with self._lock:
                    self.state = 'stopped'

                metadata['status'] = stop_reason
                metadata['ended_at'] = (
                    datetime.now(timezone.utc).isoformat()
                )
                metadata['frame_count'] = self.frames

                if self.error:
                    metadata['error'] = self.error

                self._write_metadata(metadata)
            else:
                # Do not mark a potentially active capture as stopped.
                self.error = self.error or (
                    'Capture did not terminate cleanly'
                )

        if self.error:
            raise RecordingError(self.error)
        return self.session_dir
