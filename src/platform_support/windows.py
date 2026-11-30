"""Windows backend: Win32 window enumeration and Windows Graphics Capture.

This is the original ScreenSense Windows implementation, moved here unchanged
from ``window_discovery.py``, ``process_identity.py`` and ``screensense_app.py``.
"""

import ctypes
from ctypes import wintypes

PLATFORM_NAME = "Windows"
UI_FONT_FAMILY = "Segoe UI"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

EnumWindowsProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
)

user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int

user32.GetWindowTextW.argtypes = [
    wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

kernel32.OpenProcess.argtypes = [
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD,
]
kernel32.OpenProcess.restype = wintypes.HANDLE

kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL

kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def validate_window_identity(hwnd, expected_pid):
    """
    Verify that an HWND still exists and belongs
    to the expected process.
    """

    if not user32.IsWindow(hwnd):
        return False

    actual_pid = wintypes.DWORD(0)

    thread_id = user32.GetWindowThreadProcessId(
        hwnd,
        ctypes.byref(actual_pid)
    )

    if thread_id == 0:
        return False

    if actual_pid.value != expected_pid:
        return False

    return True


def discover_windows():
    windows = []

    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True

        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)

        if not title.value.strip():
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(
            hwnd, ctypes.byref(pid)
        )

        windows.append({
            "hwnd": int(hwnd),
            "pid": pid.value,
            "title": title.value
        })

        return True

    callback_ref = EnumWindowsProc(callback)

    if not user32.EnumWindows(callback_ref, 0):
        raise ctypes.WinError(ctypes.get_last_error())

    return windows


def get_process_creation_time(pid):
    """
    Return the Windows FILETIME creation timestamp
    for the specified process.

    Return None if the process cannot be inspected.
    """

    if not isinstance(pid, int) or pid <= 0:
        return None

    process_handle = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        pid,
    )

    if not process_handle:
        return None

    try:
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel_time = wintypes.FILETIME()
        user_time = wintypes.FILETIME()

        success = kernel32.GetProcessTimes(
            process_handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        )

        if not success:
            return None

        return (
            (creation.dwHighDateTime << 32)
            | creation.dwLowDateTime
        )

    finally:
        kernel32.CloseHandle(process_handle)


def get_process_executable(pid):
    """Return the full executable path of a process, or None."""

    if not isinstance(pid, int) or pid <= 0:
        return None

    handle = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return None

    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(
            handle, 0, buffer, ctypes.byref(size)
        ):
            return None
        return buffer.value or None
    finally:
        kernel32.CloseHandle(handle)


def capture_supported():
    try:
        import windows_capture  # noqa: F401
    except ImportError:
        return False, "Install windows-capture in the active environment."
    return True, ""


def default_capture_factory():
    from windows_capture import WindowsCapture

    return WindowsCapture
