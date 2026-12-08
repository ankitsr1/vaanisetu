"""Closed-loop Tier-2 high-resolution overlapping tile recovery.

Invoked strictly when Slot B (Vaani-Verify™) detects an OCR/VLM repetition loop,
critical missing fields remain on a 15-30 DPI / blurry input, or dense multi-card
3x10 ECI roll slicing is requested. Zero torch imports (NO_TORCH_OK).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:  # pragma: no cover - optional fallback
    cv2 = None  # type: ignore[assignment]
    _CV2_AVAILABLE = False

MAX_TILE_GRID_DIM = 12
MAX_TILE_PIXEL_SIDE = 1600


def generate_overlapping_tiles(
    image_bgr: np.ndarray,
    rows: int = 2,
    cols: int = 2,
    overlap_ratio: float = 0.14,
    upscale: float = 2.0,
) -> list[tuple[tuple[float, float, float, float], np.ndarray]]:
    """Split a degraded image into bounded overlapping tiles with normalized coordinates."""
    if image_bgr is None or image_bgr.size == 0 or image_bgr.ndim < 2:
        return []
    h, w = image_bgr.shape[:2]
    if h < 40 or w < 40:
        return [((0.0, 0.0, 1.0, 1.0), image_bgr)]

    safe_rows = max(1, min(MAX_TILE_GRID_DIM, int(rows)))
    safe_cols = max(1, min(MAX_TILE_GRID_DIM, int(cols)))
    safe_overlap = max(0.0, min(0.35, float(overlap_ratio)))
    safe_upscale = max(1.0, min(3.0, float(upscale)))

    tile_h = h / float(safe_rows)
    tile_w = w / float(safe_cols)
    ov_y = int(tile_h * safe_overlap)
    ov_x = int(tile_w * safe_overlap)

    tiles: list[tuple[tuple[float, float, float, float], np.ndarray]] = []
    for r in range(safe_rows):
        for c in range(safe_cols):
            y0 = max(0, int(r * tile_h) - ov_y)
            y1 = min(h, int((r + 1) * tile_h) + ov_y)
            x0 = max(0, int(c * tile_w) - ov_x)
            x1 = min(w, int((c + 1) * tile_w) + ov_x)
            if y1 <= y0 or x1 <= x0:
                continue
            crop = image_bgr[y0:y1, x0:x1]
            if (
                _CV2_AVAILABLE
                and cv2 is not None
                and safe_upscale > 1.0
                and max(crop.shape[:2]) < 1200
            ):
                new_w = min(MAX_TILE_PIXEL_SIDE, max(1, int(crop.shape[1] * safe_upscale)))
                new_h = min(MAX_TILE_PIXEL_SIDE, max(1, int(crop.shape[0] * safe_upscale)))
                crop = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)
                blur = cv2.GaussianBlur(crop, (0, 0), sigmaX=1.0)
                crop = cv2.addWeighted(crop, 1.45, blur, -0.45, 0)
            norm_box = (x0 / float(w), y0 / float(h), x1 / float(w), y1 / float(h))
            tiles.append((norm_box, crop))
    return tiles


def run_tier2_tile_recovery(
    image_bgr: np.ndarray,
    ocr_tile_fn: Callable[[np.ndarray], list[dict[str, Any]]],
    rows: int = 2,
    cols: int = 2,
    *,
    overlap_ratio: float = 0.14,
    upscale: float = 2.0,
) -> list[dict[str, Any]]:
    """Run OCR across high-res overlapping tiles, remap bboxes to full-frame, deduplicate O(N)."""
    seen_norm: set[str] = set()
    recovered: list[dict[str, Any]] = []

    for (tx0, ty0, tx1, ty1), tile_img in generate_overlapping_tiles(
        image_bgr,
        rows=rows,
        cols=cols,
        overlap_ratio=overlap_ratio,
        upscale=upscale,
    ):
        tw, th = tx1 - tx0, ty1 - ty0
        for item in ocr_tile_fn(tile_img) or []:
            if not isinstance(item, dict):
                continue
            txt = " ".join(str(item.get("text", "")).split()).strip()
            key = txt.lower()
            if not txt or key in seen_norm:
                continue
            seen_norm.add(key)
            bbox = item.get("bbox")
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                remapped = [
                    round(max(0.0, min(1.0, tx0 + float(bbox[0]) * tw)), 4),
                    round(max(0.0, min(1.0, ty0 + float(bbox[1]) * th)), 4),
                    round(max(0.0, min(1.0, tx0 + float(bbox[2]) * tw)), 4),
                    round(max(0.0, min(1.0, ty0 + float(bbox[3]) * th)), 4),
                ]
            else:
                remapped = [round(tx0, 4), round(ty0, 4), round(tx1, 4), round(ty1, 4)]
            recovered.append({**item, "text": txt, "bbox": remapped, "tier": "tier2_tile"})
    return recovered
