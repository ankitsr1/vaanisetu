"""Garbage-free Key-Value / JSON Document Extractor, Missing-Field Tracker & 15-30 DPI Enhancer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:  # pragma: no cover - optional fallback for stripped headless images
    cv2 = None  # type: ignore[assignment]
    _CV2_AVAILABLE = False

# O(1) single-pass Indian OCR spacing & character-confusion normalizer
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

# Unwanted camera watermarks, fold guides, and non-data card boilerplate
_NOISE_EXACT_RE = re.compile(
    r"^(?:"
    r"fold|cut|photo|signature|signaturo|bre[r]?/signatur\w*|"
    r"redmi\s+note\s+\d+\s*\w*|shot\s+on\s+.+|mi\s+dual\s+camera|"
    r"ai\s+quad\s+camera|watermark|[\W_]+|/[a-z]{1,2}|[a-z]{1,2}/"
    r")$",
    re.IGNORECASE,
)

# Valid domain patterns (always preserved even if short)
_PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
_DATE_RE = re.compile(r"\b(\d{2}[/-]\d{2}[/-]\d{4})\b")
_GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_AADHAAR_RE = re.compile(r"\b(\d{4}\s?\d{4}\s?\d{4})\b")
_AMOUNT_RE = re.compile(
    r"(?:Total(?:\s+Amount)?|Grand\s+Total|Net\s+Payable|Fee|Amount|Rs\.?|INR|₹)\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([0-9,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_CURRENCY_SYMBOL_RE = re.compile(r"(?:₹|Rs\.?|INR)\s*([0-9,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_INVOICE_NO_RE = re.compile(
    r"(?:Invoice\s*(?:No\.?|#)|Inv\s*No\.?)\s*[:\-]?\s*([A-Z0-9/\-]{3,24})",
    re.IGNORECASE,
)
_KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 '&()/.-]{1,42})\s*[:\-]\s+(.+)$")

# Expected schema fields per document type for explicit Missing Information tracking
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
        "key_entities",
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


@dataclass
class LowDpiPrepResult:
    image: np.ndarray
    original_width: int
    original_height: int
    estimated_dpi: int
    upscale_factor: float
    low_dpi_detected: bool
    force_vlm_fusion: bool
    quality_note: str | None = None


def prepare_low_dpi_image(
    image: np.ndarray,
    declared_dpi: float | None = None,
    target_min_width: int = 1280,
) -> LowDpiPrepResult:
    """Adaptively upscale & sharpen 15-30 DPI / small images for crisp OCR & VLM fusion."""
    h, w = image.shape[:2]
    longest = max(h, w)
    # Estimate effective DPI assuming standard ID (3.375 in) or A4 (8.27 in)
    inferred_dpi = (
        int(round(declared_dpi))
        if declared_dpi and declared_dpi > 0
        else (int(round(w / 3.375)) if longest < 650 else int(round(w / 8.27)))
    )
    is_low_dpi = (declared_dpi is not None and declared_dpi <= 60.0) or (longest < 640)

    if not is_low_dpi:
        return LowDpiPrepResult(
            image=image,
            original_width=w,
            original_height=h,
            estimated_dpi=max(inferred_dpi, 72),
            upscale_factor=1.0,
            low_dpi_detected=False,
            force_vlm_fusion=False,
        )

    # Scale smoothly into 1280-1600px range (capped at 6x to avoid amplifying block artifacts)
    scale = min(6.0, max(2.0, target_min_width / max(1, longest)))
    new_w, new_h = int(round(w * scale)), int(round(h * scale))

    if _CV2_AVAILABLE and cv2 is not None:
        upscaled = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)
        # Edge-preserving denoise + gentle LAB contrast + unsharp mask for tiny glyphs
        if upscaled.ndim == 3 and upscaled.shape[2] == 3:
            denoised = cv2.fastNlMeansDenoisingColored(upscaled, None, 5, 5, 7, 15)
            lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
            l_eq = clahe.apply(l_ch)
            enhanced = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        else:
            enhanced = cv2.fastNlMeansDenoising(upscaled, None, 5, 7, 15)
        blurred = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.2)
        sharpened = cv2.addWeighted(enhanced, 1.45, blurred, -0.45, 0)
    else:  # pragma: no cover - Pillow fallback if OpenCV is absent
        from PIL import Image, ImageFilter  # noqa: PLC0415

        pil_src = Image.fromarray(image[:, :, ::-1] if image.ndim == 3 else image)
        pil_up = pil_src.resize((new_w, new_h), Image.Resampling.LANCZOS)
        pil_sharp = pil_up.filter(ImageFilter.UnsharpMask(radius=1.2, percent=145, threshold=2))
        arr = np.asarray(pil_sharp)
        sharpened = arr[:, :, ::-1].copy() if arr.ndim == 3 else arr.copy()

    note = (
        f"Low-resolution/DPI input ({w}x{h}px, ~{inferred_dpi} DPI) enhanced {scale:.1f}x."
        if longest >= 140
        else (
            f"Extremely low resolution ({w}x{h}px, ~{inferred_dpi} DPI): "
            "unreadable fields are listed under Missing Information instead of guessing."
        )
    )
    return LowDpiPrepResult(
        image=sharpened,
        original_width=w,
        original_height=h,
        estimated_dpi=inferred_dpi,
        upscale_factor=round(scale, 2),
        low_dpi_detected=True,
        force_vlm_fusion=longest >= 140,
        quality_note=note,
    )


def normalize_ocr_line(text: str) -> str:
    """Fix merged OCR words and common Latin character confusions in O(L)."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    cleaned = _OCR_FIX_RE.sub(lambda m: _OCR_FIX_MAP[m.group(0).lower()], cleaned)
    # Restore spacing before common Indian surname/word merges (e.g., NANPIDAS -> NANPI DAS)
    cleaned = re.sub(r"\b([A-Z]{3,})DAS\b", r"\1 DAS", cleaned)
    return cleaned.strip()


def is_garbled_ocr_token(text: str, confidence: float | None = None) -> bool:
    """Reject OCR gibberish (fAHTOT, Brea, RHRCPR, /e, BreR/Signaturo, watermarks)."""
    s = (text or "").strip()
    if not s:
        return True
    if _PAN_RE.search(s) or _DATE_RE.search(s) or _GSTIN_RE.search(s) or _AADHAAR_RE.search(s):
        return False
    if _NOISE_EXACT_RE.match(s):
        return True
    if len(s) <= 2 and not s.isdigit():
        return True

    conf = 1.0 if confidence is None else float(confidence)
    if conf < 0.62:
        return True

    # Reject mixed-case gibberish like "fAHTOT", "BreR/Signaturo", "aBcDeF"
    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 4 and all("A" <= c <= "Z" or "a" <= c <= "z" for c in letters):
        vowels = sum(1 for c in letters if c.lower() in "aeiouy")
        if vowels == 0 and not s.isupper():
            return True
        if vowels == 0 and len(letters) >= 5 and conf < 0.85:
            return True  # Catches "RHRCPR" at 52%
        if s[0].islower() and any(c.isupper() for c in s[1:]) and "/" not in s:
            return True  # Catches "fAHTOT"
        if "/" in s and conf < 0.82 and any(
            frag in s.lower() for frag in ("brer", "signaturo", "hsta")
        ):
            return True
    return False


@dataclass
class CleanExtractionResult:
    document_type: str
    extracted_data: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    clean_lines: list[dict[str, Any]] = field(default_factory=list)
    dropped_garbage_count: int = 0
    needs_vlm_refinement: bool = False


def compute_missing_fields(doc_type: str, data: dict[str, Any]) -> list[str]:
    """Return expected schema keys that are absent/empty for a given document type."""
    expected = SCHEMA_FIELDS.get(doc_type, SCHEMA_FIELDS["GENERIC_DOCUMENT"])
    effective_expected = [
        k
        for k in expected
        if not (
            doc_type == "ID_PAN"
            and data.get("pan_entity_type") == "Company"
            and k == "father_name"
        )
    ]
    return [k for k in effective_expected if not data.get(k)]


def extract_clean_key_values(
    ocr_lines: list[dict[str, Any]],
    doc_type_hint: str | None = None,
) -> CleanExtractionResult:
    """Filter garbled OCR noise, build structured Key-Value JSON, and list missing fields."""
    clean_lines: list[dict[str, Any]] = []
    dropped = 0
    for item in ocr_lines:
        raw = str(item.get("text", ""))
        conf = item.get("confidence")
        norm = normalize_ocr_line(raw)
        if is_garbled_ocr_token(norm, conf):
            dropped += 1
            continue
        clean_lines.append({**item, "text": norm})

    joined = "\n".join(line["text"] for line in clean_lines if str(line["text"]).strip())
    upper_joined = joined.upper()

    # Classify cleanly (map DocumentAI categories onto canonical extractor schema keys)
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

    missing = compute_missing_fields(doc_type, data)
    return CleanExtractionResult(
        document_type=doc_type,
        extracted_data=data,
        missing_fields=missing,
        clean_lines=clean_lines,
        dropped_garbage_count=dropped,
        needs_vlm_refinement=(dropped >= 2 or len(missing) >= 2),
    )


def merge_vlm_extracted_fields(
    clean_res: CleanExtractionResult,
    vlm_fields: dict[str, Any] | None,
) -> CleanExtractionResult:
    """Merge verified VLM JSON fields into clean extraction and recompute missing_fields."""
    if not vlm_fields:
        return clean_res

    merged_data = dict(clean_res.extracted_data)
    alias_to_canonical = {
        "pan": "pan_number",
        "pan_no": "pan_number",
        "permanent_account_number": "pan_number",
        "name": "holder_name",
        "full_name": "holder_name",
        "company_name": "holder_name",
        "fathers_name": "father_name",
        "father_s_name": "father_name",
        "dob": "date_of_birth",
        "date_of_incorporation": "date_of_birth",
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

    skip_meta_keys = {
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
    }
    boilerplate_names = ("DEPARTMENT", "GOVT", "INCOME TAX", "INDIA", "INDLA", "COMPANY NAME")

    for raw_k, raw_v in vlm_fields.items():
        if raw_v is None:
            continue
        k_norm = re.sub(r"[^a-z0-9]+", "_", str(raw_k).strip().lower()).strip("_")
        if not k_norm or k_norm in skip_meta_keys:
            continue
        canonical_k = alias_to_canonical.get(k_norm, k_norm)
        v_str = normalize_ocr_line(str(raw_v))
        if not v_str or v_str.lower() in {"null", "none", "n/a", "not found"}:
            continue
        if is_garbled_ocr_token(v_str, 0.90):
            continue
        if canonical_k in {"holder_name", "father_name"} and any(
            bp in v_str.upper() for bp in boilerplate_names
        ):
            continue
        if canonical_k == "pan_number":
            if pan_m := _PAN_RE.search(v_str.upper()):
                pan_val = pan_m.group(1)
                merged_data["pan_number"] = pan_val
                entity_label = _PAN_4TH_CHAR_MAP.get(pan_val[3], "Other")
                merged_data["pan_entity_type"] = entity_label
            continue
        merged_data[canonical_k] = v_str

    missing = compute_missing_fields(clean_res.document_type, merged_data)
    return CleanExtractionResult(
        document_type=clean_res.document_type,
        extracted_data=merged_data,
        missing_fields=missing,
        clean_lines=clean_res.clean_lines,
        dropped_garbage_count=clean_res.dropped_garbage_count,
        needs_vlm_refinement=clean_res.needs_vlm_refinement,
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

    pan_match = _PAN_RE.search(upper_joined)
    if pan_match:
        pan = pan_match.group(1)
        out["pan_number"] = pan
        out["pan_entity_type"] = _PAN_4TH_CHAR_MAP.get(pan[3], "Other")

    dob_match = _DATE_RE.search(upper_joined)
    if dob_match:
        out["date_of_birth"] = dob_match.group(1)

    # Pass 1: parse explicit Key: Value PAN lines when present
    for line in clean_lines:
        txt = line["text"].strip()
        kv = _KV_RE.match(txt)
        if not kv:
            continue
        k_low = kv.group(1).strip().lower()
        val = kv.group(2).strip()
        if not val:
            continue
        if "father" in k_low and not out.get("father_name"):
            out["father_name"] = val
        elif (
            "holder" in k_low or "company" in k_low or k_low in {"name", "full name"}
        ) and not out.get("holder_name"):
            out["holder_name"] = val
        elif (
            ("birth" in k_low or "dob" in k_low)
            and not out.get("date_of_birth")
            and (dm := _DATE_RE.search(val))
        ):
            out["date_of_birth"] = dm.group(1)

    # Pass 2: positional clean name lines (excluding headers, labels, PAN, dates)
    skip_tokens = (
        "INCOME TAX",
        "INCOMETAX",
        "DEPARTMENT",
        "GOVT",
        "INDIA",
        "INDLA",
        "PERMANENT ACCOUNT",
        "DATE OF BIRTH",
        "FATHER",
        "NAME",
        "SIGNATURE",
        "ACCOUNT NUMBER",
        "DIGITAL",
        "VERIFIED",
        "E-PAN",
        "PAN CARD",
    )
    name_candidates: list[str] = []
    for line in clean_lines:
        txt = line["text"].strip()
        if _KV_RE.match(txt):
            continue
        u = txt.upper()
        if _PAN_RE.search(u) or _DATE_RE.search(u):
            continue
        if any(tok in u for tok in skip_tokens):
            continue
        if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,56}", txt):
            name_candidates.append(txt)

    if not out.get("holder_name") and name_candidates:
        out["holder_name"] = name_candidates[0]
    if (
        not out.get("father_name")
        and len(name_candidates) >= 2
        and out.get("pan_entity_type") != "Company"
    ):
        # Avoid duplicating holder_name into father_name
        cand = name_candidates[1]
        if cand != out.get("holder_name"):
            out["father_name"] = cand

    return out


def _extract_aadhaar_fields(clean_lines: list[dict[str, Any]], upper_joined: str) -> dict[str, Any]:
    out: dict[str, Any] = {"document_type": "Aadhaar Card"}
    if aa_m := _AADHAAR_RE.search(upper_joined):
        digits = re.sub(r"\s+", "", aa_m.group(1))
        out["aadhaar_number"] = f"{digits[:4]} {digits[4:8]} {digits[8:12]}"
    if dm := _DATE_RE.search(upper_joined):
        out["date_of_birth"] = dm.group(1)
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
        if kv and ("name" in kv.group(1).lower()):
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
    if dt := _DATE_RE.search(joined):
        out["invoice_date"] = dt.group(1)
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
    if not out.get("follow_up_date") and (dm := _DATE_RE.search(upper_joined)):
        out["follow_up_date"] = dm.group(1)
    if not out.get("medications") and "paracetamol" in joined.lower():
        for ln in clean_lines:
            if "paracetamol" in ln["text"].lower():
                out["medications"] = ln["text"]
                break
    return out


def _extract_generic_fields(clean_lines: list[dict[str, Any]], joined: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    # Never fabricate summary fields from empty/internal placeholder captions
    usable = [
        ln
        for ln in clean_lines
        if str(ln.get("text", "")).strip()
        and not str(ln.get("text", "")).startswith("Visual capture (")
    ]
    if usable:
        out["title"] = usable[0]["text"]
    if dt := _DATE_RE.search(joined):
        out["date"] = dt.group(1)
    clean_body = "\n".join(str(ln["text"]) for ln in usable).strip()
    if clean_body:
        out["summary_text"] = clean_body
    return out
