
"""Unit tests for conservative keyframe selection."""

import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from src.frame_filter import FrameRecord
from src.keyframe_selector import select_keyframes


class TestKeyframeSelector(unittest.TestCase):

    def make_frame(self, number, image):
        return FrameRecord(
            number=number,
            path=Path(
                f"frames/frame_{number:06d}.png"
            ),
            captured_at=datetime.now(timezone.utc),
            image=image,
        )

    def test_empty_input(self):
        self.assertEqual(select_keyframes([]), [])

    def test_exact_duplicates(self):
        image = np.zeros(
            (100, 100, 3),
            dtype=np.uint8,
        )

        frames = [
            self.make_frame(1, image.copy()),
            self.make_frame(2, image.copy()),
            self.make_frame(3, image.copy()),
        ]

        decisions = select_keyframes(frames)

        self.assertEqual(
            [d.selected for d in decisions],
            [True, False, False],
        )

    def test_single_pixel_change(self):
        original = np.zeros(
            (100, 100, 3),
            dtype=np.uint8,
        )

        modified = original.copy()
        modified[50, 50, 0] = 1

        frames = [
            self.make_frame(1, original),
            self.make_frame(2, modified),
        ]

        decisions = select_keyframes(frames)

        self.assertEqual(
            [d.selected for d in decisions],
            [True, True],
        )

    def test_return_to_previous_state(self):
        image_a = np.zeros(
            (100, 100, 3),
            dtype=np.uint8,
        )

        image_b = np.full_like(image_a, 255)

        frames = [
            self.make_frame(1, image_a),
            self.make_frame(2, image_b),
            self.make_frame(3, image_a.copy()),
        ]

        decisions = select_keyframes(frames)

        self.assertEqual(
            [d.selected for d in decisions],
            [True, True, True],
        )

    def test_dimension_change(self):
        first = np.zeros(
            (100, 100, 3),
            dtype=np.uint8,
        )

        second = np.zeros(
            (120, 100, 3),
            dtype=np.uint8,
        )

        decisions = select_keyframes([
            self.make_frame(1, first),
            self.make_frame(2, second),
        ])

        self.assertTrue(decisions[1].selected)
        self.assertEqual(
            decisions[1].reason,
            "dimensions_changed",
        )


if __name__ == "__main__":
    unittest.main()
