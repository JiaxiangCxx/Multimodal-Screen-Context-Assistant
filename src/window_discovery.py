import ctypes
from ctypes import wintypes
try:
    from .process_identity import get_process_creation_time
except ImportError:
    from process_identity import get_process_creation_time
user32 = ctypes.WinDLL("user32", use_last_error=True)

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


def validate_approved_window(window):
    """
    Verify an approved window using:
    1. HWND
    2. PID
    3. Process creation time

    Return False if any identity check fails.
    """

    hwnd = window.get("hwnd")
    expected_pid = window.get("pid")
    expected_creation_time = window.get("creation_time")

    if not isinstance(hwnd, int) or hwnd <= 0:
        return False

    if not isinstance(expected_pid, int) or expected_pid <= 0:
        return False

    if not isinstance(expected_creation_time, int):
        return False

    # Check that the HWND exists and belongs to the expected PID.
    if not validate_window_identity(hwnd, expected_pid):
        return False

    # Retrieve the current process creation time.
    actual_creation_time = get_process_creation_time(expected_pid)

    if actual_creation_time is None:
        return False

    # Reject a different process instance.
    if actual_creation_time != expected_creation_time:
        return False

    # Recheck the window identity after querying the process.
    if not validate_window_identity(hwnd, expected_pid):
        return False

    return True


if __name__ == "__main__":
    results = discover_windows()

    print("Discovered windows:", len(results))

    for window in results:
        print(
            f"PID={window['pid']} | "
            f"HWND={window['hwnd']} | "
            f"Title={window['title']}"
        )
