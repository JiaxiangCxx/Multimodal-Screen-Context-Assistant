
"""Tests for ScreenSense frame similarity."""

import unittest

import cv2
import numpy as np

from src.frame_similarity import compare_frames


class TestFrameSimilarity(unittest.TestCase):

    def setUp(self):
        self.original = np.zeros(
            (200, 300, 3),
            dtype=np.uint8,
        )

    def test_identical_frames(self):
        result = compare_frames(
            self.original,
            self.original.copy(),
        )

        self.assertTrue(result.exact_duplicate)
        self.assertEqual(
            result.changed_pixel_percentage, 0.0
        )
        self.assertEqual(
            result.mean_absolute_difference, 0.0
        )
        self.assertAlmostEqual(
            result.ssim_score, 1.0
        )

    def test_small_visual_change(self):
        modified = self.original.copy()

        cv2.putText(
            modified,
            "ERROR",
            (20, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            1,
        )

        result = compare_frames(
            self.original,
            modified,
        )

        self.assertFalse(result.exact_duplicate)
        self.assertGreater(
            result.changed_pixel_percentage, 0
        )
        self.assertLess(
            result.ssim_score, 1.0
        )

    def test_large_visual_change(self):
        modified = np.full_like(
            self.original, 255
        )

        result = compare_frames(
            self.original,
            modified,
        )

        self.assertFalse(result.exact_duplicate)
        self.assertEqual(
            result.changed_pixel_percentage, 100.0
        )
        self.assertAlmostEqual(
            result.mean_absolute_difference, 255.0
        )

    def test_small_color_difference(self):
        modified = np.full_like(
            self.original, 3
        )

        result = compare_frames(
            self.original,
            modified,
        )

        self.assertFalse(result.exact_duplicate)
        self.assertEqual(
            result.changed_pixel_percentage, 0.0
        )
        self.assertGreater(
            result.mean_absolute_difference, 0.0
        )

    def test_different_dimensions(self):
        different = np.zeros(
            (100, 300, 3),
            dtype=np.uint8,
        )

        with self.assertRaises(ValueError):
            compare_frames(
                self.original,
                different,
            )


if __name__ == "__main__":
    unittest.main()
