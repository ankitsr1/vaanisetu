"""Stage 0.5 Adaptive CV Preprocessor for blurry, glared, low-DPI & skewed scans.

Computes Laplacian blur score, applies optional 4-point contour perspective
rectification, upscales low-DPI snaps to 300 DPI equivalent, applies gentle
CLAHE glare/contrast equalization in LAB space, and unsharp-masks blurry text
without destructive morphological thinning of Devanagari shirorekha/matras.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

MAX_ENHANCED_DIM = 2400
TARGET_MIN_SHORT_SIDE = 1200


def enhance_handwritten_ink(image: Image.Image) -> Image.Image:
    """Flatten page lighting and lift ink contrast without changing the canvas."""
    try:
        import cv2
    except ImportError:
        with ImageOps.autocontrast(image, cutoff=1) as balanced:
            return balanced.filter(ImageFilter.UnsharpMask(radius=1, percent=70, threshold=3))

    with image.convert("RGB") as rgb:
        lab = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2LAB)
    light = lab[:, :, 0]
    kernel_size = min(41, max(9, min(image.size) // 35)) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    background = cv2.morphologyEx(light, cv2.MORPH_CLOSE, kernel)
    flat = cv2.divide(light, np.maximum(background, 1), scale=245)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=1.4, tileGridSize=(8, 8)).apply(flat)
    with Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)) as balanced:
        return balanced.filter(ImageFilter.UnsharpMask(radius=1, percent=75, threshold=3))


@dataclass(frozen=True)
class ImageQualityReport:
    """Transparent image quality telemetry returned in Document AI JSON responses."""

    sharpness_score: float
    post_sharpness_score: float
    brightness: float
    blur_detected: bool
    glare_detected: bool
    low_dpi_detected: bool
    auto_enhanced: bool
    needs_retake_warning: bool
    enhancements_applied: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sharpness_score": self.sharpness_score,
            "post_sharpness_score": self.post_sharpness_score,
            "brightness": self.brightness,
            "blur_detected": self.blur_detected,
            "glare_detected": self.glare_detected,
            "low_dpi_detected": self.low_dpi_detected,
            "auto_enhanced": self.auto_enhanced,
            "needs_retake_warning": self.needs_retake_warning,
            "enhancements_applied": list(self.enhancements_applied),
        }


def _compute_laplacian_sharpness(gray: np.ndarray) -> float:
    try:
        import cv2  # noqa: PLC0415

        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    except ImportError:
        gx = np.diff(gray.astype(np.float32), axis=1, prepend=0)
        gy = np.diff(gray.astype(np.float32), axis=0, prepend=0)
        lap_var = float(np.var(gx) + np.var(gy))
    score = 100.0 * (1.0 - math.exp(-max(0.0, lap_var) / 140.0))
    return round(min(100.0, max(0.0, score)), 1)


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _try_perspective_dewarp(bgr: np.ndarray, gray: np.ndarray) -> tuple[np.ndarray, bool]:
    """Apply conservative 4-corner document rectification when a crisp quad exists."""
    try:
        import cv2  # noqa: PLC0415
    except ImportError:
        return bgr, False

    h, w = gray.shape[:2]
    total_area = float(h * w)
    if total_area <= 0 or min(h, w) < 120:
        return bgr, False

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return bgr, False

    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < total_area * 0.25 or area > total_area * 0.94:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            pts = approx.reshape(4, 2).astype("float32")
            rect = _order_quad_points(pts)
            tl, tr, br, bl = rect
            width_top = float(np.linalg.norm(tr - tl))
            width_bot = float(np.linalg.norm(br - bl))
            height_left = float(np.linalg.norm(bl - tl))
            height_right = float(np.linalg.norm(br - tr))
            max_w = int(max(width_top, width_bot))
            max_h = int(max(height_left, height_right))
            if max_w < 160 or max_h < 160:
                continue
            dst = np.array(
                [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                dtype="float32",
            )
            mat = cv2.getPerspectiveTransform(rect, dst)
            warped = cv2.warpPerspective(bgr, mat, (max_w, max_h))
            return warped, True
    return bgr, False


def enhance_document_image(
    img: Image.Image,
    *,
    target_min_short_side: int = TARGET_MIN_SHORT_SIDE,
    allow_perspective_dewarp: bool = True,
) -> tuple[Image.Image, ImageQualityReport]:
    """Restore blurred, glared, rotated, or low-DPI scans while protecting Indic matras."""
    enhancements: list[str] = []
    oriented = ImageOps.exif_transpose(img).convert("RGB")
    if oriented.size != img.size:
        enhancements.append("exif_orient")
    if oriented.width < 1 or oriented.height < 1:
        raise ValueError("Image has zero width or height")
    if max(oriented.size) > MAX_ENHANCED_DIM:
        oriented.thumbnail((MAX_ENHANCED_DIM, MAX_ENHANCED_DIM), Image.Resampling.LANCZOS)
        enhancements.append("downscale_2400px")

    rgb = np.asarray(oriented, dtype=np.uint8)
    gray_initial = np.mean(rgb, axis=2).astype(np.uint8)
    sharpness_before = _compute_laplacian_sharpness(gray_initial)
    brightness = round(float(np.mean(gray_initial)), 1)
    contrast_std = float(np.std(gray_initial))
    min_luma = float(np.min(gray_initial))
    ink_span = float(np.percentile(gray_initial, 99)) - min_luma
    glare_ratio = float(np.mean(gray_initial > 245))
    # Distinguish localized specular camera washout from uniform crisp white paper backgrounds,
    # while separately boosting faint low-contrast thermal receipts (pale ink on bright paper).
    glare_detected = (
        glare_ratio >= 0.12
        and brightness >= 175.0
        and (sharpness_before < 75.0 or (glare_ratio < 0.72 and contrast_std < 38.0))
    )
    low_contrast_faint = contrast_std < 28.0 and 8.0 <= ink_span < 110.0
    blur_detected = sharpness_before < 28.0
    low_dpi_detected = min(oriented.size) < target_min_short_side

    try:
        import cv2  # noqa: PLC0415

        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        if allow_perspective_dewarp:
            bgr_dewarped, dewarped = _try_perspective_dewarp(bgr, gray_initial)
            if dewarped:
                bgr = bgr_dewarped
                enhancements.append("perspective_dewarp")

        h, w = bgr.shape[:2]
        short_side = min(h, w)
        if short_side < target_min_short_side and max(h, w) < MAX_ENHANCED_DIM:
            scale = min(
                2.4,
                target_min_short_side / max(1, short_side),
                MAX_ENHANCED_DIM / max(1, h, w),
            )
            if scale > 1.05:
                bgr = cv2.resize(
                    bgr,
                    (max(1, round(w * scale)), max(1, round(h * scale))),
                    interpolation=cv2.INTER_CUBIC,
                )
                enhancements.append("upscale_300dpi")

        if glare_detected or blur_detected or low_contrast_faint or brightness < 95.0:
            lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
            l_chan, a_chan, b_chan = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            l_eq = clahe.apply(l_chan)
            bgr = cv2.cvtColor(cv2.merge((l_eq, a_chan, b_chan)), cv2.COLOR_LAB2BGR)
            enhancements.append("clahe_glare_fix")

        if blur_detected:
            gaussian = cv2.GaussianBlur(bgr, (0, 0), 1.3)
            bgr = cv2.addWeighted(bgr, 1.45, gaussian, -0.45, 0)
            enhancements.append("unsharp_mask")

        out_rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        enhanced_img = Image.fromarray(out_rgb)
    except ImportError:
        enhanced_img = oriented
        w, h = enhanced_img.size
        short_side = min(w, h)
        if short_side < target_min_short_side and max(w, h) < MAX_ENHANCED_DIM:
            scale = min(2.4, target_min_short_side / max(1, short_side))
            enhanced_img = enhanced_img.resize(
                (round(w * scale), round(h * scale)),
                Image.Resampling.LANCZOS,
            )
            enhancements.append("upscale_300dpi")
        if glare_detected or blur_detected or low_contrast_faint or brightness < 95.0:
            enhanced_img = ImageEnhance.Contrast(enhanced_img).enhance(1.22)
            enhancements.append("contrast_equalize")
        if blur_detected:
            enhanced_img = enhanced_img.filter(
                ImageFilter.UnsharpMask(radius=1.5, percent=140, threshold=2)
            )
            enhancements.append("unsharp_mask")

    post_gray = np.mean(np.asarray(enhanced_img, dtype=np.uint8), axis=2).astype(np.uint8)
    sharpness_after = _compute_laplacian_sharpness(post_gray)
    report = ImageQualityReport(
        sharpness_score=sharpness_before,
        post_sharpness_score=sharpness_after,
        brightness=brightness,
        blur_detected=blur_detected,
        glare_detected=glare_detected,
        low_dpi_detected=low_dpi_detected,
        auto_enhanced=bool(enhancements),
        needs_retake_warning=sharpness_before < 8.0 and sharpness_after < 14.0,
        enhancements_applied=enhancements,
    )
    return enhanced_img, report
