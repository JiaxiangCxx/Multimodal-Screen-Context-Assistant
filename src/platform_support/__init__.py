"""Platform layer for window discovery, process identity and window capture.

ScreenSense keeps one code base for Windows and macOS. Everything that touches
the operating system goes through this package; the rest of the pipeline
(similarity, keyframes, OCR, retrieval, AI) is platform-neutral.

Every backend exposes the same functions:

* ``discover_windows() -> list[dict]`` with ``hwnd``, ``pid`` and ``title``.
  ``hwnd`` is the native window id: an HWND on Windows, a CGWindowID on macOS.
  The key name is kept so recordings stay readable on both platforms.
* ``validate_window_identity(hwnd, pid) -> bool``
* ``get_process_creation_time(pid) -> int | None`` (opaque, platform-specific
  units; only compared for equality against an earlier value on the same OS).
* ``get_process_executable(pid) -> str | None``
* ``capture_supported() -> tuple[bool, str]``
* ``default_capture_factory()`` returning a class compatible with the subset of
  ``windows_capture.WindowsCapture`` that ScreenSense uses.
* ``UI_FONT_FAMILY`` for the Qt style sheets.
"""

import sys

if sys.platform == "win32":
    from . import windows as _backend
elif sys.platform == "darwin":
    from . import macos as _backend
else:
    from . import unsupported as _backend

PLATFORM_NAME = _backend.PLATFORM_NAME
UI_FONT_FAMILY = _backend.UI_FONT_FAMILY

discover_windows = _backend.discover_windows
validate_window_identity = _backend.validate_window_identity
get_process_creation_time = _backend.get_process_creation_time
get_process_executable = _backend.get_process_executable
capture_supported = _backend.capture_supported
default_capture_factory = _backend.default_capture_factory

__all__ = [
    "PLATFORM_NAME",
    "UI_FONT_FAMILY",
    "discover_windows",
    "validate_window_identity",
    "get_process_creation_time",
    "get_process_executable",
    "capture_supported",
    "default_capture_factory",
]
