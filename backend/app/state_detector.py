"""
State Change Detector
=====================
Compares two consecutive screenshots to determine whether the UI state has
meaningfully changed.  Uses Structural Similarity Index (SSIM) from
scikit-image for a perceptually meaningful comparison.

If SSIM > threshold ⇒ no change (images are nearly identical).
If SSIM ≤ threshold ⇒ state changed, worth sending to the model.
"""

from __future__ import annotations
import base64
import io
import logging

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity as ssim

from app.config import settings

logger = logging.getLogger(__name__)


def decode_screenshot(b64_string: str) -> np.ndarray:
    """Decode a base64 PNG string into a numpy array (grayscale)."""
    if "," in b64_string:
        b64_string = b64_string.split(",", 1)[1]
    img_bytes = base64.b64decode(b64_string)
    img = Image.open(io.BytesIO(img_bytes)).convert("L")  # grayscale
    return np.array(img)


def has_state_changed(
    prev_b64: str | None,
    curr_b64: str,
    threshold: float | None = None,
) -> tuple[bool, float]:
    """
    Compare previous and current screenshots.

    Returns:
        (changed: bool, similarity_score: float)
        - If prev_b64 is None (first screenshot), returns (True, 0.0)
    """
    if prev_b64 is None:
        return True, 0.0

    thr = threshold if threshold is not None else settings.STATE_CHANGE_THRESHOLD

    prev_arr = decode_screenshot(prev_b64)
    curr_arr = decode_screenshot(curr_b64)

    # Resize to match if dimensions differ (e.g. viewport resize)
    if prev_arr.shape != curr_arr.shape:
        logger.info(
            "Screenshots have different dimensions: %s vs %s — treating as changed",
            prev_arr.shape,
            curr_arr.shape,
        )
        return True, 0.0

    score = ssim(prev_arr, curr_arr)
    changed = score <= thr
    logger.info("SSIM score: %.4f | threshold: %.4f | changed: %s", score, thr, changed)
    return changed, score
