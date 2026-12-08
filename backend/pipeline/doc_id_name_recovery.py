"""Multi-ID name recovery, dynamic category classification, and RAM-only cropped preview."""

from __future__ import annotations

import base64
import io
import re
from typing import Any

import numpy as np
from PIL import Image

from backend.pipeline.doc_clean_extractor import (
    extract_valid_dates,
    format_clean_summary,
    is_field_label_echo,
    normalize_ocr_line,
)

try:
    import cv2

    _CV2_AVAILABLE = True
except ImportError:  # pragma: no cover - optional fallback for stripped images
    cv2 = None  # type: ignore[assignment]
    _CV2_AVAILABLE = False

# Multi-ID regexes (strictly permitted IDs & general documents)
_DL_RE = re.compile(r"\b([A-Z]{2}\s?\d{2}\s?(?:19|20)\d{2}\s?\d{6,7})\b")
_PASSPORT_NO_RE = re.compile(r"\b([A-Z][1-9]\d{6})\b")
_PASSPORT_MRZ_NAME_RE = re.compile(r"P<[A-Z]{3}([A-Z]+)<<([A-Z<]+)")
_EPIC_RE = re.compile(r"\b([A-Z]{3}\d{7})\b")
_VEHICLE_RC_RE = re.compile(r"\b([A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{4})\b")
_PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")

_PLACE_ISSUE_RE = re.compile(
    r"Place(?:\s+of\s+Issue)?\s*[:.\-]\s*"
    r"([A-Za-z][A-Za-z .,'-]{1,36}?)(?=\s+(?:P<|P4|Date|DOB)\b|$)",
    re.IGNORECASE,
)
_GIVEN_NAME_RE = re.compile(
    r"Given\s*Names?\s*[:.\-]\s*"
    r"([A-Za-z][A-Za-z .'-]{1,40}?)(?=\s+(?:Surname|DOB|Date|Place|Sex|Nationality)\b|$)",
    re.IGNORECASE,
)
_SURNAME_RE = re.compile(
    r"Surname\s*[:.\-]\s*"
    r"([A-Za-z][A-Za-z .'-]{1,40}?)(?=\s+(?:Given|DOB|Date|Place|Sex|Nationality)\b|$)",
    re.IGNORECASE,
)

# Inline labeled name extractors (covers Name, Holder, S/O, D/O, W/O, Father's Name)
_INLINE_HOLDER_RE = re.compile(
    r"(?:Holder\s*Name|Full\s*Name|Elector'?s?\s*Name|Employee\s*Name|"
    r"Owner\s*Name|(?<!Given\s)(?<!Father's\s)(?<!Husband's\s)(?<!Mother's\s)\bName)\s*[:.\-]\s*"
    r"([A-Za-z][A-Za-z .'-]{2,48}?)"
    r"(?=\s+(?:S/O|D/O|W/O|C/O|DOB|Date|Surname|Given|Place|Valid|DL|Issue)\b|$)",
    re.IGNORECASE,
)
_INLINE_FATHER_RE = re.compile(
    r"(?:Father'?s?\s*Name|Husband'?s?\s*Name|S/O|D/O|W/O|C/O)\s*[:.\-]?\s*"
    r"([A-Za-z][A-Za-z .'-]{2,48}?)(?=\s+(?:DOB|Date|Valid|Place|Address|PIN)\b|$)",
    re.IGNORECASE,
)

# Maps raw classification cues -> (canonical category label, expected schema fields)
_DYNAMIC_CATEGORY_RULES: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (
        ("DRIVING LICENCE", "DRIVING LICENSE", "TRANSPORT", "UNION OF INDIA DRIVING"),
        "Driving License",
        ("document_type", "dl_number", "holder_name", "father_name", "date_of_birth", "valid_till"),
    ),
    (
        ("REPUBLIC OF INDIA", "PASSPORT", "P<IND"),
        "Indian Passport",
        ("document_type", "passport_number", "holder_name", "date_of_birth", "place_of_issue"),
    ),
    (
        ("ELECTION COMMISSION", "ELECTOR", "VOTER", "IDENTITY CARD"),
        "Voter ID (EPIC)",
        ("document_type", "epic_number", "holder_name", "father_name", "date_of_birth"),
    ),
    (
        ("REGISTRATION CERTIFICATE", "CHASSIS NO", "ENGINE NO", "VEHICLE CLASS"),
        "Vehicle RC",
        (
            "document_type",
            "registration_number",
            "owner_name",
            "vehicle_class",
            "registration_date",
        ),
    ),
    (
        ("SALARY SLIP", "PAYSLIP", "NET PAY", "BASIC PAY", "EARNINGS"),
        "Salary Slip",
        ("employer_name", "employee_name", "pay_period", "gross_salary", "net_salary"),
    ),
    (
        ("DEGREE", "UNIVERSITY", "BACHELOR OF", "MASTER OF", "MARKSHEET"),
        "Academic Certificate",
        ("institution_name", "student_name", "program_name", "award_date"),
    ),
)

_BUILTIN_SCHEMA_BY_TYPE: dict[str, tuple[str, list[str]]] = {
    "ID_PAN": (
        "Aadhaar / PAN KYC",
        [
            "document_type",
            "issuing_authority",
            "pan_number",
            "holder_name",
            "father_name",
            "date_of_birth",
        ],
    ),
    "ID_AADHAAR": (
        "Aadhaar / PAN KYC",
        ["document_type", "aadhaar_number", "holder_name", "date_of_birth", "gender"],
    ),
    "GST_INVOICE": (
        "GST Tax Invoice",
        [
            "invoice_number",
            "invoice_date",
            "supplier_name",
            "supplier_gstin",
            "buyer_name",
            "buyer_gstin",
            "total_amount",
        ],
    ),
    "MEDICAL_OPD": (
        "OPD Prescription",
        ["hospital_name", "patient_name", "diagnosis", "medications", "follow_up_date"],
    ),
    "MEDICAL_PRESCRIPTION": (
        "OPD Prescription",
        ["hospital_name", "patient_name", "diagnosis", "medications", "follow_up_date"],
    ),
    "DISCHARGE_SUMMARY": (
        "Discharge Summary",
        ["hospital_name", "patient_name", "admission_date", "discharge_date", "diagnosis"],
    ),
    "LORRY_RECEIPT": (
        "Lorry Receipt (LR)",
        [
            "lr_number",
            "dispatch_date",
            "consignor_name",
            "consignee_name",
            "vehicle_number",
            "freight_amount",
        ],
    ),
    "BANK_STATEMENT": (
        "Bank Passbook",
        ["bank_name", "account_holder_name", "account_number", "ifsc_code", "branch_name"],
    ),
    "BANK_PASSBOOK": (
        "Bank Passbook",
        ["bank_name", "account_holder_name", "account_number", "ifsc_code", "branch_name"],
    ),
    "RAILWAY_TICKET": (
        "Railway Ticket / PNR",
        ["pnr_number", "train_number", "passenger_name", "journey_date"],
    ),
    "GOVT_CIRCULAR": ("Court Circular", ["court_name", "case_number", "order_date"]),
    "COURT_CIRCULAR": ("Court Circular", ["court_name", "case_number", "order_date"]),
    "LAB_REPORT": (
        "Lab Diagnostic Report",
        ["lab_name", "patient_name", "report_date", "test_name", "test_result"],
    ),
    "INSURANCE_CLAIM": (
        "Insurance Claim Form",
        ["insurer_name", "policy_number", "claimant_name", "claim_amount"],
    ),
    "UTILITY_BILL": (
        "Utility Electricity Bill",
        ["provider_name", "consumer_number", "consumer_name", "total_amount"],
    ),
    "LEGAL_AGREEMENT": (
        "Rental / Lease Deed",
        ["landlord_name", "tenant_name", "property_address", "monthly_rent"],
    ),
    "RENTAL_DEED": (
        "Rental / Lease Deed",
        ["landlord_name", "tenant_name", "property_address", "monthly_rent"],
    ),
}


def classify_dynamic_category(
    upper_text: str,
    existing_doc_type: str,
    extracted_data: dict[str, Any],
) -> tuple[str, list[str]]:
    """Map document to one of the 12 core categories or synthesize a new persistent category."""
    # Disambiguate Driving License / Passport BEFORE generic ID_PASSPORT_DL / doc_type
    for cues, label, schema in _DYNAMIC_CATEGORY_RULES:
        if any(c in upper_text for c in cues):
            return label, list(schema)

    if _DL_RE.search(upper_text):
        return (
            "Driving License",
            [
                "document_type",
                "dl_number",
                "holder_name",
                "father_name",
                "date_of_birth",
                "valid_till",
            ],
        )
    if _PASSPORT_MRZ_NAME_RE.search(upper_text.replace(" ", "")):
        return (
            "Indian Passport",
            ["document_type", "passport_number", "holder_name", "date_of_birth"],
        )
    if _EPIC_RE.search(upper_text) and ("ELECTION" in upper_text or "ELECTOR" in upper_text):
        return "Voter ID (EPIC)", ["document_type", "epic_number", "holder_name", "father_name"]

    if (
        _PAN_RE.search(upper_text)
        or "INCOME TAX DEPARTMENT" in upper_text
        or "AADHAAR" in upper_text
    ):
        return _BUILTIN_SCHEMA_BY_TYPE["ID_PAN"]

    if any(k in upper_text for k in ("LORRY RECEIPT", "BILTY", "CONSIGNOR", "CONSIGNEE")):
        return _BUILTIN_SCHEMA_BY_TYPE["LORRY_RECEIPT"]
    if any(
        k in upper_text
        for k in ("IRCTC", "INDIAN RAILWAYS", "SHATABDI", "ELECTRONIC RESERVATION")
    ) or re.search(r"\bPNR\b", upper_text):
        return _BUILTIN_SCHEMA_BY_TYPE["RAILWAY_TICKET"]
    if any(k in upper_text for k in ("IRDAI", "INSURANCE CLAIM", "CLAIM REF", "POLICY ID")):
        return _BUILTIN_SCHEMA_BY_TYPE["INSURANCE_CLAIM"]
    if any(k in upper_text for k in ("DISCHARGE SUMMARY", "DISCHARGE MEDS", "IPD NO")):
        return _BUILTIN_SCHEMA_BY_TYPE["DISCHARGE_SUMMARY"]
    if any(
        k in upper_text for k in ("ELECTRICITY BILL", "POWER CORP", "UPPCL", "SMART METER", "KWH")
    ):
        return _BUILTIN_SCHEMA_BY_TYPE["UTILITY_BILL"]
    if any(
        k in upper_text
        for k in ("HEMOGLOBIN", "HBA1C", "NABL", "PATHOLOGY", "DIAGNOSTIC REPORT")
    ):
        return _BUILTIN_SCHEMA_BY_TYPE["LAB_REPORT"]
    if any(
        k in upper_text
        for k in ("HIGH COURT", "SUPREME COURT", "WRIT PETITION", "DIVISION BENCH", "GAZETTE")
    ):
        return _BUILTIN_SCHEMA_BY_TYPE["COURT_CIRCULAR"]
    if any(
        k in upper_text
        for k in ("LEAVE AND LICENSE", "RENT AGREEMENT", "LEASE DEED", "LESSOR", "LESSEE")
    ):
        return _BUILTIN_SCHEMA_BY_TYPE["RENTAL_DEED"]

    if existing_doc_type in _BUILTIN_SCHEMA_BY_TYPE:
        return _BUILTIN_SCHEMA_BY_TYPE[existing_doc_type]

    inferred_title = str(extracted_data.get("document_type") or "").strip()
    if inferred_title and not is_field_label_echo("document_type", inferred_title):
        return (
            inferred_title,
            list(extracted_data.keys()) or ["document_type", "holder_name", "date"],
        )
    return "General Document", ["title", "date", "reference_number", "summary_text"]


_LEAD_LABEL_PREFIX_RE = re.compile(
    r"^(?:Holder\s*Name|Full\s*Name|Elector'?s?\s*Name|Employee\s*Name|"
    r"Owner\s*Name|Father'?s?\s*Name|Husband'?s?\s*Name|Name|S/O|D/O|W/O|C/O)\s*[:.\-]\s*",
    re.IGNORECASE,
)


def _prefer_spaced_name(
    current: Any,
    candidate: str,
    field_name: str = "holder_name",
) -> str:
    """Keep candidate when current is absent or when candidate restores missing spaces."""
    cand = normalize_ocr_line(_LEAD_LABEL_PREFIX_RE.sub("", candidate)).strip(" :-.")
    if not cand or is_field_label_echo(field_name, cand):
        return _LEAD_LABEL_PREFIX_RE.sub("", str(current or "").strip()).strip(" :-.")
    cur = normalize_ocr_line(_LEAD_LABEL_PREFIX_RE.sub("", str(current or "").strip())).strip(
        " :-."
    )
    if not cur or is_field_label_echo(field_name, cur):
        return cand
    if " " not in cur and " " in cand:
        norm_cur = re.sub(r"\s+", "", cur).upper()
        norm_cand = re.sub(r"\s+", "", cand).upper()
        if norm_cur == norm_cand or cur.upper() in cand.upper().split():
            return cand
    return cur
    return cur


def recover_multi_id_names_and_fields(
    clean_lines: list[dict[str, Any]],
    extracted_data: dict[str, Any],
    category_label: str,
    *,
    raw_text: str = "",
) -> dict[str, Any]:
    """Recover missed ID holder_name, father_name, and ID numbers across multi-ID documents."""
    data = dict(extracted_data)
    texts: list[str] = []
    if raw_text:
        texts.extend(normalize_ocr_line(ln) for ln in raw_text.splitlines() if ln.strip())
    texts.extend(
        normalize_ocr_line(str(item.get("text", "")))
        for item in clean_lines
        if item.get("text")
    )
    texts = [t for t in texts if t]
    joined = "\n".join(texts)
    upper = joined.upper()

    # 1. Passport MRZ & Given+Surname deterministic parsing (accurate even at 20-30 DPI)
    for line_upper in [t.upper() for t in texts]:
        if mrz := _PASSPORT_MRZ_NAME_RE.search(line_upper.replace(" ", "")):
            surname = mrz.group(1).replace("<", " ").strip()
            given = mrz.group(2).replace("<", " ").strip()
            full_name = re.sub(r"\s+", " ", f"{given} {surname}").strip()
            if full_name and not is_field_label_echo("holder_name", full_name):
                data["holder_name"] = _prefer_spaced_name(data.get("holder_name"), full_name)
                data.setdefault("document_type", "Indian Passport")
                break

    if m_given := _GIVEN_NAME_RE.search(joined):
        given_v = normalize_ocr_line(m_given.group(1)).strip(" :-.")
        surname_v = ""
        if m_sur := _SURNAME_RE.search(joined):
            surname_v = normalize_ocr_line(m_sur.group(1)).strip(" :-.")
        composed = re.sub(r"\s+", " ", f"{given_v} {surname_v}").strip()
        if composed and not is_field_label_echo("holder_name", composed):
            data["holder_name"] = _prefer_spaced_name(data.get("holder_name"), composed)

    # 2. Specific permitted ID numbers & passport place of issue
    if category_label == "Driving License":
        data.setdefault("document_type", "Driving License")
        if m := _DL_RE.search(upper):
            data["dl_number"] = re.sub(r"\s+", "", m.group(1))
    elif category_label == "Indian Passport":
        raw_dt = str(data.get("document_type", "")).strip().upper()
        if raw_dt in {"", "PASSPORTDL", "ID_PASSPORT_DL"}:
            data["document_type"] = "Indian Passport"
        if m := _PASSPORT_NO_RE.search(upper):
            data["passport_number"] = m.group(1)
        if not data.get("place_of_issue"):
            raw_place = str(data.get("place", "")).strip()
            if raw_place and not is_field_label_echo("place_of_issue", raw_place):
                data["place_of_issue"] = normalize_ocr_line(raw_place).strip(" :-.")
                data.pop("place", None)
            elif mp := _PLACE_ISSUE_RE.search(joined):
                place_val = normalize_ocr_line(mp.group(1)).strip(" :-.")
                if place_val and not is_field_label_echo("place_of_issue", place_val):
                    data["place_of_issue"] = place_val
        raw_sur = str(data.get("surname", "")).strip()
        if raw_sur:
            cur_h = str(data.get("holder_name", "")).strip()
            if cur_h and raw_sur.upper() not in cur_h.upper().split():
                data["holder_name"] = _prefer_spaced_name(cur_h, f"{cur_h} {raw_sur}")
            data.pop("surname", None)
    elif category_label == "Voter ID (EPIC)":
        data.setdefault("document_type", "Voter ID (EPIC)")
        if m := _EPIC_RE.search(upper):
            data["epic_number"] = m.group(1)
    elif category_label == "Vehicle RC":
        data.setdefault("document_type", "Vehicle RC")
        if m := _VEHICLE_RC_RE.search(upper):
            data["registration_number"] = re.sub(r"\s+", "", m.group(1))

    # 3. Inline labeled name extraction ("Name: ...", "S/O: ...", "Father's Name: ...")
    for m in _INLINE_HOLDER_RE.finditer(joined):
        cand = normalize_ocr_line(m.group(1))
        if cand and not is_field_label_echo("holder_name", cand):
            data["holder_name"] = _prefer_spaced_name(data.get("holder_name"), cand)

    for m in _INLINE_FATHER_RE.finditer(joined):
        cand = normalize_ocr_line(m.group(1))
        if (
            cand
            and not is_field_label_echo("father_name", cand)
            and cand.upper() != str(data.get("holder_name", "")).strip().upper()
        ):
            data["father_name"] = _prefer_spaced_name(
                data.get("father_name"), cand, field_name="father_name"
            )

    # 4. Next-line lookup when label is on line i and real name is on line i+1
    for i, line_txt in enumerate(texts[:-1]):
        low = line_txt.lower()
        nxt = texts[i + 1].strip()
        if (
            not data.get("holder_name")
            and any(k in low for k in ("name", "holder", "elector", "employee", "given"))
            and "father" not in low
            and "mother" not in low
            and "surname" not in low
            and not is_field_label_echo("holder_name", nxt)
            and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,48}", nxt)
        ):
            data["holder_name"] = nxt
        if (
            not data.get("father_name")
            and any(k in low for k in ("father", "s/o", "d/o", "w/o", "husband"))
            and not is_field_label_echo("father_name", nxt)
            and nxt.upper() != str(data.get("holder_name", "")).strip().upper()
            and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,48}", nxt)
        ):
            data["father_name"] = nxt

    if not data.get("date_of_birth"):
        valid_till_val = str(data.get("valid_till") or "").strip()
        for cand_date, start_idx in extract_valid_dates(upper):
            if cand_date == valid_till_val:
                continue
            line_start = upper.rfind("\n", 0, start_idx) + 1
            prefix = upper[line_start:start_idx]
            if any(
                tag in prefix
                for tag in ("VALID", "EXPIR", "ISSUE", "REGIS", "TILL", "UPTO", "UP TO")
            ):
                if not data.get("valid_till") and any(
                    vtag in prefix for vtag in ("VALID", "EXPIR", "TILL", "UPTO", "UP TO")
                ):
                    data["valid_till"] = cand_date
                continue
            data["date_of_birth"] = cand_date
            break

    return data


def encode_cropped_preview_data_url(image: np.ndarray, max_dim: int = 960) -> str:
    """Encode RAM-only auto-cropped/enhanced preview as JPEG data URL so BBoxes align 1:1."""
    h, w = image.shape[:2]
    longest = max(h, w)
    if _CV2_AVAILABLE and cv2 is not None:
        preview = image
        if longest > max_dim:
            scale = max_dim / float(longest)
            preview = cv2.resize(
                image,
                (max(1, int(w * scale)), max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        ok, buf = cv2.imencode(".jpg", preview, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if not ok:
            return ""
        return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")

    rgb = image[:, :, ::-1] if image.ndim == 3 else image
    with Image.fromarray(rgb) as im:
        if longest > max_dim:
            scale = max_dim / float(longest)
            im = im.resize(
                (max(1, int(w * scale)), max(1, int(h * scale))),
                Image.Resampling.LANCZOS,
            )
        out_buf = io.BytesIO()
        im.save(out_buf, format="JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")


def build_final_clean_payload(
    category_label: str,
    schema_fields: list[str],
    extracted_data: dict[str, Any],
) -> tuple[dict[str, Any], list[str], str]:
    """Strip empty/echo keys, compute missing fields against category schema, build Clean Text."""
    clean_data = {
        k: v
        for k, v in extracted_data.items()
        if v is not None and str(v).strip() != "" and not is_field_label_echo(k, v)
    }
    missing = [
        f
        for f in schema_fields
        if not clean_data.get(f)
        and not (
            category_label == "Aadhaar / PAN KYC"
            and clean_data.get("pan_entity_type") == "Company"
            and f == "father_name"
        )
    ]
    clean_text = format_clean_summary(category_label, clean_data, missing)
    return clean_data, missing, clean_text
