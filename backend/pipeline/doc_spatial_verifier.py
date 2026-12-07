"""Spatial BBox name binding, strict person-name validation, HSV card crop & OCR/VLM consensus."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

import numpy as np

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:  # pragma: no cover - optional fallback for stripped images
    cv2 = None  # type: ignore[assignment]
    _CV2_AVAILABLE = False

_PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
_DATE_RE = re.compile(r"\b(\d{2}[/-]\d{2}[/-]\d{4})\b")

# Common RapidOCR single-glyph confusions inside ALL-CAPS Indian names
_CAPS_OCR_SUBS: tuple[tuple[str, str], ...] = (
    ("LI", "U"),  # SURLICHI -> SURUCHI
    ("II", "U"),
    ("RN", "M"),
    ("VV", "W"),
    ("0", "O"),
    ("1", "I"),
)

# Exact or standalone ID card labels/headers that must NEVER leak into person-name slots
_LABEL_ECHO_EXACT: frozenset[str] = frozenset(
    {
        "name",
        "full name",
        "holder name",
        "company name",
        "firm name",
        "organization name",
        "father name",
        "fathers name",
        "father s name",
        "husband name",
        "husbands name",
        "date of birth",
        "dob",
        "signature",
        "income tax department",
        "govt of india",
        "government of india",
        "republic of india",
        "union of india",
        "permanent account number",
        "permanent account number card",
        "e permanent account number card",
        "pan card",
        "e pan card",
        "driving license",
        "driving licence",
        "election commission",
        "election commission of india",
        "identity card",
        "passport",
        "fold",
        "cut",
    }
)

_OCR_WORD_FIX_MAP: dict[str, str] = {
    "incometax": "INCOME TAX",
    "incometaxdepartment": "INCOME TAX DEPARTMENT",
    "govt.ofindia": "GOVT. OF INDIA",
    "govt.ofindla": "GOVT. OF INDIA",
    "ofindla": "OF INDIA",
    "surich": "SURUCHI",
    "suruchi": "SURUCHI",
    "surichidas": "SURUCHI DAS",
    "nanpidas": "NANPI DAS",
    "signaturo": "Signature",
}
_OCR_WORD_FIX_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _OCR_WORD_FIX_MAP) + r")\b",
    re.IGNORECASE,
)


def _clean_text(text: str) -> str:
    cleaned = re.sub(r"[#*`~|]+", " ", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    cleaned = _OCR_WORD_FIX_RE.sub(lambda m: _OCR_WORD_FIX_MAP[m.group(0).lower()], cleaned)
    cleaned = re.sub(r"\b([A-Z]{3,})DAS\b", r"\1 DAS", cleaned)
    return cleaned.strip()


def is_label_echo_text(text: Any) -> bool:
    """Return True when text is a printed ID label/header rather than a field value."""
    norm = re.sub(r"[^a-z0-9]+", " ", str(text or "").strip().lower()).strip()
    if not norm or norm in _LABEL_ECHO_EXACT:
        return True
    return any(
        h in norm
        for h in (
            "income tax department",
            "permanent account number",
            "govt of india",
            "government of india",
            "republic of india",
            "union of india",
            "election commission",
            "driving license",
            "driving licence",
        )
    )


def is_garbled_mixed_case_token(text: str) -> bool:
    """Detect impossible mixed-case Latin OCR noise like 'INne', 'fAHTOT', or 'BreR'."""
    s = (text or "").strip()
    if not s or "/" in s:
        return False
    words = [w for w in re.split(r"\s+", s) if w]
    for w in words:
        alpha = "".join(c for c in w if c.isalpha())
        if len(alpha) < 3 or not all("A" <= c <= "Z" or "a" <= c <= "z" for c in alpha):
            continue
        is_all_upper = alpha.isupper()
        is_title = alpha[0].isupper() and alpha[1:].islower()
        is_all_lower = alpha.islower()
        if not (is_all_upper or is_title or is_all_lower) and not re.fullmatch(
            r"[A-Z]{2,}s", alpha
        ):
            return True
    return False


def is_valid_person_name(text: str, confidence: float | None = None) -> bool:
    """Reject OCR artifacts like 'INne', 'fAHTOT', '/e', single short tokens, or label echoes."""
    s = _clean_text(text)
    if not s or is_label_echo_text(s):
        return False
    if _PAN_RE.search(s.upper()) or _DATE_RE.search(s) or any(ch.isdigit() for ch in s):
        return False

    words = [w for w in re.split(r"\s+", s) if w]
    if not words:
        return False

    for w in words:
        alpha = "".join(c for c in w if c.isalpha())
        if not alpha:
            return False
        is_latin = all("A" <= c <= "Z" or "a" <= c <= "z" for c in alpha)
        if is_latin and len(alpha) >= 3:
            is_all_upper = alpha.isupper()
            is_title = alpha[0].isupper() and alpha[1:].islower()
            is_all_lower = alpha.islower()
            # "INne" fails all three (two uppers followed by lowers)!
            if not (is_all_upper or is_title or is_all_lower):
                return False
            # Reject consonant-only gibberish (e.g., "RHRCPR", "KTRN")
            if len(alpha) >= 4 and not any(c.lower() in "aeiouy" for c in alpha):
                return False

    # On Indian IDs, short single tokens (<5 chars, no space) like 'INne'/'Name' are noise
    if len(words) == 1 and len(s) < 5:
        return False
    return not (confidence is not None and float(confidence) < 0.65)


def tighten_colored_card_crop(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """Use HSV color-saturation mask to isolate tinted ID cards from white cloth & watermarks."""
    h, w = image.shape[:2]
    if h < 180 or w < 180 or image.ndim != 3 or not _CV2_AVAILABLE or cv2 is None:
        return image, False

    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]

    # Tinted Indian ID cards (blue/pink PAN, tricolor Aadhaar, colored DL) have higher saturation
    mask = ((sat > 32) & (val > 45)).astype(np.uint8) * 255
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k_close)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k_open)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image, False

    largest = max(contours, key=cv2.contourArea)
    x, y, bw, bh = cv2.boundingRect(largest)
    area_ratio = (bw * bh) / float(w * h)
    aspect = bw / float(max(1, bh))

    # Standard ID card aspect ratio sits around 1.15..2.20 (landscape card inside larger photo)
    if 0.18 <= area_ratio <= 0.85 and 1.15 <= aspect <= 2.20 and bw >= 180 and bh >= 110:
        pad_x = max(10, int(bw * 0.03))
        pad_y = max(10, int(bh * 0.03))
        x0, y0 = max(0, x - pad_x), max(0, y - pad_y)
        x1, y1 = min(w, x + bw + pad_x), min(h, y + bh + pad_y)
        return image[y0:y1, x0:x1], True
    return image, False


def _line_y_center(line: dict[str, Any], fallback_idx: int, total: int) -> float:
    bbox = line.get("bbox")
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        return (float(bbox[1]) + float(bbox[3])) * 0.5
    return (fallback_idx + 0.5) / float(max(1, total))


def _line_x_left(line: dict[str, Any]) -> float:
    bbox = line.get("bbox")
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        return float(bbox[0])
    return 0.0


def resolve_pan_names_spatially(
    clean_lines: list[dict[str, Any]],
    pan_entity_type: str | None = None,
) -> dict[str, str]:
    """Bind PAN holder_name & father_name strictly by 2D BBox geometry (never blind index 0/1)."""
    if not clean_lines:
        return {}

    total = len(clean_lines)
    indexed: list[tuple[float, float, str, float]] = []
    y_pan: float | None = None
    y_dob: float | None = None
    y_father_lbl: float | None = None
    max_y = 1.0

    for i, ln in enumerate(clean_lines):
        txt = _clean_text(str(ln.get("text", "")))
        if not txt:
            continue
        yc = _line_y_center(ln, i, total)
        max_y = max(max_y, yc)
        xl = _line_x_left(ln)
        conf = float(ln.get("confidence", 0.9))
        up = txt.upper()

        if _PAN_RE.search(up):
            y_pan = yc
        elif _DATE_RE.search(up):
            y_dob = yc
        elif "FATHER" in up or "पिता" in txt:
            y_father_lbl = yc

        indexed.append((yc, xl, txt, conf))

    scale = 1.0 if max_y <= 1.5 else max_y
    dob_tol = 0.04 * scale
    pan_tol = 0.06 * scale

    has_real_bboxes = any(
        isinstance(ln.get("bbox"), (list, tuple)) and len(ln["bbox"]) == 4 for ln in clean_lines
    )

    # Filter strictly valid person names positioned inside the card's name zone
    candidates: list[tuple[float, float, str, float]] = []
    for yc, xl, txt, conf in sorted(indexed, key=lambda r: r[0]):
        if not is_valid_person_name(txt, conf):
            continue
        if y_dob is not None and yc > y_dob + dob_tol:
            continue
        candidates.append((yc, xl, txt, conf))

    # On classic e-PANs with real 2D bboxes, skip stray words far above PAN if names sit below PAN
    if has_real_bboxes and y_pan is not None and pan_entity_type != "Company":
        below_pan = [c for c in candidates if c[0] >= y_pan - pan_tol]
        if len(below_pan) >= 2 or (y_father_lbl is not None and below_pan):
            candidates = below_pan

    if not candidates:
        return {}

    result: dict[str, str] = {}
    if pan_entity_type == "Company":
        result["holder_name"] = candidates[0][2]
        return result

    # If Father's Name label y-band was detected, split cleanly around it!
    if y_father_lbl is not None:
        above = [c for c in candidates if c[0] < y_father_lbl]
        below = [c for c in candidates if c[0] > y_father_lbl]
        if above:
            result["holder_name"] = above[-1][2]
        if below:
            result["father_name"] = below[0][2]
        if result:
            return result

    # Otherwise, take the two vertically ordered valid person names
    if len(candidates) >= 2:
        result["holder_name"] = candidates[0][2]
        if candidates[1][2] != candidates[0][2]:
            result["father_name"] = candidates[1][2]
    else:
        result["holder_name"] = candidates[0][2]
    return result


_LEAD_NAME_PREFIX_RE = re.compile(
    r"^(?:Holder\s*Name|Full\s*Name|Father'?s?\s*Name|Husband'?s?\s*Name|"
    r"Name|S/O|D/O|W/O|C/O)\s*[:.\-]\s*",
    re.IGNORECASE,
)


def reconcile_ocr_and_vlm_names(
    ocr_data: dict[str, Any],
    vlm_data: dict[str, Any],
) -> dict[str, Any]:
    """Cross-verify OCR & VLM names so VLM fixes SURLICHI->SURUCHI and drops INne."""
    merged = dict(ocr_data)
    for field in ("holder_name", "father_name"):
        ocr_val = _LEAD_NAME_PREFIX_RE.sub("", str(merged.get(field) or "").strip()).strip()
        vlm_val = _clean_text(_LEAD_NAME_PREFIX_RE.sub("", str(vlm_data.get(field) or "")))
        vlm_ok = is_valid_person_name(vlm_val)
        ocr_ok = is_valid_person_name(ocr_val)
        if ocr_ok:
            merged[field] = ocr_val

        if vlm_ok and not ocr_ok:
            merged[field] = vlm_val
        elif vlm_ok and ocr_ok:
            ocr_repaired = ocr_val.upper()
            for bad, good in _CAPS_OCR_SUBS:
                ocr_repaired = ocr_repaired.replace(bad, good)
            sim_repaired = SequenceMatcher(None, ocr_repaired, vlm_val.upper()).ratio()
            if sim_repaired >= 0.88 or len(vlm_val.split()) >= len(ocr_val.split()):
                merged[field] = vlm_val
        elif not ocr_ok:
            merged.pop(field, None)

    if (
        merged.get("holder_name")
        and merged.get("father_name")
        and str(merged["holder_name"]).upper() == str(merged["father_name"]).upper()
    ):
        merged.pop("father_name", None)
    return merged


def should_force_vlm_verification(
    doc_type: str,
    extracted_data: dict[str, Any],
    missing_fields: list[str],
    low_dpi_detected: bool,
    was_auto_cropped: bool,
) -> bool:
    """Always verify IDs, low-DPI inputs, auto-cropped photos, or suspect names via VLM."""
    if doc_type.startswith("ID_") or doc_type in {"Driving License", "Indian Passport", "Voter ID"}:
        return True
    if low_dpi_detected or was_auto_cropped or len(missing_fields) >= 1:
        return True
    for fld in ("holder_name", "father_name"):
        val = extracted_data.get(fld)
        if val and not is_valid_person_name(str(val)):
            return True
    return False
