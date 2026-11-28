
"""Import ScreenSense recording sessions into SQLite."""

import json
from datetime import datetime
from pathlib import Path

from src.database.memory_db import MemoryDatabase


def _read_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _parse_timestamp(value):
    timestamp = datetime.fromisoformat(value)

    if timestamp.tzinfo is None:
        raise ValueError(
            "Timestamp must include timezone information"
        )

    return timestamp


def _safe_frame_path(session_dir, relative_path):
    if not isinstance(relative_path, str):
        raise ValueError("Frame path must be a string")

    relative = Path(relative_path)

    if (
        relative.is_absolute()
        or len(relative.parts) != 2
        or relative.parts[0] != "frames"
        or relative.suffix.lower() != ".png"
    ):
        raise ValueError(
            f"Invalid frame path: {relative_path}"
        )

    frames_root = (
        session_dir / "frames"
    ).resolve()

    full_path = (
        session_dir / relative
    ).resolve()

    if not full_path.is_relative_to(frames_root):
        raise ValueError(
            "Frame path escapes the frames directory"
        )

    if not full_path.is_file():
        raise FileNotFoundError(full_path)

    return full_path


def index_session(
    db: MemoryDatabase,
    session_dir: str | Path,
):
    """Index one completed recording session."""

    session_dir = Path(session_dir).resolve()

    metadata = _read_json(
        session_dir / "metadata.json"
    )

    if metadata.get("format") != "timestamped_png_sequence":
        raise ValueError("Unsupported recording format")

    status = metadata.get("status")

    if not isinstance(status, str) or not status:
        raise ValueError("Invalid session status")

    if status == "recording":
        raise ValueError(
            "Cannot index an active recording"
        )

    started_at = _parse_timestamp(
        metadata["started_at"]
    )

    ended_value = metadata.get("ended_at")

    ended_at = (
        _parse_timestamp(ended_value)
        if ended_value is not None
        else None
    )

    frames = metadata.get("frames")

    if not isinstance(frames, list):
        raise ValueError("Invalid frame list")

    if (
        metadata.get("frame_count") is not None
        and metadata["frame_count"] != len(frames)
    ):
        raise ValueError(
            "Metadata frame count mismatch"
        )

    keyframe_path = (
        session_dir / "keyframe_index.json"
    )

    keyframes = {}

    if keyframe_path.exists():
        index_data = _read_json(keyframe_path)

        if index_data.get("total_frames") != len(frames):
            raise ValueError(
                "Keyframe index frame count mismatch"
            )

        entries = index_data.get("frames")

        if not isinstance(entries, list):
            raise ValueError(
                "Invalid keyframe index entries"
            )

        for entry in entries:
            number = entry["frame_number"]

            if number in keyframes:
                raise ValueError(
                    "Duplicate keyframe index entry"
                )

            keyframes[number] = entry

        expected = set(range(1, len(frames) + 1))

        if set(keyframes) != expected:
            raise ValueError(
                "Incomplete keyframe index"
            )

    title = str(
        metadata.get("title") or "Unknown"
    )

    # Temporary application identity.
    # Later batches will use stable executable identity.
    application_key = (
        "title:" + title.casefold()
    )

    frame_entries = []
    previous_timestamp = None

    for number, entry in enumerate(frames, start=1):
        frame_path = _safe_frame_path(
            session_dir,
            entry["file"],
        )

        captured_at = _parse_timestamp(
            entry["captured_at"]
        )

        if captured_at < started_at:
            raise ValueError(
                "Frame predates recording start"
            )

        if (
            ended_at is not None
            and captured_at > ended_at
        ):
            raise ValueError(
                "Frame exceeds recording end"
            )

        if (
            previous_timestamp is not None
            and captured_at < previous_timestamp
        ):
            raise ValueError(
                "Frame timestamps are out of order"
            )

        previous_timestamp = captured_at

        selection = keyframes.get(number)

        if selection is None:
            is_keyframe = True
            reason = "not_analyzed"
        else:
            if selection["file"] != entry["file"]:
                raise ValueError(
                    "Keyframe file path mismatch"
                )

            if (
                selection["captured_at"]
                != entry["captured_at"]
            ):
                raise ValueError(
                    "Keyframe timestamp mismatch"
                )

            if not isinstance(
                selection["selected"], bool
            ):
                raise ValueError(
                    "Invalid keyframe selection value"
                )

            is_keyframe = selection["selected"]
            reason = selection["reason"]

        frame_entries.append({
            "frame_number": number,
            "frame_path": str(frame_path),
            "captured_at": captured_at.isoformat(),
            "is_keyframe": is_keyframe,
            "selection_reason": reason,
        })

    # Validation is complete. Now import atomically.
    with db.connection:
        application_id = db.upsert_application(
            application_key,
            title,
        )

        session_id = db.upsert_session(
            session_key=session_dir.name,
            application_id=application_id,
            session_path=str(session_dir),
            started_at=started_at.isoformat(),
            ended_at=(
                ended_at.isoformat()
                if ended_at is not None
                else None
            ),
            status=status,
        )

        db.replace_session_frames(
            session_id,
            frame_entries,
        )

    return {
        "session": session_dir.name,
        "frames": len(frame_entries),
        "application": title,
    }


def index_all_sessions(
    db: MemoryDatabase,
    recordings_dir="recordings",
):
    """Import every completed recording session."""

    recordings_dir = Path(
        recordings_dir
    ).resolve()

    results = []
    errors = []

    for session_dir in sorted(
        recordings_dir.glob("session_*")
    ):
        if not session_dir.is_dir():
            continue

        try:
            result = index_session(
                db,
                session_dir,
            )
            results.append(result)

        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            json.JSONDecodeError,
        ) as error:
            errors.append({
                "session": session_dir.name,
                "error": str(error),
            })

    return results, errors
