
"""Read and validate ScreenSense recording frames.

Batch 1: frame loading only. No filtering or deletion.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np


class FrameLoadError(Exception):
    """Raised when recording frames cannot be loaded safely."""


@dataclass
class FrameRecord:
    number: int
    path: Path
    captured_at: datetime
    image: np.ndarray

    @property
    def width(self) -> int:
        return self.image.shape[1]

    @property
    def height(self) -> int:
        return self.image.shape[0]


class FrameLoader:
    def __init__(self, session_dir):
        self.session_dir = Path(session_dir).resolve()
        self.metadata_path = self.session_dir / "metadata.json"

    def load_metadata(self):
        if not self.metadata_path.is_file():
            raise FrameLoadError(
                f"Metadata file not found: {self.metadata_path}"
            )

        try:
            with self.metadata_path.open(
                "r", encoding="utf-8"
            ) as file:
                metadata = json.load(file)
        except (OSError, ValueError) as exc:
            raise FrameLoadError(
                f"Unable to read metadata: {exc}"
            ) from exc

        if not isinstance(metadata, dict):
            raise FrameLoadError("Metadata must be a JSON object")

        if metadata.get("format") != "timestamped_png_sequence":
            raise FrameLoadError("Unsupported recording format")

        if metadata.get("status") == "recording":
            raise FrameLoadError(
                "Cannot process an active recording"
            )

        if not isinstance(metadata.get("frames"), list):
            raise FrameLoadError("Invalid frames list")

        return metadata

    def load_frames(self):
        metadata = self.load_metadata()
        records = []
        previous_timestamp = None
        seen_paths = set()

        for index, entry in enumerate(metadata["frames"], start=1):
            if not isinstance(entry, dict):
                raise FrameLoadError(
                    f"Invalid frame entry at position {index}"
                )

            relative_path = entry.get("file")
            timestamp_text = entry.get("captured_at")

            if not isinstance(relative_path, str):
                raise FrameLoadError(
                    f"Missing frame path at position {index}"
                )

            relative = Path(relative_path)

            if (
                relative.is_absolute()
                or relative.suffix.lower() != ".png"
                or len(relative.parts) != 2
                or relative.parts[0] != "frames"
                or relative.parts[1] in (".", "..")
            ):
                raise FrameLoadError(
                    f"Invalid frame path: {relative_path}"
                )

            frame_path = (
                self.session_dir / relative
            ).resolve()

            frames_root = (
                self.session_dir / "frames"
            ).resolve()

            if not frame_path.is_relative_to(frames_root):
                raise FrameLoadError(
                    "Frame path escapes the recording directory"
                )

            if frame_path in seen_paths:
                raise FrameLoadError(
                    f"Duplicate frame entry: {relative_path}"
                )
            seen_paths.add(frame_path)

            if not frame_path.is_file():
                raise FrameLoadError(
                    f"Frame not found: {frame_path}"
                )

            try:
                captured_at = datetime.fromisoformat(
                    timestamp_text
                )
            except (TypeError, ValueError) as exc:
                raise FrameLoadError(
                    f"Invalid timestamp for frame {index}"
                ) from exc

            if captured_at.tzinfo is None:
                raise FrameLoadError(
                    f"Frame {index} has no timezone"
                )

            if (
                previous_timestamp is not None
                and captured_at < previous_timestamp
            ):
                raise FrameLoadError(
                    "Frame timestamps are not chronological"
                )

            previous_timestamp = captured_at

            image = cv2.imread(
                str(frame_path),
                cv2.IMREAD_COLOR
            )

            if image is None or image.size == 0:
                raise FrameLoadError(
                    f"Cannot decode PNG: {frame_path}"
                )

            records.append(
                FrameRecord(
                    number=index,
                    path=frame_path,
                    captured_at=captured_at,
                    image=image,
                )
            )

        expected_count = metadata.get("frame_count")

        if (
            expected_count is not None
            and expected_count != len(records)
        ):
            raise FrameLoadError(
                "Frame count does not match metadata"
            )

        return records
