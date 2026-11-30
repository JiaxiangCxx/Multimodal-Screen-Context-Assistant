"""macOS backend: Quartz window list, libproc process identity, per-window capture.

Window ids are CGWindowIDs (stored under the ``hwnd`` key for compatibility with
the Windows recording format). Capture is bound to one approved window id and
never falls back to a monitor or the full desktop.

Capturing another application's window requires the macOS Screen Recording
permission for the app that launched ScreenSense (Terminal, iTerm, an IDE, ...):
System Settings > Privacy & Security > Screen Recording. Windows owned by the
ScreenSense process itself can always be captured.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import threading
import time
from pathlib import Path

PLATFORM_NAME = "macOS"
UI_FONT_FAMILY = "Helvetica Neue"

PERMISSION_MESSAGE = (
    "macOS Screen Recording permission is required to capture other "
    "applications. Open System Settings > Privacy & Security > Screen "
    "Recording, enable the app that launched ScreenSense (for example "
    "Terminal), then quit and reopen it."
)

_SCREENCAPTURE = "/usr/sbin/screencapture"


# ---------------------------------------------------------------- Quartz ---

def _quartz():
    try:
        import Quartz
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "pyobjc-framework-Quartz is missing. Install requirements-macos.txt."
        ) from exc
    return Quartz


def _window_info(window_id):
    """Return the CGWindow dictionary for one window id, or None if it is gone."""

    if not isinstance(window_id, int) or window_id <= 0:
        return None

    quartz = _quartz()
    infos = quartz.CGWindowListCopyWindowInfo(
        quartz.kCGWindowListOptionIncludingWindow, window_id
    )
    for info in infos or ():
        if int(info.get("kCGWindowNumber", 0)) == window_id:
            return info
    return None


def _compose_title(owner, name, window_id):
    owner = (owner or "").strip()
    name = (name or "").strip()
    if name and owner and name != owner:
        return f"{name} — {owner}"
    if name or owner:
        # Without Screen Recording permission macOS hides window names, so
        # several windows of one app would otherwise share a title.
        return f"{name or owner} — window {window_id}"
    return ""


def discover_windows():
    """List visible, normal application windows (menu bar, Dock etc. excluded)."""

    quartz = _quartz()
    options = (
        quartz.kCGWindowListOptionOnScreenOnly
        | quartz.kCGWindowListExcludeDesktopElements
    )
    infos = quartz.CGWindowListCopyWindowInfo(options, quartz.kCGNullWindowID)

    windows = []
    for info in infos or ():
        if int(info.get("kCGWindowLayer", -1)) != 0:
            continue
        if float(info.get("kCGWindowAlpha", 1.0)) <= 0.0:
            continue
        bounds = info.get("kCGWindowBounds") or {}
        if float(bounds.get("Width", 0)) < 40 or float(bounds.get("Height", 0)) < 40:
            continue

        window_id = int(info.get("kCGWindowNumber", 0))
        pid = int(info.get("kCGWindowOwnerPID", 0))
        if window_id <= 0 or pid <= 0:
            continue

        title = _compose_title(
            str(info.get("kCGWindowOwnerName") or ""),
            str(info.get("kCGWindowName") or ""),
            window_id,
        )
        if not title:
            continue

        windows.append({"hwnd": window_id, "pid": pid, "title": title})

    return windows


def validate_window_identity(hwnd, expected_pid):
    """Verify that a window id still exists and belongs to the expected process."""

    info = _window_info(hwnd)
    if info is None:
        return False
    return int(info.get("kCGWindowOwnerPID", 0)) == expected_pid


# --------------------------------------------------------------- libproc ---

class _ProcBSDInfo(ctypes.Structure):
    """struct proc_bsdinfo from <sys/proc_info.h>."""

    _fields_ = [
        ("pbi_flags", ctypes.c_uint32),
        ("pbi_status", ctypes.c_uint32),
        ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32),
        ("pbi_ppid", ctypes.c_uint32),
        ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32),
        ("pbi_ruid", ctypes.c_uint32),
        ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32),
        ("pbi_svgid", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * 16),
        ("pbi_name", ctypes.c_char * 32),
        ("pbi_nfiles", ctypes.c_uint32),
        ("pbi_pgid", ctypes.c_uint32),
        ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32),
        ("e_tpgid", ctypes.c_uint32),
        ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64),
        ("pbi_start_tvusec", ctypes.c_uint64),
    ]


_PROC_PIDTBSDINFO = 3
_PROC_PIDPATHINFO_MAXSIZE = 4 * 1024
_libproc = None
_libproc_lock = threading.Lock()


def _proc():
    global _libproc
    with _libproc_lock:
        if _libproc is None:
            path = ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib"
            library = ctypes.CDLL(path, use_errno=True)
            library.proc_pidinfo.argtypes = [
                ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                ctypes.c_void_p, ctypes.c_int,
            ]
            library.proc_pidinfo.restype = ctypes.c_int
            library.proc_pidpath.argtypes = [
                ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
            ]
            library.proc_pidpath.restype = ctypes.c_int
            _libproc = library
        return _libproc


def get_process_creation_time(pid):
    """Return the process start time in microseconds since the epoch, or None."""

    if not isinstance(pid, int) or pid <= 0:
        return None

    info = _ProcBSDInfo()
    size = ctypes.sizeof(info)
    written = _proc().proc_pidinfo(
        pid, _PROC_PIDTBSDINFO, 0, ctypes.byref(info), size
    )
    if written != size or info.pbi_pid != pid:
        return None

    started = info.pbi_start_tvsec * 1_000_000 + info.pbi_start_tvusec
    return int(started) if started > 0 else None


def get_process_executable(pid):
    """Return the executable path of a process, or None."""

    if not isinstance(pid, int) or pid <= 0:
        return None

    buffer = ctypes.create_string_buffer(_PROC_PIDPATHINFO_MAXSIZE)
    length = _proc().proc_pidpath(pid, buffer, _PROC_PIDPATHINFO_MAXSIZE)
    if length <= 0:
        return None
    return os.fsdecode(buffer.value) or None


# --------------------------------------------------------------- capture ---

def has_screen_recording_permission():
    try:
        return bool(_quartz().CGPreflightScreenCaptureAccess())
    except AttributeError:  # macOS < 11 has no preflight API
        return True


def request_screen_recording_permission():
    """Show the system prompt once; macOS ignores repeated requests."""

    try:
        return bool(_quartz().CGRequestScreenCaptureAccess())
    except AttributeError:
        return True


def capture_supported():
    """Whether the capture backend is installed.

    The Screen Recording permission is checked per window when a capture is
    bound (MacWindowCapture), because ScreenSense's own windows never need it.
    """
    try:
        _quartz()
    except RuntimeError as exc:
        return False, str(exc)
    return True, ""


def _write_png(image, destination):
    quartz = _quartz()
    from Foundation import NSURL

    url = NSURL.fileURLWithPath_(str(destination))
    target = quartz.CGImageDestinationCreateWithURL(url, "public.png", 1, None)
    if target is None:
        raise OSError("Could not create PNG destination.")
    quartz.CGImageDestinationAddImage(target, image, None)
    if not quartz.CGImageDestinationFinalize(target):
        raise OSError("Could not write PNG.")


def _capture_with_quartz(window_id, destination):
    quartz = _quartz()
    create = getattr(quartz, "CGWindowListCreateImage", None)
    if create is None:
        return False
    image = create(
        quartz.CGRectNull,
        quartz.kCGWindowListOptionIncludingWindow,
        window_id,
        quartz.kCGWindowImageBoundsIgnoreFraming
        | quartz.kCGWindowImageBestResolution,
    )
    if image is None:
        return False
    if quartz.CGImageGetWidth(image) < 7 or quartz.CGImageGetHeight(image) < 7:
        return False
    _write_png(image, destination)
    return True


def _capture_with_screencapture(window_id, destination):
    """Fallback for macOS versions where CGWindowListCreateImage is unavailable."""

    result = subprocess.run(
        [_SCREENCAPTURE, "-x", "-o", "-t", "png", f"-l{window_id}", str(destination)],
        capture_output=True,
        timeout=15,
        check=False,
    )
    return result.returncode == 0


def capture_window_png(window_id, destination):
    """Write one PNG of exactly this window. Raises RuntimeError on failure."""

    destination = Path(destination)
    destination.unlink(missing_ok=True)

    if not _capture_with_quartz(window_id, destination):
        if not _capture_with_screencapture(window_id, destination):
            raise RuntimeError("macOS could not capture the approved window.")

    if not destination.is_file() or destination.stat().st_size == 0:
        raise RuntimeError("macOS capture produced no image.")


class MacCaptureControl:
    """Mirror of the windows_capture control object (stop / is_finished)."""

    def __init__(self):
        self._stop = threading.Event()
        self._finished = threading.Event()

    def stop(self):
        self._stop.set()

    def is_finished(self):
        return self._finished.is_set()

    def wait(self, timeout=None):
        return self._finished.wait(timeout)


class MacFrame:
    """A frame is captured lazily, only when ScreenSense decides to save it."""

    def __init__(self, window_id):
        self.window_id = window_id

    def save_as_image(self, path):
        capture_window_png(self.window_id, path)


class MacWindowCapture:
    """Subset of ``windows_capture.WindowsCapture`` implemented for macOS.

    Supported: ``@capture.event`` handlers ``on_frame_arrived(frame, control)``
    and ``on_closed()``, ``start()`` (blocking) and ``start_free_threaded()``.
    A frame event is raised every ``frame_interval`` seconds while the window
    is on screen; ScreenSense applies its own recording interval.
    """

    frame_interval = 0.1
    first_frame_timeout = 10.0

    def __init__(self, cursor_capture=False, monitor_index=None,
                 window_name=None, window_hwnd=None):
        if monitor_index is not None or window_name is not None:
            raise ValueError("ScreenSense captures one approved window id only.")
        if not isinstance(window_hwnd, int) or window_hwnd <= 0:
            raise ValueError("A positive window id is required.")

        info = _window_info(window_hwnd)
        if info is None:
            raise ValueError("The approved window no longer exists.")

        owner = int(info.get("kCGWindowOwnerPID", 0))
        if owner != os.getpid() and not has_screen_recording_permission():
            request_screen_recording_permission()
            raise PermissionError(PERMISSION_MESSAGE)

        self.window_id = window_hwnd
        self.cursor_capture = bool(cursor_capture)  # Quartz never draws the cursor.
        self._handlers = {}

    def event(self, handler):
        if handler.__name__ not in ("on_frame_arrived", "on_closed"):
            raise ValueError(f"Unsupported capture event: {handler.__name__}")
        self._handlers[handler.__name__] = handler
        return handler

    def _run(self, control, idle_timeout):
        on_frame = self._handlers.get("on_frame_arrived")
        on_closed = self._handlers.get("on_closed")
        started = time.monotonic()
        delivered = False

        try:
            while not control._stop.is_set():
                info = _window_info(self.window_id)
                if info is None:
                    if on_closed is not None:
                        on_closed()
                    break

                if bool(info.get("kCGWindowIsOnscreen", False)) and on_frame:
                    on_frame(MacFrame(self.window_id), control)
                    delivered = True
                elif (
                    idle_timeout is not None
                    and not delivered
                    and time.monotonic() - started > idle_timeout
                ):
                    # Minimised or on another Space: report it like a closed
                    # capture instead of blocking forever.
                    if on_closed is not None:
                        on_closed()
                    break

                control._stop.wait(self.frame_interval)
        finally:
            control._finished.set()

    def start(self):
        """Blocking capture; returns after a handler calls ``control.stop()``."""

        self._run(MacCaptureControl(), self.first_frame_timeout)

    def start_free_threaded(self):
        control = MacCaptureControl()
        thread = threading.Thread(
            target=self._run,
            args=(control, None),
            name=f"ScreenSenseCapture-{self.window_id}",
            daemon=True,
        )
        thread.start()
        return control


def default_capture_factory():
    _quartz()
    return MacWindowCapture
