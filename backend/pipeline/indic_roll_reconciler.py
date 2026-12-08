"""OOM-safe Multi-Page Indic Roll Digitizer & Zero-Fine-Tuning Post-OCR Field Reconciler."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import os
import re
import unicodedata
from typing import Any

MAX_RECONCILE_RECORDS = 50_000
MAX_RECONCILE_SERIAL = 50_000
MAX_CARDS_PER_PAGE = 200
MAX_REPORTED_GAPS = 100
MAX_REPORTED_DUPLICATES = 50
MAX_FLAGGED_PAGES = 100

_STR_SPACE_BEFORE_MATRA_RE = re.compile(
    r"(?<=[\u0900-\u0D7F])\s+(?=[\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962-\u0963"
    r"\u0B82-\u0BCD\u0C00-\u0C4D\u0981-\u09CD])"
)
_FORMULA_PREFIX_RE = re.compile(r"^[=+\-@\t\r]")

_DIGIT_TO_ALPHA = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"})
_ALPHA_TO_DIGIT = str.maketrans(
    {
        "O": "0",
        "Q": "0",
        "D": "0",
        "I": "1",
        "L": "1",
        "|": "1",
        "S": "5",
        "B": "8",
        "Z": "2",
        "G": "6",
    }
)

_MALE_TOKENS = frozenset(
    {
        "m",
        "male",
        "पु",
        "पु०",
        "पु.",
        "पुरुष",
        "पुरूष",
        "ஆண்",
        "పురుషుడు",
        "పు",
        "পুরুষ",
        "ಪುರುಷ",
        "പുരുഷൻ",
        "પુરુષ",
        "ਪੁਰਸ਼",
    }
)
_FEMALE_TOKENS = frozenset(
    {
        "f",
        "female",
        "म",
        "म०",
        "म.",
        "महिला",
        "स्त्री",
        "பெண்",
        "స్త్రీ",
        "మ",
        "মহিলা",
        "ಮಹಿಳೆ",
        "സ്ത്രീ",
        "સ્ત્રી",
        "ਮਹਿਲਾ",
    }
)
_OTHER_TOKENS = frozenset({"o", "t", "other", "third gender", "अन्य", "इतर", "म०/पु०"})

_PAN_EXACT_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
_EPIC_EXACT_RE = re.compile(r"^[A-Z]{3}\d{7}$")
_LINE_SERIAL_RE = re.compile(
    r"^\s*(?:#|Sr\.?\s*No\.?|क्र\.?\s*सं\.?)?\s*(\d{1,5})[).:\s-]+(.+)$",
    re.IGNORECASE,
)


def normalize_indic_nfc(text: str) -> str:
    """Normalize Indic Unicode via NFC and stitch broken combining matra spaces."""
    norm = unicodedata.normalize("NFC", str(text or ""))
    norm = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", norm).strip()
    norm = _STR_SPACE_BEFORE_MATRA_RE.sub("", norm)
    return " ".join(norm.split())


def canonicalize_indic_gender(raw_gender: str) -> str:
    """Map multilingual gender tokens across 22 Indian languages to Male/Female/Other."""
    cleaned = normalize_indic_nfc(raw_gender).strip(" .:-").lower()
    if not cleaned:
        return ""
    if cleaned in _MALE_TOKENS or any(
        cleaned.startswith(tok) for tok in ("male", "पु", "ஆண்", "పురు", "পুরু")
    ):
        return "Male"
    if cleaned in _FEMALE_TOKENS or any(
        cleaned.startswith(tok)
        for tok in ("female", "म", "महिला", "स्त्री", "பெண்", "స్త్రీ", "মহি")
    ):
        return "Female"
    if cleaned in _OTHER_TOKENS:
        return "Other"
    return normalize_indic_nfc(raw_gender)


def repair_positional_epic_or_pan(token: str, kind: str = "auto") -> str:
    """Repair deterministic OCR digit/letter confusions in PAN (5A4N1A) or EPIC (3A7N) IDs."""
    raw = re.sub(r"[^A-Za-z0-9]", "", str(token or "")).upper()
    if len(raw) != 10:
        return str(token or "").strip()

    if kind == "pan" or (kind == "auto" and _PAN_EXACT_RE.match(raw)):
        head = raw[:5].translate(_DIGIT_TO_ALPHA)
        mid = raw[5:9].translate(_ALPHA_TO_DIGIT)
        tail = raw[9:].translate(_DIGIT_TO_ALPHA)
        cand = head + mid + tail
        return cand if _PAN_EXACT_RE.match(cand) else raw

    if kind == "epic":
        head = raw[:3].translate(_DIGIT_TO_ALPHA)
        tail = raw[3:].translate(_ALPHA_TO_DIGIT)
        cand = head + tail
        return cand if _EPIC_EXACT_RE.match(cand) else raw

    epic_cand = raw[:3].translate(_DIGIT_TO_ALPHA) + raw[3:].translate(_ALPHA_TO_DIGIT)
    pan_cand = (
        raw[:5].translate(_DIGIT_TO_ALPHA)
        + raw[5:9].translate(_ALPHA_TO_DIGIT)
        + raw[9:].translate(_DIGIT_TO_ALPHA)
    )
    valid_epic = bool(_EPIC_EXACT_RE.match(epic_cand))
    valid_pan = bool(_PAN_EXACT_RE.match(pan_cand))
    if valid_epic and valid_pan:
        epic_edits = sum(a != b for a, b in zip(raw, epic_cand, strict=True))
        pan_edits = sum(a != b for a, b in zip(raw, pan_cand, strict=True))
        return epic_cand if epic_edits < pan_edits else pan_cand
    if valid_pan:
        return pan_cand
    if valid_epic:
        return epic_cand
    return raw


def sanitize_csv_cell(value: Any) -> str:
    """Escape formula-injection prefixes (=, +, -, @, tab, CR) cleanly before CSV export."""
    text = str(value if value is not None else "")
    if _FORMULA_PREFIX_RE.match(text):
        return "'" + text
    return text


def _coerce_bounded_serial(raw_sn: Any) -> int | None:
    if raw_sn is None or str(raw_sn).strip() == "":
        return None
    if isinstance(raw_sn, bool):
        raise ValueError("serial_no cannot be boolean.")
    try:
        sn = int(str(raw_sn).strip())
    except ValueError as exc:
        raise ValueError(f"Invalid non-integer serial_no: {raw_sn!r}") from exc
    if sn < 1 or sn > MAX_RECONCILE_SERIAL:
        raise ValueError(
            f"serial_no {sn} outside safe bounds (1..{MAX_RECONCILE_SERIAL})."
        )
    return sn


def _normalize_single_record(rec: dict[str, Any], *, page_no: int) -> dict[str, Any]:
    raw_id = str(rec.get("id_no", "") or "").strip()
    id_kind = str(rec.get("id_kind", "auto") or "auto").lower()
    sn = _coerce_bounded_serial(rec.get("serial_no"))
    return {
        "page": int(rec.get("page") or page_no or 1),
        "serial_no": sn,
        "name": normalize_indic_nfc(str(rec.get("name", ""))),
        "relation_name": normalize_indic_nfc(str(rec.get("relation_name", ""))),
        "id_no": repair_positional_epic_or_pan(raw_id, kind=id_kind) if raw_id else "",
        "gender": canonicalize_indic_gender(str(rec.get("gender", ""))),
        "age": rec.get("age"),
    }


def _parse_page_records(
    page_item: dict[str, Any],
    *,
    running_limit: int = MAX_RECONCILE_RECORDS,
) -> list[dict[str, Any]]:
    page_no = int(page_item.get("page", 1) or 1)
    if page_no < 1 or page_no > 10_000:
        raise ValueError("Page index must be between 1 and 10,000.")
    raw_recs = page_item.get("records")
    out: list[dict[str, Any]] = []
    if isinstance(raw_recs, list) and raw_recs:
        if len(raw_recs) > running_limit:
            raise ValueError(f"Record count exceeds safe batch limit ({MAX_RECONCILE_RECORDS}).")
        for rec in raw_recs:
            if not isinstance(rec, dict):
                continue
            out.append(_normalize_single_record(rec, page_no=page_no))
        return out

    raw_text = str(page_item.get("text", "") or "")
    for line in raw_text.splitlines():
        m = _LINE_SERIAL_RE.match(line.strip())
        if not m:
            continue
        sr_no = _coerce_bounded_serial(m.group(1))
        rest = m.group(2).strip()
        parts = [p.strip() for p in re.split(r"[|,\t]+", rest) if p.strip()]
        name_val = normalize_indic_nfc(parts[0]) if parts else ""
        id_val = ""
        gender_val = ""
        for tok in parts[1:]:
            repaired = repair_positional_epic_or_pan(tok)
            if _PAN_EXACT_RE.match(repaired) or _EPIC_EXACT_RE.match(repaired):
                id_val = repaired
            elif canonicalize_indic_gender(tok) in {"Male", "Female", "Other"}:
                gender_val = canonicalize_indic_gender(tok)
        out.append(
            {
                "page": page_no,
                "serial_no": sr_no,
                "name": name_val,
                "relation_name": "",
                "id_no": id_val,
                "gender": gender_val,
                "age": None,
            }
        )
        if len(out) > running_limit:
            raise ValueError(f"Record count exceeds safe batch limit ({MAX_RECONCILE_RECORDS}).")
    return out


def _render_records_csv(records: list[dict[str, Any]]) -> str:
    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(["page", "serial_no", "name", "id_no", "gender", "age"])
    for rec in records:
        writer.writerow(
            [
                sanitize_csv_cell(rec.get("page", "")),
                sanitize_csv_cell(rec.get("serial_no", "")),
                sanitize_csv_cell(rec.get("name", "")),
                sanitize_csv_cell(rec.get("id_no", "")),
                sanitize_csv_cell(rec.get("gender", "")),
                sanitize_csv_cell("" if rec.get("age") is None else rec.get("age")),
            ]
        )
    return csv_buf.getvalue()


def anonymize_records_hmac(
    records: list[dict[str, Any]],
    *,
    hmac_key: bytes | None = None,
) -> list[dict[str, Any]]:
    """Pseudonymize EPIC/PAN IDs cleanly in RAM via HMAC-SHA256 without retaining plaintext."""
    key = hmac_key if hmac_key is not None else os.urandom(32)
    out: list[dict[str, Any]] = []
    for rec in records:
        copy_rec = dict(rec)
        id_val = str(copy_rec.get("id_no") or "").strip()
        if id_val:
            digest = hmac.new(key, id_val.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
            copy_rec["id_no"] = f"anon_{digest}"
        out.append(copy_rec)
    return out


def reconcile_multi_page_serial_records(
    pages_or_records: list[dict[str, Any]],
    *,
    cover_sheet_total: int | None = None,
    cards_per_page: int = 30,
    max_delta_percent: float = 0.5,
    anonymize_ids: bool = False,
) -> dict[str, Any]:
    """OOM-safe bounded reconciler capping serials/records <= 50,000 with lazy gap scanning."""
    if cover_sheet_total is not None:
        if isinstance(cover_sheet_total, bool):
            raise ValueError("cover_sheet_total cannot be boolean.")
        if cover_sheet_total < 0 or cover_sheet_total > MAX_RECONCILE_SERIAL:
            raise ValueError(
                f"cover_sheet_total must be between 0 and {MAX_RECONCILE_SERIAL}."
            )
    if cards_per_page < 1 or cards_per_page > MAX_CARDS_PER_PAGE:
        raise ValueError(f"cards_per_page must be between 1 and {MAX_CARDS_PER_PAGE}.")

    is_page_list = any(
        isinstance(item, dict) and ("records" in item or "text" in item)
        for item in pages_or_records
    )

    records: list[dict[str, Any]] = []
    if is_page_list:
        for p_item in pages_or_records:
            if not isinstance(p_item, dict):
                continue
            remaining = MAX_RECONCILE_RECORDS - len(records)
            if remaining <= 0:
                raise ValueError(
                    f"Record count exceeds safe batch limit ({MAX_RECONCILE_RECORDS})."
                )
            records.extend(_parse_page_records(p_item, running_limit=remaining))
        total_pages = len(pages_or_records)
    else:
        if len(pages_or_records) > MAX_RECONCILE_RECORDS:
            raise ValueError(
                f"Record count exceeds safe batch limit ({MAX_RECONCILE_RECORDS})."
            )
        for rec in pages_or_records:
            if isinstance(rec, dict):
                records.append(_normalize_single_record(rec, page_no=1))
        total_pages = max(
            1,
            ((len(records) - 1) // cards_per_page) + 1 if records else 0,
        )

    seen_counts: dict[int, int] = {}
    duplicate_serials: list[int] = []
    page_by_serial: dict[int, int] = {}
    min_serial: int | None = None
    max_serial = 0

    for rec in records:
        sn = rec.get("serial_no")
        if sn is None:
            continue
        sn_int = int(sn)
        min_serial = sn_int if min_serial is None else min(min_serial, sn_int)
        max_serial = max(max_serial, sn_int)
        page_by_serial.setdefault(sn_int, int(rec.get("page") or 1))
        seen_counts[sn_int] = seen_counts.get(sn_int, 0) + 1
        if seen_counts[sn_int] == 2 and len(duplicate_serials) < MAX_REPORTED_DUPLICATES:
            duplicate_serials.append(sn_int)

    if cover_sheet_total is not None and cover_sheet_total > 0:
        expected = int(cover_sheet_total)
        scan_lo = 1
        scan_hi = expected
        present_in_expected = sum(1 for s in seen_counts if 1 <= s <= expected)
        extracted_unique = len(seen_counts)
        missing_count = max(0, expected - present_in_expected)
    elif min_serial is not None:
        scan_lo = min_serial
        scan_hi = max_serial
        expected = (scan_hi - scan_lo) + 1
        extracted_unique = len(seen_counts)
        missing_count = max(0, expected - extracted_unique)
    else:
        scan_lo = 1
        scan_hi = 0
        expected = len(records)
        extracted_unique = len(records)
        missing_count = 0

    missing_serials: list[dict[str, Any]] = []
    flagged_pages_set: set[int] = set()
    if scan_hi >= scan_lo and missing_count > 0:
        for candidate in range(scan_lo, scan_hi + 1):
            if candidate not in seen_counts:
                est_page = (
                    page_by_serial.get(candidate - 1)
                    or page_by_serial.get(candidate + 1)
                    or (((candidate - 1) // cards_per_page) + 1)
                )
                if len(missing_serials) < MAX_REPORTED_GAPS:
                    missing_serials.append(
                        {
                            "serial_no": candidate,
                            "page": est_page,
                            "severity": "warning",
                            "reason": f"Serial #{candidate} missing near page {est_page}",
                        }
                    )
                if len(flagged_pages_set) < MAX_FLAGGED_PAGES:
                    flagged_pages_set.add(int(est_page))
                if (
                    len(missing_serials) >= MAX_REPORTED_GAPS
                    and len(flagged_pages_set) >= MAX_FLAGGED_PAGES
                ):
                    break

    seen_ids: dict[str, int] = {}
    duplicate_ids: list[dict[str, Any]] = []
    for rec in records:
        id_val = str(rec.get("id_no", "")).strip()
        if not id_val:
            continue
        if id_val in seen_ids:
            if len(duplicate_ids) < MAX_REPORTED_DUPLICATES:
                duplicate_ids.append(
                    {
                        "id_no": id_val,
                        "first_page": seen_ids[id_val],
                        "duplicate_page": int(rec["page"]),
                    }
                )
        else:
            seen_ids[id_val] = int(rec["page"])

    total_extracted = len(records) if is_page_list and min_serial is None else extracted_unique
    completeness_pct = (
        round(min(100.0, (total_extracted / max(1, expected)) * 100.0), 2)
        if expected > 0
        else 100.0
    )
    delta_pct = (
        round((abs(expected - total_extracted) / float(max(1, expected))) * 100.0, 3)
        if expected > 0
        else 0.0
    )
    passed = (delta_pct <= max_delta_percent) and (len(duplicate_serials) == 0)

    if anonymize_ids:
        ephemeral_key = os.urandom(32)
        records = anonymize_records_hmac(records, hmac_key=ephemeral_key)
        for dup in duplicate_ids:
            raw_id = str(dup.get("id_no") or "").strip()
            if raw_id:
                digest = hmac.new(
                    ephemeral_key, raw_id.encode("utf-8"), hashlib.sha256
                ).hexdigest()[:12]
                dup["id_no"] = f"anon_{digest}"

    return {
        "verify_gate": "Vaani-Verify™",
        "total_pages": total_pages,
        "total_expected": expected,
        "expected_total": expected,
        "total_extracted": total_extracted,
        "extracted_count": total_extracted,
        "missing_count": missing_count,
        "completeness_pct": completeness_pct,
        "delta_percent": delta_pct,
        "passed": passed,
        "missing_serials": missing_serials,
        "missing_serial_numbers": [m["serial_no"] for m in missing_serials],
        "duplicate_ids": duplicate_ids,
        "duplicate_serial_numbers": sorted(duplicate_serials),
        "flagged_pages_for_reocr": sorted(flagged_pages_set),
        "records": records,
        "csv": _render_records_csv(records),
    }
