"""Detect predominantly dark monochrome forms with a distinct light-ink tail."""

import numpy as np
from PIL import Image


def is_negative_sheet(image: Image.Image) -> bool:
    with image.resize((128, 128), Image.Resampling.BOX) as thumb, thumb.convert("RGB") as rgb:
        pixels = np.asarray(rgb, dtype=np.int16)
    luma = pixels.mean(axis=2)
    low, middle, high = np.percentile(luma, [5, 50, 99])
    chroma = np.percentile(np.ptp(pixels, axis=2), 90)
    return bool(
        middle < 108 and high - middle > 45 and high - middle > middle - low and chroma < 20
    )
