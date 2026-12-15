"""Zero-disk sandboxed OPD upload sanitizer: magic bytes, pixel-bomb, EXIF strip & polarity."""

from __future__ import annotations

import hashlib
import io
import time
import warnings
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from backend.pipeline.opd_polarity import is_negative_sheet

MAX_OPD_API_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB hard cap
MAX_OPD_API_PIXELS = 20_000_000  # 20 MP header-only pixel-bomb cap (CWE-400)
MAX_OPD_API_DIM = 8_000  # 8,000 px max edge


class SanitizerError(Exception):
    """Structured HTTP validation error raised before untrusted bytes reach GPU/VLM."""

    def __init__(self, detail: str, *, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class SanitizedUpload:
    """Clean, stripped, metadata-free in-memory RGB image bytes ready for OPD inference."""

    clean_png_bytes: bytes
    image_sha256: str
    width: int
    height: int
    original_format: str
    page_count: int
    auto_inverted: bool
    quality_score: float
    preprocess_ms: float
    bytes_stored_on_disk: int = 0


def _detect_magic_format(data: bytes | bytearray | memoryview) -> str:
    head = bytes(data[:16])
    if len(head) >= 3 and head[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if len(head) >= 8 and head[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    if len(head) >= 5 and head[:5] == b"%PDF-":
        return "PDF"
    raise SanitizerError(
        "Unsupported file signature. Send JPEG, PNG, WebP, or single-page PDF.",
        status_code=415,
    )


def _strip_polyglot_trailing_markers(fmt: str, raw: bytes) -> bytes:
    """Reject or clip polyglot scripts/archives appended after JPEG EOI or PNG IEND."""
    if fmt == "JPEG":
        eoi = raw.rfind(b"\xff\xd9")
        if eoi != -1 and eoi + 2 < len(raw):
            return raw[: eoi + 2]
    elif fmt == "PNG":
        iend = raw.find(b"IEND")
        if iend != -1 and iend + 8 <= len(raw):
            return raw[: iend + 8]
    return raw


def _check_header_bounds(width: int, height: int) -> None:
    if (
        width <= 0
        or height <= 0
        or max(width, height) > MAX_OPD_API_DIM
        or (width * height) > MAX_OPD_API_PIXELS
    ):
        raise SanitizerError(
            f"Image dimensions ({width}x{height}) exceed safety bounds "
            f"(max {MAX_OPD_API_DIM}px side / {MAX_OPD_API_PIXELS:,} pixels).",
            status_code=413,
        )


def _render_pdf_page1_rgb(raw_pdf: bytes) -> tuple[Image.Image, int]:
    try:
        import fitz  # PyMuPDF  # noqa: PLC0415
    except ImportError as exc:
        raise SanitizerError("PDF decoding unavailable.", status_code=415) from exc
    try:
        doc = fitz.open(stream=raw_pdf, filetype="pdf")
    except Exception as exc:
        raise SanitizerError("Unreadable or corrupt PDF document.", status_code=400) from exc
    try:
        page_count = len(doc)
        if page_count < 1:
            raise SanitizerError("Empty PDF document.", status_code=400)
        page = doc[0]
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            raise SanitizerError("Invalid PDF page dimensions.", status_code=400)
        scale = min(2.2, MAX_OPD_API_DIM / max(rect.width, rect.height))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        _check_header_bounds(pix.width, pix.height)
        rgb = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return rgb, page_count
    finally:
        doc.close()


def _compute_quality_score(rgb: Image.Image) -> float:
    """Fast (< 10 ms) gradient & contrast score to detect completely blank/flat sheets."""
    with rgb.convert("L") as gray:
        gray.thumbnail((320, 320), Image.Resampling.BILINEAR)
        arr = np.asarray(gray, dtype=np.float32)
    if arr.size < 16:
        return 0.0
    std_val = float(arr.std())
    gx = np.abs(np.diff(arr, axis=1)).mean()
    gy = np.abs(np.diff(arr, axis=0)).mean()
    edge_energy = float(gx + gy)
    # Uniform blank images have near-zero std and edge energy
    raw_score = min(1.0, (std_val / 45.0) * 0.5 + (edge_energy / 16.0) * 0.5)
    return round(raw_score, 4)


def sanitize_opd_upload(
    raw_upload: bytes | bytearray,
    *,
    reject_blank: bool = True,
) -> SanitizedUpload:
    """Validate, re-encode, strip EXIF/polyglots, preserve full page & zeroize RAM buffer."""
    t0 = time.perf_counter()
    mutable_buf = bytearray(raw_upload)
    try:
        if not mutable_buf:
            raise SanitizerError("Empty upload payload.", status_code=400)
        if len(mutable_buf) > MAX_OPD_API_UPLOAD_BYTES:
            raise SanitizerError(
                f"Upload exceeds {MAX_OPD_API_UPLOAD_BYTES // (1024 * 1024)} MiB limit.",
                status_code=413,
            )

        raw_bytes = bytes(mutable_buf)
        image_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        fmt = _detect_magic_format(raw_bytes)
        clipped_bytes = _strip_polyglot_trailing_markers(fmt, raw_bytes)

        page_count = 1
        rgb_clean: Image.Image | None = None
        if fmt == "PDF":
            rgb_clean, page_count = _render_pdf_page1_rgb(clipped_bytes)
        else:
            prev_max = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = MAX_OPD_API_PIXELS
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", Image.DecompressionBombWarning)
                    with io.BytesIO(clipped_bytes) as bio, Image.open(bio) as probe:
                        if getattr(probe, "is_animated", False):
                            raise SanitizerError(
                                "Animated multi-frame images are unsupported.", status_code=415
                            )
                        _check_header_bounds(*probe.size)
                        with ImageOps.exif_transpose(probe) as upright:
                            with upright.convert("RGB") as rgb_tmp:
                                # Rebuild strictly from raw pixel bytes to strip EXIF/ICC/XMP
                                rgb_clean = Image.frombytes(
                                    "RGB", rgb_tmp.size, rgb_tmp.tobytes()
                                )
            except SanitizerError:
                raise
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise SanitizerError(
                    "Image pixel dimensions exceed safety limits (decompression bomb blocked).",
                    status_code=413,
                ) from exc
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise SanitizerError(
                    "Upload a readable still JPEG, PNG, WebP, or PDF prescription.",
                    status_code=400,
                ) from exc
            finally:
                Image.MAX_IMAGE_PIXELS = prev_max

        assert rgb_clean is not None
        try:
            w, h = rgb_clean.size
            _check_header_bounds(w, h)
            inverted = is_negative_sheet(rgb_clean)
            if inverted:
                inverted_img = ImageOps.invert(rgb_clean)
                rgb_clean.close()
                rgb_clean = inverted_img

            quality_score = _compute_quality_score(rgb_clean)
            if reject_blank and quality_score < 0.015:
                raise SanitizerError(
                    "Uploaded prescription appears completely blank or unreadable.",
                    status_code=422,
                )

            with io.BytesIO() as out_bio:
                # Re-encode without exif/icc_profile/pnginfo so zero metadata survives
                rgb_clean.save(out_bio, format="PNG", optimize=False)
                clean_png_bytes = out_bio.getvalue()
        finally:
            rgb_clean.close()

        return SanitizedUpload(
            clean_png_bytes=clean_png_bytes,
            image_sha256=image_sha256,
            width=w,
            height=h,
            original_format=fmt,
            page_count=page_count,
            auto_inverted=inverted,
            quality_score=quality_score,
            preprocess_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            bytes_stored_on_disk=0,
        )
    finally:
        # Zeroize raw upload buffer in RAM
        mutable_buf[:] = b"\x00" * len(mutable_buf)
