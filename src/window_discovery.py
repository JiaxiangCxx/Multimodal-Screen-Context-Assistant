"""Cross-platform window discovery and approved-window validation.

The operating-system specific parts live in ``src.platform_support``
(Windows: Win32, macOS: Quartz). On macOS, ``hwnd`` holds the CGWindowID.
"""

try:
    from .platform_support import (
        discover_windows,
        get_process_creation_time,
        validate_window_identity,
    )
except ImportError:  # executed as a plain script from inside src/
    from platform_support import (
        discover_windows,
        get_process_creation_time,
        validate_window_identity,
    )

__all__ = [
    "discover_windows",
    "validate_window_identity",
    "validate_approved_window",
]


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
