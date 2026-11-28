
"""Compare real ScreenSense recording frames."""

from pathlib import Path

from src.frame_filter import FrameLoader
from src.frame_similarity import compare_frames


def main():
    recordings_dir = Path("recordings")

    sessions = sorted(
        recordings_dir.glob("session_*"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    if not sessions:
        print("No recording sessions found.")
        return

    session = sessions[0]
    print(f"\nSession: {session.name}")

    loader = FrameLoader(session)
    frames = loader.load_frames()

    print(f"Total frames: {len(frames)}")

    if len(frames) < 2:
        print("At least two frames are required.")
        return

    for index in range(1, len(frames)):
        previous = frames[index - 1]
        current = frames[index]

        result = compare_frames(
            previous.image,
            current.image,
        )

        print(
            f"\nFrame {previous.number} "
            f"vs Frame {current.number}"
        )

        print(
            f"Exact duplicate: "
            f"{result.exact_duplicate}"
        )

        print(
            f"Changed pixels: "
            f"{result.changed_pixel_percentage:.6f}%"
        )

        print(
            f"Mean difference: "
            f"{result.mean_absolute_difference:.4f}"
        )

        print(
            f"SSIM: {result.ssim_score:.6f}"
        )


if __name__ == "__main__":
    main()
