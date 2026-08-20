import io
from typing import Any

import cv2
import numpy as np
from PIL import Image

from backend.config import settings


def check_image_basic(data: bytes) -> dict[str, Any]:
    """Cheap pre-checks: readable file, minimum resolution, darkness, blur."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
    except Exception:
        return {
            "ok": False,
            "issues": ["The image could not be read. Please upload a valid photo."],
            "width": 0,
            "height": 0,
            "mean_brightness": 0.0,
            "blur_score": 0.0,
        }

    width, height = img.size
    issues: list[str] = []

    if (
        width < settings.MIN_IMAGE_DIMENSION
        or height < settings.MIN_IMAGE_DIMENSION
    ):
        issues.append(
            f"The image is too small ({width}x{height}). Please take a closer photo of the nutrition label."
        )

    try:
        gray = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
        brightness = float(gray.mean())
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    except Exception:
        brightness = 0.0
        blur_score = 0.0

    if brightness < settings.MIN_BRIGHTNESS:
        issues.append(
            "The image is too dark. Please retake the photo with better lighting."
        )

    if blur_score < settings.MIN_BLUR_SCORE:
        issues.append(
            "The image appears blurry. Please hold the camera steady, move closer to the label, and retake the photo."
        )

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "width": width,
        "height": height,
        "mean_brightness": round(brightness, 1),
        "blur_score": round(blur_score, 1),
    }