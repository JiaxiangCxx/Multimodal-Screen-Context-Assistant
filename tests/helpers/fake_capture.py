
"""Asynchronous fake Windows capture for ScreenSense tests.

No real screen capture occurs.
"""

from __future__ import annotations

from pathlib import Path
import threading


class FakeFrame:
    def __init__(self, content=b"simulated-png"):
        self.content = content

    def save_as_image(self, filename):
        Path(filename).write_bytes(self.content)


class FakeCaptureControl:
    def __init__(self):
        self._stop = threading.Event()
        self._finished = threading.Event()

    def stop(self):
        self._stop.set()

    def is_finished(self):
        return self._finished.is_set()

    def wait_for_stop(self, timeout=None):
        return self._stop.wait(timeout)

    def mark_finished(self):
        self._finished.set()


class FakeCapture:
    """Simulate the windows-capture free-threaded API."""

    def __init__(
        self,
        *,
        on_start=None,
        frames=1,
        close_after_frames=True,
        frame_factory=None,
        **kwargs,
    ):
        self.bound_kwargs = kwargs
        self.handlers = {}
        self.on_start = on_start
        self.frames = frames
        self.close_after_frames = close_after_frames
        self.frame_factory = frame_factory or FakeFrame
        self.control = None
        self.worker = None

    def event(self, callback):
        self.handlers[callback.__name__] = callback
        return callback

    def start_free_threaded(self):
        if self.worker is not None:
            raise RuntimeError("Capture already started")

        control = FakeCaptureControl()
        self.control = control

        def capture_worker():
            try:
                if self.on_start is not None:
                    self.on_start(self, control)
                else:
                    for _ in range(self.frames):
                        if control.is_finished():
                            break

                        if control.wait_for_stop(0):
                            break

                        self.handlers["on_frame_arrived"](
                            self.frame_factory(),
                            control,
                        )

                        if control.wait_for_stop(0):
                            break

                    if (
                        self.close_after_frames
                        and not control.wait_for_stop(0)
                    ):
                        self.handlers["on_closed"]()
                    elif not self.close_after_frames:
                        control.wait_for_stop()

            finally:
                control.mark_finished()

        self.worker = threading.Thread(
            target=capture_worker,
            name="FakeCaptureWorker",
            daemon=True,
        )
        self.worker.start()

        return control
