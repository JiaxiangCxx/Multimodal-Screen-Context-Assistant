
from pathlib import Path

from src.frame_filter import FrameLoader

recordings = Path("recordings")

sessions = sorted(
    (
        path for path in recordings.iterdir()
        if path.is_dir() and (path / "metadata.json").exists()
    ),
    key=lambda path: path.stat().st_mtime,
    reverse=True,
)

if not sessions:
    raise SystemExit("No recording sessions found")

session = sessions[0]

print("Session:", session.name)

loader = FrameLoader(session)
frames = loader.load_frames()

print("Frames loaded:", len(frames))

for frame in frames:
    print(
        f"Frame {frame.number}: "
        f"{frame.width}x{frame.height}, "
        f"captured at {frame.captured_at.isoformat()}"
    )

print("Frame loading completed successfully.")
