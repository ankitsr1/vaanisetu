"""Multi-Page Indic Roll Digitizer & Zero-Fine-Tuning Post-OCR Field Reconciler."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from typing import Any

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
    norm = unicodedata.normalize("NFC", str(text or "")).strip()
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
        cleaned.startswith(tok) for tok in ("female", "म", "महिला", "स्त्री", "பெண்", "స్త్రీ", "মহি")
    ):
        return "Female"
    if cleaned in _OTHER_TOKENS:
        return "Other"
    return normalize_indic_nfc(raw_gender)


def repair_positional_epic_or_pan(token: str, *, kind: str = "auto") -> str:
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

    # Auto mode: compare minimum character substitutions needed for EPIC (3A7N) vs PAN (5A4N1A)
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


def _parse_page_records(page_item: dict[str, Any]) -> list[dict[str, Any]]:
    page_no = int(page_item.get("page", 1) or 1)
    raw_recs = page_item.get("records")
    out: list[dict[str, Any]] = []
    if isinstance(raw_recs, list) and raw_recs:
        for rec in raw_recs:
            if not isinstance(rec, dict):
                continue
            raw_id = str(rec.get("id_no", "") or "").strip()
            id_kind = str(rec.get("id_kind", "auto") or "auto").lower()
            out.append(
                {
                    "page": page_no,
                    "serial_no": int(rec["serial_no"])
                    if rec.get("serial_no") is not None
                    else None,
                    "name": normalize_indic_nfc(str(rec.get("name", ""))),
                    "relation_name": normalize_indic_nfc(str(rec.get("relation_name", ""))),
                    "id_no": repair_positional_epic_or_pan(raw_id, kind=id_kind) if raw_id else "",
                    "gender": canonicalize_indic_gender(str(rec.get("gender", ""))),
                    "age": rec.get("age"),
                }
            )
        return out

    raw_text = str(page_item.get("text", "") or "")
    for line in raw_text.splitlines():
        m = _LINE_SERIAL_RE.match(line.strip())
        if not m:
            continue
        sr_no = int(m.group(1))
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
    return out


def reconcile_multi_page_serial_records(pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Reconcile sequential Indic form/roll rows across pages and flag missing/duplicate IDs."""
    records: list[dict[str, Any]] = []
    for p_item in pages:
        if isinstance(p_item, dict):
            records.extend(_parse_page_records(p_item))

    serials = sorted({int(r["serial_no"]) for r in records if r.get("serial_no") is not None})
    missing_serials: list[dict[str, Any]] = []
    if serials:
        min_sr = serials[0]
        max_sr = serials[-1]
        present = set(serials)
        page_by_serial = {
            int(r["serial_no"]): int(r["page"]) for r in records if r.get("serial_no") is not None
        }
        for candidate in range(min_sr, max_sr + 1):
            if candidate not in present:
                est_page = (
                    page_by_serial.get(candidate - 1) or page_by_serial.get(candidate + 1) or 1
                )
                missing_serials.append(
                    {
                        "serial_no": candidate,
                        "page": est_page,
                        "severity": "warning",
                        "reason": f"Serial #{candidate} missing near page {est_page}",
                    }
                )
        total_expected = (max_sr - min_sr) + 1
    else:
        total_expected = len(records)

    seen_ids: dict[str, int] = {}
    duplicate_ids: list[dict[str, Any]] = []
    for rec in records:
        id_val = str(rec.get("id_no", "")).strip()
        if not id_val:
            continue
        if id_val in seen_ids:
            duplicate_ids.append(
                {
                    "id_no": id_val,
                    "first_page": seen_ids[id_val],
                    "duplicate_page": int(rec["page"]),
                }
            )
        else:
            seen_ids[id_val] = int(rec["page"])

    total_extracted = len(records)
    completeness_pct = (
        round(min(100.0, (total_extracted / max(1, total_expected)) * 100.0), 2)
        if total_expected > 0
        else 100.0
    )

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

    return {
        "verify_gate": "Vaani-Verify™",
        "total_pages": len(pages),
        "total_expected": total_expected,
        "total_extracted": total_extracted,
        "completeness_pct": completeness_pct,
        "missing_serials": missing_serials,
        "duplicate_ids": duplicate_ids,
        "records": records,
        "csv": csv_buf.getvalue(),
    }
