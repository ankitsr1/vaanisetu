"""Auto-crop, 15-30 DPI enhancer, label-echo blocker, and clean Key-Value/JSON extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from backend.pipeline.doc_spatial_verifier import (
    is_garbled_mixed_case_token,
    is_valid_person_name,
    resolve_pan_names_spatially,
    tighten_colored_card_crop,
)

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:  # pragma: no cover - optional fallback for stripped headless images
    cv2 = None  # type: ignore[assignment]
    _CV2_AVAILABLE = False

# O(1) single-pass OCR spacing & character-confusion normalizer
_OCR_FIX_MAP: dict[str, str] = {
    "incometaxdepartment": "INCOME TAX DEPARTMENT",
    "incometaxdept": "INCOME TAX DEPARTMENT",
    "incometax": "INCOME TAX",
    "taxdepartment": "TAX DEPARTMENT",
    "govt.ofindla": "GOVT. OF INDIA",
    "govt.ofindia": "GOVT. OF INDIA",
    "govtofindla": "GOVT. OF INDIA",
    "govtofindia": "GOVT. OF INDIA",
    "ofindla": "OF INDIA",
    "companyname": "COMPANY NAME",
    "fathersname": "Father's Name",
    "dateofblrth": "Date of Birth",
    "dateofbirth": "Date of Birth",
    "permanentaccountnumbercard": "Permanent Account Number Card",
    "permanentaccountnumber": "Permanent Account Number",
}
_OCR_FIX_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _OCR_FIX_MAP) + r")\b",
    re.IGNORECASE,
)

# Strictly rejected field values (printed form labels, placeholders, headers, watermarks)
_LABEL_ECHO_SET: frozenset[str] = frozenset(
    {
        "name",
        "full name",
        "holder name",
        "father name",
        "father's name",
        "fathers name",
        "mother name",
        "mother's name",
        "date of birth",
        "dob",
        "birth date",
        "signature",
        "signaturo",
        "photo",
        "photograph",
        "permanent account number",
        "permanent account number card",
        "e-permanent account number card",
        "e permanent account number card",
        "pan",
        "pan card",
        "pan number",
        "income tax department",
        "govt. of india",
        "govt of india",
        "government of india",
        "company name",
        "fold",
        "cut",
        "null",
        "none",
        "n/a",
        "na",
        "absent",
        "null (absent)",
        "not found",
        "unknown",
        "-",
        "--",
        "---",
    }
)

_NOISE_EXACT_RE = re.compile(
    r"^(?:"
    r"fold|cut|photo|signature|signaturo|bre[r]?/signatur\w*|"
    r"redmi\s+note\s+\d+\s*\w*|shot\s+on\s+.+|mi\s+dual\s+camera|"
    r"ai\s+quad\s+camera|watermark|[\W_]+|/[a-z]{1,2}|[a-z]{1,2}/"
    r")$",
    re.IGNORECASE,
)

# Markdown / decorative garbage stripper for clean plain-text presentation
_MD_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s*|[-*•]+\s+|>\s*)")
_MD_RULE_RE = re.compile(r"^\s*[-*_]{3,}\s*$")
_MD_INLINE_RE = re.compile(r"[`*_~#]+")

_PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
_DATE_RE = re.compile(r"\b(\d{2}[/-]\d{2}[/-]\d{4})\b")
_FUZZY_DATE_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(\d{2})([/-]?\s*)(\d{2})([/-]?\s*)((?:19|20)\d{2})"
    r"(?![A-Za-z0-9])"
)
_DOB_CTX_RE = re.compile(r"(?:DOB|BIRTH|D\.O\.B)\s*[:.\-]?\s*$", re.IGNORECASE)
_MONTH_MAX_DAYS: dict[int, int] = {2: 29, 4: 30, 6: 30, 9: 30, 11: 30}


def extract_valid_dates(text: str) -> list[tuple[str, int]]:
    """Extract (DD/MM/YYYY, start_idx) pairs including low-DPI single-slash drops."""
    found: list[tuple[str, int]] = []
    seen_spans: set[tuple[int, int]] = set()
    for m in _FUZZY_DATE_RE.finditer(text or ""):
        dd_s, sep1, mm_s, sep2, yyyy_s = m.groups()
        has_sep = bool(sep1.strip() or sep2.strip())
        if not has_sep:
            prefix = (text or "")[max(0, m.start() - 20) : m.start()]
            if not _DOB_CTX_RE.search(prefix):
                continue
        dd, mm, yyyy = int(dd_s), int(mm_s), int(yyyy_s)
        if not (1900 <= yyyy <= 2099 and 1 <= mm <= 12):
            continue
        if not (1 <= dd <= _MONTH_MAX_DAYS.get(mm, 31)):
            continue
        span = (m.start(), m.end())
        if span not in seen_spans:
            seen_spans.add(span)
            found.append((f"{dd_s}/{mm_s}/{yyyy_s}", m.start()))
    return found


def extract_first_valid_date(text: str) -> str | None:
    """Return the first calendar-valid DD/MM/YYYY date (rescuing single-slash OCR drops)."""
    dates = extract_valid_dates(text)
    return dates[0][0] if dates else None
_GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_AADHAAR_RE = re.compile(r"\b(\d{4}\s?\d{4}\s?\d{4})\b")
_AMOUNT_RE = re.compile(
    r"(?:Total(?:\s+Amount)?|Grand\s+Total|Net\s+Payable|Fee|Amount|Rs\.?|INR|₹)"
    r"\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([0-9,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_CURRENCY_SYMBOL_RE = re.compile(r"(?:₹|Rs\.?|INR)\s*([0-9,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_INVOICE_NO_RE = re.compile(
    r"(?:Invoice\s*(?:No\.?|#)|Inv\s*No\.?)\s*[:\-]?\s*([A-Z0-9/\-]{3,24})",
    re.IGNORECASE,
)
_KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 '&()/.-]{1,42})\s*[:\-]\s+(.+)$")

SCHEMA_FIELDS: dict[str, tuple[str, ...]] = {
    "ID_PAN": (
        "document_type",
        "issuing_authority",
        "pan_number",
        "holder_name",
        "father_name",
        "date_of_birth",
        "pan_entity_type",
    ),
    "ID_AADHAAR": (
        "document_type",
        "aadhaar_number",
        "holder_name",
        "date_of_birth",
        "gender",
    ),
    "GST_INVOICE": (
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "supplier_gstin",
        "buyer_name",
        "buyer_gstin",
        "total_amount",
    ),
    "MEDICAL_OPD": (
        "hospital_name",
        "patient_name",
        "diagnosis",
        "medications",
        "follow_up_date",
    ),
    "GENERIC_DOCUMENT": (
        "title",
        "date",
        "reference_number",
        "summary_text",
    ),
}

_PAN_4TH_CHAR_MAP: dict[str, str] = {
    "P": "Individual",
    "C": "Company",
    "H": "Hindu Undivided Family (HUF)",
    "F": "Firm / Partnership",
    "A": "Association of Persons (AOP)",
    "T": "Trust",
    "B": "Body of Individuals (BOI)",
    "L": "Local Authority",
    "J": "Artificial Juridical Person",
    "G": "Government",
}

_MISSING_HINTS: dict[str, str] = {
    "father_name": (
        "Father's Name could not be read reliably (label echoed or blurred). "
        "Try cropping closer to the card."
    ),
    "holder_name": "Holder Name was not clearly legible in the uploaded image.",
    "pan_number": "10-character PAN number was not detected clearly.",
    "date_of_birth": "Date of Birth (DD/MM/YYYY) was not readable.",
    "supplier_gstin": "15-character Supplier GSTIN was not found.",
    "buyer_gstin": "Buyer GSTIN was not present on the invoice.",
    "total_amount": "Invoice grand total amount was not detected.",
}


@dataclass
class AutoCropResult:
    image: np.ndarray
    was_cropped: bool
    original_size: tuple[int, int]
    cropped_size: tuple[int, int]
    crop_note: str | None = None


@dataclass
class LowDpiPrepResult:
    image: np.ndarray
    original_width: int
    original_height: int
    estimated_dpi: int
    upscale_factor: float
    low_dpi_detected: bool
    force_vlm_fusion: bool
    was_auto_cropped: bool = False
    quality_note: str | None = None


@dataclass
class MissingFieldDetail:
    field: str
    label: str
    reason: str


@dataclass
class CleanExtractionResult:
    document_type: str
    extracted_data: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    missing_details: list[dict[str, str]] = field(default_factory=list)
    clean_lines: list[dict[str, Any]] = field(default_factory=list)
    clean_plain_text: str = ""
    dropped_garbage_count: int = 0
    rejected_label_echo_count: int = 0
    needs_vlm_refinement: bool = False


def auto_crop_document_card(image: np.ndarray) -> AutoCropResult:
    """Strip mobile screenshot black letterbox bars & crop tightly to the document card."""
    orig_h, orig_w = image.shape[:2]
    if orig_h < 80 or orig_w < 80 or not _CV2_AVAILABLE or cv2 is None:
        return AutoCropResult(image, False, (orig_w, orig_h), (orig_w, orig_h))

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image

    # Step 1: Remove solid dark phone-gallery letterbox strips (top/bottom/left/right)
    row_means = gray.mean(axis=1)
    row_stds = gray.std(axis=1)
    active_rows = np.where((row_means > 24.0) | (row_stds > 18.0))[0]

    col_means = gray.mean(axis=0)
    col_stds = gray.std(axis=0)
    active_cols = np.where((col_means > 24.0) | (col_stds > 18.0))[0]

    y0, y1 = 0, orig_h
    x0, x1 = 0, orig_w
    letterbox_trimmed = False

    if len(active_rows) > 40 and len(active_cols) > 40:
        cand_y0 = int(active_rows[0])
        cand_y1 = int(active_rows[-1]) + 1
        # Find largest contiguous vertical non-black band (isolates photo inside phone screenshot)
        non_black = (row_means > 24.0) | (row_stds > 18.0)
        best_start, best_len = 0, 0
        cur_start, cur_len = 0, 0
        for idx, flag in enumerate(non_black):
            if flag:
                if cur_len == 0:
                    cur_start = idx
                cur_len += 1
                if cur_len > best_len:
                    best_start, best_len = cur_start, cur_len
            else:
                cur_len = 0
        if best_len >= int(orig_h * 0.22) and best_len < int(orig_h * 0.88):
            y0, y1 = best_start, best_start + best_len
            letterbox_trimmed = True
        elif (cand_y1 - cand_y0) < int(orig_h * 0.92):
            y0, y1 = cand_y0, cand_y1
            letterbox_trimmed = True

        cand_x0, cand_x1 = int(active_cols[0]), int(active_cols[-1]) + 1
        if (cand_x1 - cand_x0) < int(orig_w * 0.94):
            x0, x1 = cand_x0, cand_x1
            letterbox_trimmed = True

    cropped = image[y0:y1, x0:x1]
    ch, cw = cropped.shape[:2]

    # Step 2: Strip bottom camera watermark bar (e.g., phone brand footer) if inside dark edge
    if ch > 200:
        sub_gray = cv2.cvtColor(cropped, cv2.COLOR_BGR2GRAY) if cropped.ndim == 3 else cropped
        bottom_band = sub_gray[int(ch * 0.88) :, :]
        dark_watermark = bottom_band.mean() < 55.0 or (
            letterbox_trimmed and bottom_band.mean() < 65.0
        )
        if dark_watermark:
            cropped = cropped[: int(ch * 0.90), :]
            ch, cw = cropped.shape[:2]

    # Step 3: HSV color-chroma card isolation first, then proportional Canny contour crop
    card_cropped = False
    if ch > 160 and cw > 160:
        hsv_cropped, did_hsv = tighten_colored_card_crop(cropped)
        if did_hsv:
            cropped = hsv_cropped
            ch, cw = cropped.shape[:2]
            card_cropped = True
        else:
            sub_gray = cv2.cvtColor(cropped, cv2.COLOR_BGR2GRAY) if cropped.ndim == 3 else cropped
            blurred = cv2.GaussianBlur(sub_gray, (5, 5), 0)
            edges = cv2.Canny(blurred, 40, 140)
            k_sz = max(9, min(23, (min(cw, ch) // 60) | 1))
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_sz, k_sz))
            closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                bx, by, bw, bh = cv2.boundingRect(largest)
                area_ratio = (bw * bh) / float(cw * ch)
                if 0.30 <= area_ratio <= 0.86 and bw >= 160 and bh >= 100:
                    pad_x = max(8, int(bw * 0.025))
                    pad_y = max(8, int(bh * 0.025))
                    nx0, ny0 = max(0, bx - pad_x), max(0, by - pad_y)
                    nx1, ny1 = min(cw, bx + bw + pad_x), min(ch, by + bh + pad_y)
                    cropped = cropped[ny0:ny1, nx0:nx1]
                    ch, cw = cropped.shape[:2]
                    card_cropped = True

    was_cropped = letterbox_trimmed or card_cropped
    note = (
        f"Auto-cropped document frame ({orig_w}x{orig_h} -> {cw}x{ch}px) "
        "to remove borders/watermarks."
        if was_cropped
        else None
    )
    return AutoCropResult(cropped, was_cropped, (orig_w, orig_h), (cw, ch), note)


def prepare_low_dpi_image(
    image: np.ndarray,
    declared_dpi: float | None = None,
    target_min_width: int = 1280,
    enable_auto_crop: bool = True,
) -> LowDpiPrepResult:
    """Auto-crop screenshot borders first, then upscale & sharpen 15-30 DPI / blurry images fast."""
    crop_res = (
        auto_crop_document_card(image)
        if enable_auto_crop
        else AutoCropResult(
            image,
            False,
            (image.shape[1], image.shape[0]),
            (image.shape[1], image.shape[0]),
        )
    )
    work_img = crop_res.image
    h, w = work_img.shape[:2]
    longest = max(h, w)

    inferred_dpi = (
        int(round(declared_dpi))
        if declared_dpi and declared_dpi > 0
        else (int(round(w / 3.375)) if longest < 680 else int(round(w / 8.27)))
    )
    is_low_dpi = (declared_dpi is not None and declared_dpi <= 60.0) or (longest < 640)
    is_blurry = False
    if _CV2_AVAILABLE and cv2 is not None:
        gray = cv2.cvtColor(work_img, cv2.COLOR_BGR2GRAY) if work_img.ndim == 3 else work_img
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        # Do not misclassify tiny blank/uniform cards (< 140px handled separately by low-DPI branch)
        is_blurry = 1.0 < lap_var < 55.0 and longest >= 140

    # Skip upscaling when an already-cropped card is >= 900px wide to avoid 3.0 MP CPU stalls
    skip_upscale_cropped = crop_res.was_cropped and w >= 900

    if skip_upscale_cropped or (not is_low_dpi and not is_blurry):
        enhanced_work = work_img
        if skip_upscale_cropped and is_blurry and _CV2_AVAILABLE and cv2 is not None:
            denoised_fast = cv2.bilateralFilter(work_img, 5, 35, 35)
            blur_g = cv2.GaussianBlur(denoised_fast, (0, 0), sigmaX=1.0)
            enhanced_work = cv2.addWeighted(denoised_fast, 1.35, blur_g, -0.35, 0)
        return LowDpiPrepResult(
            image=enhanced_work,
            original_width=w,
            original_height=h,
            estimated_dpi=max(inferred_dpi, 72),
            upscale_factor=1.0,
            low_dpi_detected=False,
            force_vlm_fusion=crop_res.was_cropped,
            was_auto_cropped=crop_res.was_cropped,
            quality_note=crop_res.crop_note,
        )

    capped_target = min(max(640, target_min_width), 1280)
    base_scale = 1.5 if (is_blurry and not is_low_dpi) else 2.0
    scale = min(6.0, max(base_scale, capped_target / max(1, longest)))
    if longest * scale > 1280 and scale > 2.0:
        scale = max(2.0, 1280.0 / max(1, longest))
    if not enable_auto_crop:
        scale = min(scale, max(1.0, 1280.0 / max(1, longest)))
    new_w, new_h = int(round(w * scale)), int(round(h * scale))
    if _CV2_AVAILABLE and cv2 is not None:
        upscaled = cv2.resize(work_img, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)
        pixel_count = new_w * new_h
        if upscaled.ndim == 3 and upscaled.shape[2] == 3:
            # Use O(N) edge-preserving bilateral filter on > 600px bitmaps (15x faster than NLM)
            denoised = (
                cv2.bilateralFilter(upscaled, 5, 35, 35)
                if pixel_count > 360_000
                else cv2.fastNlMeansDenoisingColored(upscaled, None, 5, 5, 7, 15)
            )
            lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=1.9, tileGridSize=(8, 8))
            l_eq = clahe.apply(l_ch)
            enhanced = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        else:
            enhanced = (
                cv2.bilateralFilter(upscaled, 5, 35, 35)
                if pixel_count > 360_000
                else cv2.fastNlMeansDenoising(upscaled, None, 5, 7, 15)
            )
        blurred = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.15)
        sharpened = cv2.addWeighted(enhanced, 1.50, blurred, -0.50, 0)
    else:  # pragma: no cover - Pillow fallback
        from PIL import Image, ImageFilter  # noqa: PLC0415

        pil_src = Image.fromarray(work_img[:, :, ::-1] if work_img.ndim == 3 else work_img)
        pil_up = pil_src.resize((new_w, new_h), Image.Resampling.LANCZOS)
        pil_sharp = pil_up.filter(ImageFilter.UnsharpMask(radius=1.2, percent=145, threshold=2))
        arr = np.asarray(pil_sharp)
        sharpened = arr[:, :, ::-1].copy() if arr.ndim == 3 else arr.copy()

    parts: list[str] = []
    if crop_res.crop_note:
        parts.append(crop_res.crop_note)
    if longest < 140:
        parts.append(
            f"Extremely low resolution ({w}x{h}px, ~{inferred_dpi} DPI): "
            "unreadable fields are reported under Missing Information instead of guessing."
        )
    else:
        parts.append(
            f"Low-resolution/DPI input ({w}x{h}px -> {new_w}x{new_h}px, "
            f"{scale:.1f}x, ~{inferred_dpi} DPI) enhanced."
        )

    return LowDpiPrepResult(
        image=sharpened,
        original_width=w,
        original_height=h,
        estimated_dpi=inferred_dpi,
        upscale_factor=round(scale, 2),
        low_dpi_detected=is_low_dpi,
        force_vlm_fusion=(longest >= 140),
        was_auto_cropped=crop_res.was_cropped,
        quality_note=" ".join(parts),
    )


def crop_field_roi_below_label(
    image: np.ndarray,
    label_bbox: list[float],
    upscale: float = 3.5,
) -> np.ndarray | None:
    """Crop & enhance the strip directly below a field label bbox for 2nd-pass OCR."""
    if len(label_bbox) != 4 or not _CV2_AVAILABLE or cv2 is None:
        return None
    h, w = image.shape[:2]
    x0, y0, x1, y1 = label_bbox
    if max(x1, y1) <= 1.05:
        px0, py0, px1, py1 = int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)
    else:
        px0, py0, px1, py1 = int(x0), int(y0), int(x1), int(y1)
    box_h = max(16, py1 - py0)
    roi_x0 = max(0, px0 - int(w * 0.04))
    roi_x1 = min(w, max(px1 + int(w * 0.16), px0 + int(w * 0.45)))
    roi_y0 = max(0, py1 - int(box_h * 0.15))
    roi_y1 = min(h, py1 + int(box_h * 2.4))
    if roi_x1 - roi_x0 < 20 or roi_y1 - roi_y0 < 12:
        return None
    roi = image[roi_y0:roi_y1, roi_x0:roi_x1]
    enlarged = cv2.resize(
        roi,
        (int(roi.shape[1] * upscale), int(roi.shape[0] * upscale)),
        interpolation=cv2.INTER_LANCZOS4,
    )
    blur = cv2.GaussianBlur(enlarged, (0, 0), sigmaX=1.0)
    return cv2.addWeighted(enlarged, 1.55, blur, -0.55, 0)


def sanitize_plain_display_text(raw: str) -> str:
    """Strip Markdown punctuation (#, *, -, ---, backticks) into clean human-readable text."""
    clean_rows: list[str] = []
    for line in (raw or "").splitlines():
        if _MD_RULE_RE.match(line):
            continue
        stripped = _MD_PREFIX_RE.sub("", line).strip()
        stripped = _MD_INLINE_RE.sub("", stripped).strip()
        stripped = re.sub(r"\s{2,}", " ", stripped)
        if stripped:
            clean_rows.append(stripped)
    return "\n".join(clean_rows)


def is_field_label_echo(field_key: str, value: Any) -> bool:
    """Return True if value echoes a printed card label, header, or null placeholder."""
    if value is None:
        return True
    text = sanitize_plain_display_text(str(value)).strip()
    if not text:
        return True
    low = re.sub(r"[:/\-\s]+", " ", text.lower()).strip()
    if field_key == "document_type":
        return low in {
            "document type",
            "income tax department",
            "incometaxdepartment",
            "govt of india",
            "govt. of india",
            "government of india",
            "fold",
            "cut",
            "photo",
            "signature",
            "null",
            "none",
            "n/a",
            "na",
            "absent",
            "null (absent)",
            "not found",
            "unknown",
            "-",
            "--",
            "---",
        }
    if low in _LABEL_ECHO_SET:
        return True
    if field_key in {
        "holder_name",
        "father_name",
        "patient_name",
        "supplier_name",
        "buyer_name",
    }:
        if any(
            cue in low
            for cue in (
                "father's name",
                "father name",
                "fathers name",
                "income tax",
                "incometax",
                "department",
                "govt of india",
                "govt. of india",
                "permanent account",
                "date of birth",
                "signature",
                "union of india",
                "republic of india",
                "driving license",
                "driving licence",
                "election commission",
                "identity card",
                "passport",
                "पिता का नाम",
                "नाम name",
            )
        ):
            return True
        if _NOISE_EXACT_RE.match(text):
            return True
    return False


def normalize_ocr_line(text: str) -> str:
    """Fix merged OCR words and Latin character confusions in O(L)."""
    cleaned = re.sub(r"\s+", " ", sanitize_plain_display_text(text))
    if not cleaned:
        return ""
    cleaned = _OCR_FIX_RE.sub(lambda m: _OCR_FIX_MAP[m.group(0).lower()], cleaned)
    cleaned = re.sub(r"\b([A-Z]{3,})DAS\b", r"\1 DAS", cleaned)
    return cleaned.strip()


def is_garbled_ocr_token(text: str, confidence: float | None = None) -> bool:
    """Reject OCR gibberish, watermarks, and low-confidence Devanagari-as-Latin noise."""
    s = (text or "").strip()
    if not s:
        return True
    if _PAN_RE.search(s) or _DATE_RE.search(s) or _GSTIN_RE.search(s) or _AADHAAR_RE.search(s):
        return False
    if _NOISE_EXACT_RE.match(s):
        return True
    if len(s) <= 2 and not s.isdigit():
        return True

    if is_garbled_mixed_case_token(s):
        return True

    conf = 1.0 if confidence is None else float(confidence)
    if conf < 0.62:
        return True

    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 4 and all("A" <= c <= "Z" or "a" <= c <= "z" for c in letters):
        vowels = sum(1 for c in letters if c.lower() in "aeiouy")
        if vowels == 0 and not s.isupper():
            return True
        if vowels == 0 and len(letters) >= 5 and conf < 0.85:
            return True
        if s[0].islower() and any(c.isupper() for c in s[1:]) and "/" not in s:
            return True
        if "/" in s and conf < 0.82 and any(
            frag in s.lower() for frag in ("brer", "signaturo", "hsta")
        ):
            return True
    return False


def format_clean_summary(
    document_type: str, data: dict[str, Any], missing: list[str]
) -> str:
    """Produce a clean, well-mannered plain-text summary with ZERO #, *, or --- symbols."""
    lines: list[str] = [f"Document Category: {document_type.replace('_', ' ')}"]
    for k, v in data.items():
        if v is None or str(v).strip() == "":
            continue
        pretty_k = k.replace("_", " ").title()
        lines.append(f"{pretty_k}: {v}")
    if missing:
        pretty_missing = ", ".join(m.replace("_", " ").title() for m in missing)
        lines.append(f"Missing Information: {pretty_missing}")
    return "\n".join(lines)


def compute_missing_fields(doc_type: str, data: dict[str, Any]) -> list[str]:
    """Return expected schema keys that are absent/empty for a given document type."""
    missing, _ = _compute_missing_details(doc_type, data)
    return missing


def _compute_missing_details(
    doc_type: str, data: dict[str, Any]
) -> tuple[list[str], list[dict[str, str]]]:
    expected = SCHEMA_FIELDS.get(doc_type, SCHEMA_FIELDS["GENERIC_DOCUMENT"])
    effective = [
        k
        for k in expected
        if not (
            doc_type == "ID_PAN"
            and data.get("pan_entity_type") == "Company"
            and k == "father_name"
        )
    ]
    missing = [k for k in effective if not data.get(k)]
    details = [
        {
            "field": k,
            "label": k.replace("_", " ").title(),
            "reason": _MISSING_HINTS.get(
                k, f"{k.replace('_', ' ').title()} was not found or could not be read cleanly."
            ),
        }
        for k in missing
    ]
    return missing, details


def extract_clean_key_values(
    ocr_lines: list[dict[str, Any]],
    doc_type_hint: str | None = None,
) -> CleanExtractionResult:
    """Filter garbled OCR noise, build structured Key-Value JSON, and list missing fields."""
    clean_lines: list[dict[str, Any]] = []
    dropped = 0
    for item in ocr_lines:
        norm = normalize_ocr_line(str(item.get("text", "")))
        if is_garbled_ocr_token(norm, item.get("confidence")):
            dropped += 1
            continue
        clean_lines.append({**item, "text": norm})

    joined = "\n".join(line["text"] for line in clean_lines if str(line["text"]).strip())
    upper_joined = joined.upper()

    # Deterministic classification lock: PAN never falls back to ID_PASSPORT_DL
    hint_up = (doc_type_hint or "").strip().upper()
    doc_type = (
        "GENERIC_DOCUMENT"
        if not hint_up or hint_up in {"DIGITAL_DOC", "SCANNED_DOC", "GENERAL_PICTURE"}
        else hint_up
    )
    if doc_type == "MEDICAL_PRESCRIPTION":
        doc_type = "MEDICAL_OPD"

    if (
        _PAN_RE.search(upper_joined)
        or "INCOME TAX DEPARTMENT" in upper_joined
        or "PERMANENT ACCOUNT NUMBER" in upper_joined
    ):
        doc_type = "ID_PAN"
    elif _AADHAAR_RE.search(upper_joined) or "AADHAAR" in upper_joined or "UIDAI" in upper_joined:
        doc_type = "ID_AADHAAR"
    elif _GSTIN_RE.search(upper_joined) or "TAX INVOICE" in upper_joined:
        doc_type = "GST_INVOICE"
    elif any(k in upper_joined for k in ("PRESCRIPTION", "OPD", "DIAGNOSIS", "PARACETAMOL")):
        doc_type = "MEDICAL_OPD"

    if doc_type == "ID_PAN":
        data = _extract_pan_fields(clean_lines, upper_joined)
    elif doc_type == "ID_AADHAAR":
        data = _extract_aadhaar_fields(clean_lines, upper_joined)
    elif doc_type == "GST_INVOICE":
        data = _extract_invoice_fields(clean_lines, joined, upper_joined)
    elif doc_type == "MEDICAL_OPD":
        data = _extract_opd_fields(clean_lines, joined, upper_joined)
    else:
        data = _extract_generic_fields(clean_lines, joined)

    # Final label-echo sweep across all keys
    rejected_echo = 0
    sanitized_data: dict[str, Any] = {}
    for k, v in data.items():
        if is_field_label_echo(k, v):
            rejected_echo += 1
            continue
        sanitized_data[k] = sanitize_plain_display_text(str(v))

    missing, missing_details = _compute_missing_details(doc_type, sanitized_data)
    return CleanExtractionResult(
        document_type=doc_type,
        extracted_data=sanitized_data,
        missing_fields=missing,
        missing_details=missing_details,
        clean_lines=clean_lines,
        clean_plain_text=format_clean_summary(doc_type, sanitized_data, missing),
        dropped_garbage_count=dropped,
        rejected_label_echo_count=rejected_echo,
        needs_vlm_refinement=(dropped >= 2 or len(missing) >= 1 or rejected_echo >= 1),
    )


def merge_vlm_extracted_fields(
    base: CleanExtractionResult,
    vlm_fields: dict[str, Any] | None,
) -> CleanExtractionResult:
    """Merge VLM JSON fields safely while blocking label echoes, metadata keys, and duplicates."""
    merged = dict(base.extracted_data)
    rejected = base.rejected_label_echo_count

    key_alias = {
        "full_name": "holder_name",
        "name": "holder_name",
        "company_name": "holder_name",
        "fathers_name": "father_name",
        "father_s_name": "father_name",
        "father": "father_name",
        "dob": "date_of_birth",
        "date_of_incorporation": "date_of_birth",
        "pan": "pan_number",
        "pan_no": "pan_number",
        "permanent_account_number": "pan_number",
        "entity_type": "pan_entity_type",
        "inv_no": "invoice_number",
        "gstin": "supplier_gstin",
        "grand_total": "total_amount",
        "hospital": "hospital_name",
        "patient": "patient_name",
        "rx": "medications",
        "follow_up": "follow_up_date",
        "aadhaar": "aadhaar_number",
    }
    ignored_meta = {
        "id",
        "field",
        "value",
        "label",
        "bbox",
        "page",
        "confidence",
        "type",
        "required",
        "markdown",
        "text",
        "content",
        "redacted",
    }

    for raw_k, raw_v in (vlm_fields or {}).items():
        if raw_v is None:
            continue
        k_norm = re.sub(r"[^a-z0-9]+", "_", str(raw_k).strip().lower()).strip("_")
        norm_k = key_alias.get(k_norm, k_norm)
        if not norm_k or norm_k in ignored_meta:
            continue
        if is_field_label_echo(norm_k, raw_v):
            rejected += 1
            continue
        clean_v = normalize_ocr_line(str(raw_v))
        if (
            not clean_v
            or is_garbled_ocr_token(clean_v, 0.90)
            or is_field_label_echo(norm_k, clean_v)
        ):
            rejected += 1
            continue
        if norm_k == "pan_number":
            m = _PAN_RE.search(clean_v.upper())
            if not m:
                continue
            clean_v = m.group(1)
            merged["pan_entity_type"] = _PAN_4TH_CHAR_MAP.get(clean_v[3], "Other")
        # Prefer sharper OCR name if VLM dropped a vowel (e.g., SURICH DAS vs SURUCHI DAS)
        if norm_k in {"holder_name", "father_name"} and norm_k in merged:
            existing = str(merged[norm_k])
            if len(existing) > len(clean_v) and existing.replace(" ", "").startswith(
                clean_v[:4]
            ):
                continue
        merged[norm_k] = clean_v

    # Scrub any invalid/echo fields even if they came from base before merge
    for key in list(merged.keys()):
        if key in ignored_meta or is_field_label_echo(key, merged[key]):
            merged.pop(key, None)
            rejected += 1

    # Enforce deterministic PAN doc_type & issuing_authority
    doc_type = "ID_PAN" if merged.get("pan_number") else base.document_type
    if doc_type == "ID_PAN":
        cur_dt = str(merged.get("document_type", "")).strip()
        if not cur_dt or is_field_label_echo("document_type", cur_dt):
            merged["document_type"] = "PAN Card"
        merged.setdefault("issuing_authority", "Income Tax Department, Govt. of India")
        if pan_str := merged.get("pan_number"):
            merged.setdefault("pan_entity_type", _PAN_4TH_CHAR_MAP.get(str(pan_str)[3], "Other"))

    missing, missing_details = _compute_missing_details(doc_type, merged)
    return CleanExtractionResult(
        document_type=doc_type,
        extracted_data=merged,
        missing_fields=missing,
        missing_details=missing_details,
        clean_lines=base.clean_lines,
        clean_plain_text=format_clean_summary(doc_type, merged, missing),
        dropped_garbage_count=base.dropped_garbage_count,
        rejected_label_echo_count=rejected,
        needs_vlm_refinement=False,
    )


def _extract_pan_fields(clean_lines: list[dict[str, Any]], upper_joined: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "document_type": (
            "e-PAN Card"
            if "E-PERMANENT" in upper_joined or "E - PERMANENT" in upper_joined
            else "PAN Card"
        ),
    }
    if "INCOME TAX DEPARTMENT" in upper_joined or "GOVT. OF INDIA" in upper_joined:
        out["issuing_authority"] = "Income Tax Department, Govt. of India"

    if pan_match := _PAN_RE.search(upper_joined):
        pan = pan_match.group(1)
        out["pan_number"] = pan
        out["pan_entity_type"] = _PAN_4TH_CHAR_MAP.get(pan[3], "Other")

    if dob_val := extract_first_valid_date(upper_joined):
        out["date_of_birth"] = dob_val

    for line in clean_lines:
        txt = line["text"].strip()
        kv = _KV_RE.match(txt)
        if not kv:
            continue
        k_low = kv.group(1).strip().lower()
        val = kv.group(2).strip()
        if not val:
            continue
        if (
            "father" in k_low
            and not out.get("father_name")
            and not is_field_label_echo("father_name", val)
            and is_valid_person_name(val)
        ):
            out["father_name"] = val
        elif (
            ("holder" in k_low or "company" in k_low or k_low in {"name", "full name"})
            and not out.get("holder_name")
            and not is_field_label_echo("holder_name", val)
            and (out.get("pan_entity_type") == "Company" or is_valid_person_name(val))
        ):
            out["holder_name"] = val
        elif (
            ("birth" in k_low or "dob" in k_low)
            and not out.get("date_of_birth")
            and (dm_val := extract_first_valid_date(val))
        ):
            out["date_of_birth"] = dm_val

    spatial_lines = [ln for ln in clean_lines if not _KV_RE.match(ln["text"].strip())]
    spatial_names = resolve_pan_names_spatially(spatial_lines, out.get("pan_entity_type"))
    if not out.get("holder_name") and spatial_names.get("holder_name"):
        out["holder_name"] = spatial_names["holder_name"]
    if (
        not out.get("father_name")
        and spatial_names.get("father_name")
        and out.get("pan_entity_type") != "Company"
        and spatial_names["father_name"] != out.get("holder_name")
    ):
        out["father_name"] = spatial_names["father_name"]

    return out


def _extract_aadhaar_fields(clean_lines: list[dict[str, Any]], upper_joined: str) -> dict[str, Any]:
    out: dict[str, Any] = {"document_type": "Aadhaar Card"}
    if aa_m := _AADHAAR_RE.search(upper_joined):
        digits = re.sub(r"\s+", "", aa_m.group(1))
        out["aadhaar_number"] = f"{digits[:4]} {digits[4:8]} {digits[8:12]}"
    if dm_val := extract_first_valid_date(upper_joined):
        out["date_of_birth"] = dm_val
    if re.search(r"\bFEMALE\b", upper_joined):
        out["gender"] = "Female"
    elif re.search(r"\bMALE\b", upper_joined):
        out["gender"] = "Male"
    skip_tok = (
        "UNIQUE IDENTIFICATION",
        "GOVERNMENT OF INDIA",
        "AADHAAR",
        "DOB",
        "FEMALE",
        "MALE",
        "VID",
    )
    for line in clean_lines:
        txt = line["text"].strip()
        kv = _KV_RE.match(txt)
        if kv and "name" in kv.group(1).lower():
            out["holder_name"] = kv.group(2).strip()
            break
        u = txt.upper()
        if (
            not _AADHAAR_RE.search(u)
            and not _DATE_RE.search(u)
            and not any(t in u for t in skip_tok)
            and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,48}", txt)
        ):
            out["holder_name"] = txt
            break
    return out


def _extract_invoice_fields(
    clean_lines: list[dict[str, Any]], joined: str, upper_joined: str
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if inv := _INVOICE_NO_RE.search(joined):
        out["invoice_number"] = inv.group(1)
    if dt_val := extract_first_valid_date(joined):
        out["invoice_date"] = dt_val
    gstins = _GSTIN_RE.findall(upper_joined)
    if gstins:
        out["supplier_gstin"] = gstins[0]
    if len(gstins) >= 2:
        out["buyer_gstin"] = gstins[1]
    for line in clean_lines:
        kv = _KV_RE.match(line["text"])
        if not kv:
            continue
        k_low = kv.group(1).lower()
        val = kv.group(2).strip()
        if any(w in k_low for w in ("supplier", "vendor", "seller")) and "gst" not in k_low:
            out.setdefault("supplier_name", val)
        elif any(w in k_low for w in ("buyer", "bill to", "customer")) and "gst" not in k_low:
            out.setdefault("buyer_name", val)
    if not out.get("supplier_name"):
        for line in clean_lines:
            txt = line["text"].strip()
            u = txt.upper()
            if (
                len(txt) >= 4
                and not _KV_RE.match(txt)
                and not _GSTIN_RE.search(u)
                and "TAX INVOICE" not in u
            ):
                out["supplier_name"] = txt
                break
    amounts = _CURRENCY_SYMBOL_RE.findall(joined) or _AMOUNT_RE.findall(joined)
    if amounts:
        out["total_amount"] = f"₹{amounts[-1]}"
    return out


def _extract_opd_fields(
    clean_lines: list[dict[str, Any]], joined: str, upper_joined: str
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for line in clean_lines:
        txt = line["text"].strip()
        u = txt.upper()
        if not out.get("hospital_name") and any(
            k in u for k in ("HOSPITAL", "CLINIC", "MEDICAL CENTRE", "CARE")
        ):
            out["hospital_name"] = txt.lstrip("# ").strip()
        kv = _KV_RE.match(txt)
        if kv:
            k_low = kv.group(1).lower()
            val = kv.group(2).strip()
            if "patient" in k_low:
                out["patient_name"] = val
            elif "diagnosis" in k_low:
                out["diagnosis"] = val
            elif any(w in k_low for w in ("rx", "med", "medicine", "drug", "tablet")):
                prev_med = out.get("medications")
                out["medications"] = f"{prev_med}; {val}" if prev_med else val
            elif "follow" in k_low or "review" in k_low:
                out["follow_up_date"] = val
    if not out.get("follow_up_date") and (dm_val := extract_first_valid_date(upper_joined)):
        out["follow_up_date"] = dm_val
    if not out.get("medications") and "paracetamol" in joined.lower():
        for ln in clean_lines:
            if "paracetamol" in ln["text"].lower():
                out["medications"] = ln["text"]
                break
    return out


def _extract_generic_fields(clean_lines: list[dict[str, Any]], joined: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    usable = [
        ln
        for ln in clean_lines
        if str(ln.get("text", "")).strip()
        and not str(ln.get("text", "")).startswith("Visual capture (")
    ]
    if usable:
        out["title"] = usable[0]["text"]
    if dt_val := extract_first_valid_date(joined):
        out["date"] = dt_val
    clean_body = "\n".join(str(ln["text"]) for ln in usable).strip()
    if clean_body:
        out["summary_text"] = sanitize_plain_display_text(clean_body)
    return out
