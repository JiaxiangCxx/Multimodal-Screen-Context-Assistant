
"""Run keyframe selection on a real ScreenSense session."""

from pathlib import Path

from src.frame_filter import FrameLoader
from src.keyframe_selector import select_keyframes
from src.keyframe_index import save_keyframe_index


def main():
    recordings_dir = Path("recordings")

    sessions = sorted(
        (
            path for path in recordings_dir.glob("session_*")
            if path.is_dir()
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    if not sessions:
        print("No recording sessions found.")
        return

    session = sessions[0]

    loader = FrameLoader(session)
    frames = loader.load_frames()

    decisions = select_keyframes(frames)

    print(f"Session: {session.name}")
    print(f"Total frames: {len(frames)}")

    for decision in decisions:
        print(
            f"Frame {decision.frame_number}: "
            f"selected={decision.selected}, "
            f"reason={decision.reason}"
        )

    index_path = save_keyframe_index(
        session,
        decisions,
    )

    print(
        "Selected keyframes:",
        sum(d.selected for d in decisions),
    )

    print(f"Index saved: {index_path}")


if __name__ == "__main__":
    main()
