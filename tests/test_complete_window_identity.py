
"""Manual test for complete Windows window identity."""

from src.window_discovery import (
    discover_windows,
    validate_approved_window,
)
from src.process_identity import get_process_creation_time


def main():
    windows = discover_windows()

    notepad_windows = [
        window
        for window in windows
        if "Notepad" in window["title"]
    ]

    if not notepad_windows:
        print("No Notepad window found. Open Notepad and retry.")
        return 1

    window = notepad_windows[0]

    creation_time = get_process_creation_time(
        window["pid"]
    )

    if creation_time is None:
        print("Could not retrieve process creation time.")
        return 1

    approved_window = {
        **window,
        "creation_time": creation_time,
    }

    print("Selected window:", window["title"])

    print(
        "Valid identity:",
        validate_approved_window(approved_window),
    )

    incorrect_window = {
        **approved_window,
        "creation_time": creation_time + 1,
    }

    print(
        "Incorrect creation time:",
        validate_approved_window(incorrect_window),
    )

    input(
        "\nClose the selected Notepad window, "
        "then press Enter..."
    )

    print(
        "After closing:",
        validate_approved_window(approved_window),
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
