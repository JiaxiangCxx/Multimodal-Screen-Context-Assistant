
"""Manual test for detecting a closed Windows application."""

from src.window_discovery import (
    discover_windows,
    validate_window_identity,
)


def main():
    windows = discover_windows()

    print("\nAvailable windows:")

    for index, window in enumerate(windows):
        print(
            f"{index}: {window['title']} "
            f"(PID={window['pid']})"
        )

    if not windows:
        print("No windows available for testing.")
        return 1

    try:
        index = int(
            input("\nEnter the number of the window to test: ")
        )

        if index < 0 or index >= len(windows):
            raise ValueError("Window index out of range")

        selected = windows[index]

    except ValueError:
        print("Invalid selection. No test performed.")
        return 1

    hwnd = selected["hwnd"]
    pid = selected["pid"]

    print("\nSelected window:", selected["title"])

    print(
        "Before closing:",
        validate_window_identity(hwnd, pid),
    )

    input(
        "\nClose the selected application window, "
        "then press Enter..."
    )

    print(
        "After closing:",
        validate_window_identity(hwnd, pid),
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
