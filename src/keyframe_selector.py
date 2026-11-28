
"""Conservative keyframe selection for ScreenSense.

Original recorded PNGs are never modified or deleted.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.frame_filter import FrameRecord
from src.frame_similarity import (
    SimilarityResult,
    compare_frames,
)


@dataclass
class KeyframeDecision:
    frame_number: int
    frame_path: Path
    captured_at: str
    selected: bool
    reason: str
    previous_frame_similarity: SimilarityResult | None
    last_keyframe_similarity: SimilarityResult | None


def _compare_or_none(
    first: np.ndarray,
    second: np.ndarray,
) -> SimilarityResult | None:
    """Return None when dimensions differ."""

    if first.shape != second.shape:
        return None

    return compare_frames(first, second)


def select_keyframes(
    frames: list[FrameRecord],
) -> list[KeyframeDecision]:
    """Select every distinct visual state.

    Only exact duplicates of the last selected keyframe
    are excluded from the selected keyframe set.
    """

    if not frames:
        return []

    decisions = []

    previous_frame = None
    last_keyframe = None

    for frame in frames:
        if previous_frame is None:
            decision = KeyframeDecision(
                frame_number=frame.number,
                frame_path=frame.path,
                captured_at=frame.captured_at.isoformat(),
                selected=True,
                reason="initial_frame",
                previous_frame_similarity=None,
                last_keyframe_similarity=None,
            )

            last_keyframe = frame

        else:
            previous_similarity = _compare_or_none(
                previous_frame.image,
                frame.image,
            )

            keyframe_similarity = _compare_or_none(
                last_keyframe.image,
                frame.image,
            )

            if keyframe_similarity is None:
                selected = True
                reason = "dimensions_changed"

            elif keyframe_similarity.exact_duplicate:
                selected = False
                reason = "exact_duplicate"

            else:
                selected = True
                reason = "visual_change"

            decision = KeyframeDecision(
                frame_number=frame.number,
                frame_path=frame.path,
                captured_at=frame.captured_at.isoformat(),
                selected=selected,
                reason=reason,
                previous_frame_similarity=previous_similarity,
                last_keyframe_similarity=keyframe_similarity,
            )

            if selected:
                last_keyframe = frame

        decisions.append(decision)
        previous_frame = frame

    return decisions
