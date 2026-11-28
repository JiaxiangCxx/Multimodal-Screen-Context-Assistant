
"""Persist ScreenSense keyframe decisions."""

import json
import os
import tempfile
from pathlib import Path

from src.keyframe_selector import KeyframeDecision


def _similarity_to_dict(result):
    if result is None:
        return None

    return {
        "exact_duplicate": result.exact_duplicate,
        "changed_pixel_percentage": (
            result.changed_pixel_percentage
        ),
        "mean_absolute_difference": (
            result.mean_absolute_difference
        ),
        "ssim_score": result.ssim_score,
    }


def save_keyframe_index(
    session_dir: str | Path,
    decisions: list[KeyframeDecision],
) -> Path:
    """Save a JSON index without altering original frames."""

    session_dir = Path(session_dir).resolve()
    session_dir.mkdir(parents=True, exist_ok=True)

    output_path = session_dir / "keyframe_index.json"

    entries = []

    for decision in decisions:
        frame_path = decision.frame_path.resolve()

        if not frame_path.is_relative_to(session_dir):
            raise ValueError(
                "Frame path is outside the session folder"
            )

        entries.append({
            "frame_number": decision.frame_number,
            "file": frame_path.relative_to(
                session_dir
            ).as_posix(),
            "captured_at": decision.captured_at,
            "selected": decision.selected,
            "reason": decision.reason,
            "previous_frame_similarity": (
                _similarity_to_dict(
                    decision.previous_frame_similarity
                )
            ),
            "last_keyframe_similarity": (
                _similarity_to_dict(
                    decision.last_keyframe_similarity
                )
            ),
        })

    document = {
        "schema_version": 1,
        "selection_policy": (
            "select_initial_and_all_nonidentical_frames"
        ),
        "total_frames": len(entries),
        "selected_count": sum(
            entry["selected"] for entry in entries
        ),
        "frames": entries,
    }

    # Write a temporary file, then replace the index.
    # This reduces the risk of a partially written index.
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=session_dir,
            prefix=".keyframe_",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)

            json.dump(
                document,
                temp_file,
                indent=2,
            )

        os.replace(temp_path, output_path)

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    return output_path
