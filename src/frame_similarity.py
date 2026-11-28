
"""Computer vision similarity measurements for ScreenSense."""

from dataclasses import dataclass

import cv2
import numpy as np
from skimage.metrics import structural_similarity


@dataclass(frozen=True)
class SimilarityResult:
    exact_duplicate: bool
    changed_pixel_percentage: float
    mean_absolute_difference: float
    ssim_score: float


def compare_frames(
    image_a: np.ndarray,
    image_b: np.ndarray,
    pixel_tolerance: int = 5,
) -> SimilarityResult:
    """Compare two decoded OpenCV BGR images."""

    if not isinstance(image_a, np.ndarray) or not isinstance(
        image_b, np.ndarray
    ):
        raise ValueError("Both frames must be NumPy arrays")

    if image_a.shape != image_b.shape:
        raise ValueError(
            "Frames must have identical dimensions"
        )

    if (
        image_a.ndim != 3
        or image_a.shape[2] != 3
        or image_a.dtype != np.uint8
        or image_b.dtype != np.uint8
    ):
        raise ValueError(
            "Expected uint8 BGR images with three channels"
        )

    if min(image_a.shape[:2]) < 7:
        raise ValueError(
            "Images must be at least 7x7 pixels"
        )

    if not 0 <= pixel_tolerance <= 255:
        raise ValueError(
            "Pixel tolerance must be between 0 and 255"
        )

    # 1. Exact pixel comparison.
    exact_duplicate = bool(
        np.array_equal(image_a, image_b)
    )

    # 2. Absolute difference per color channel.
    difference = cv2.absdiff(image_a, image_b)

    mean_absolute_difference = float(
        np.mean(difference)
    )

    # A pixel counts as changed when any BGR channel
    # differs by more than the tolerance.
    changed_mask = np.any(
        difference > pixel_tolerance,
        axis=2,
    )

    changed_pixel_percentage = float(
        np.mean(changed_mask) * 100.0
    )

    # 3. Structural similarity on grayscale images.
    gray_a = cv2.cvtColor(
        image_a, cv2.COLOR_BGR2GRAY
    )
    gray_b = cv2.cvtColor(
        image_b, cv2.COLOR_BGR2GRAY
    )

    ssim_score = float(
        structural_similarity(
            gray_a,
            gray_b,
            data_range=255,
        )
    )

    return SimilarityResult(
        exact_duplicate=exact_duplicate,
        changed_pixel_percentage=changed_pixel_percentage,
        mean_absolute_difference=mean_absolute_difference,
        ssim_score=ssim_score,
    )
