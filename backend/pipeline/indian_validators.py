"""Stage 3 Deterministic Indian ID Checksums & GST Invoice Arithmetic Validators.

All sensitive ID digits are validated strictly in RAM BEFORE DPDP PII masking,
and validation reports never echo unmasked Aadhaar, PAN, or full bank numbers.
"""

from __future__ import annotations

import re
from typing import Any

# Verhoeff dihedral multiplication table D5
_VERHOEFF_D: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)

_VERHOEFF_P: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

_VERHOEFF_INV: tuple[int, ...] = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)

_DIGIT_STRIP_TRANS = str.maketrans("", "", " \t\r\n-")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_CHAR_INDEX: dict[str, int] = {ch: idx for idx, ch in enumerate(_GSTIN_CHARS)}
_PAN_FORMAT_RE = re.compile(r"\b([A-Z]{3}[PCHFATBLJG][A-Z][0-9]{4}[A-Z])\b")
_GSTIN_FORMAT_RE = re.compile(
    r"\b([0-3][0-9][A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b"
)
_GSTIN_CANDIDATE_RE = re.compile(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]{3}\b")
_AADHAAR_CANDIDATE_RE = re.compile(r"\b(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b")

_MONEY_RE = r"(?:(?:INR|Rs\.?|₹)\s*)?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
_SUBTOTAL_RE = re.compile(
    rf"(?im)\b(?:taxable(?:\s+value|\s+amount)?|sub[\s-]?total|base\s+amount)\b[^0-9\n]{{0,18}}{_MONEY_RE}"
)
_CGST_RE = re.compile(rf"(?im)\bCGST\b[^0-9\n]{{0,24}}{_MONEY_RE}")
_SGST_RE = re.compile(rf"(?im)\bSGST\b[^0-9\n]{{0,24}}{_MONEY_RE}")
_IGST_RE = re.compile(rf"(?im)\bIGST\b[^0-9\n]{{0,24}}{_MONEY_RE}")
_TOTAL_RE = re.compile(
    rf"(?im)\b(?:grand\s+total|total\s+payable|invoice\s+total|net\s+payable)\b[^0-9\n]{{0,28}}{_MONEY_RE}"
)


def compute_verhoeff_check_digit(partial_digits: str) -> str:
    """Compute the trailing Verhoeff check digit for a numeric string."""
    digits = partial_digits.translate(_DIGIT_STRIP_TRANS)
    if not digits.isdigit():
        raise ValueError("Verhoeff input must contain digits only")
    c = 0
    for idx, ch in enumerate(reversed(digits), start=1):
        c = _VERHOEFF_D[c][_VERHOEFF_P[idx % 8][int(ch)]]
    return str(_VERHOEFF_INV[c])


def is_valid_verhoeff_id(raw_id: str) -> bool:
    """Verify a 12-digit Indian National ID (Aadhaar) with Verhoeff mod-10 dihedral checksum."""
    digits = raw_id.translate(_DIGIT_STRIP_TRANS)
    if len(digits) != 12 or not digits.isdigit():
        return False
    if digits[0] in {"0", "1"}:
        return False
    c = 0
    for idx, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[idx % 8][int(ch)]]
    return c == 0


def is_valid_pan(raw_pan: str) -> bool:
    """Validate 10-character Indian Permanent Account Number (PAN) & holder type code."""
    cleaned = raw_pan.strip().upper()
    return bool(_PAN_FORMAT_RE.fullmatch(cleaned))


def compute_gstin_check_char(prefix_14: str) -> str:
    """Compute the 15th GSTIN base-36 weighted Luhn check character."""
    cleaned = prefix_14.strip().upper()
    if len(cleaned) != 14:
        raise ValueError("GSTIN prefix must be 14 characters")
    factor = 1
    total = 0
    mod = len(_GSTIN_CHARS)
    for ch in cleaned:
        code_point = _GSTIN_CHAR_INDEX.get(ch, -1)
        if code_point < 0:
            raise ValueError(f"Invalid GSTIN character: {ch!r}")
        digit = code_point * factor
        factor = 2 if factor == 1 else 1
        digit = (digit // mod) + (digit % mod)
        total += digit
    check_val = (mod - (total % mod)) % mod
    return _GSTIN_CHARS[check_val]


def is_valid_gstin(raw_gstin: str) -> bool:
    """Validate 15-character Indian GSTIN structure and weighted check digit."""
    cleaned = raw_gstin.strip().upper()
    if not _GSTIN_FORMAT_RE.fullmatch(cleaned):
        return False
    try:
        return cleaned[14] == compute_gstin_check_char(cleaned[:14])
    except ValueError:
        return False


def _parse_money(val: str) -> float | None:
    try:
        return float(val.replace(",", "").strip())
    except ValueError:
        return None


def validate_invoice_tax_math(
    raw_text: str,
    fields: dict[str, str],
    tables: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Check whether Taxable/Subtotal + GST matches Grand/Total Payable within ₹1 rounding."""
    corpus = raw_text + "\n" + "\n".join(f"{k}: {v}" for k, v in fields.items())

    subtotal_match = _SUBTOTAL_RE.search(corpus)
    total_match = _TOTAL_RE.search(corpus)
    if not total_match:
        return None
    grand_total = _parse_money(total_match.group(1))
    if grand_total is None or grand_total <= 0:
        return None

    cgst = sum(_parse_money(m.group(1)) or 0.0 for m in _CGST_RE.finditer(corpus))
    sgst = sum(_parse_money(m.group(1)) or 0.0 for m in _SGST_RE.finditer(corpus))
    igst = sum(_parse_money(m.group(1)) or 0.0 for m in _IGST_RE.finditer(corpus))
    tax_sum = cgst + sgst + igst

    subtotal: float | None = _parse_money(subtotal_match.group(1)) if subtotal_match else None
    if subtotal is None and tables:
        # Attempt summing numeric rightmost column if named Taxable / Amount
        for tbl in tables:
            headers = [str(h).lower() for h in tbl.get("headers", [])]
            taxable_idx = next(
                (i for i, h in enumerate(headers) if "taxable" in h or "amount" in h),
                None,
            )
            if taxable_idx is not None:
                col_sum = 0.0
                for row in tbl.get("rows", []):
                    if taxable_idx < len(row):
                        col_sum += _parse_money(str(row[taxable_idx])) or 0.0
                if col_sum > 0:
                    subtotal = col_sum
                    break

    if subtotal is None:
        return None

    expected_total = round(subtotal + tax_sum, 2)
    diff = round(abs(expected_total - grand_total), 2)
    passed = diff <= 1.0 or abs(round(subtotal * 1.18, 2) - grand_total) <= 2.0
    return {
        "id": "invoice_tax_math",
        "label": "Tax Math Verified" if passed else "Tax Math Mismatch",
        "passed": passed,
        "detail": (
            f"Subtotal ₹{subtotal:,.2f} + GST ₹{tax_sum:,.2f} vs Total ₹{grand_total:,.2f} "
            f"(Δ ₹{diff:,.2f})"
        ),
    }


def run_indian_validation_suite(
    raw_text: str,
    fields: dict[str, str],
    tables: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run deterministic ID/GST/Tax checks in RAM without leaking raw PII."""
    checks: list[dict[str, Any]] = []
    upper = raw_text.upper()

    for match in _PAN_FORMAT_RE.finditer(upper):
        pan = match.group(1)
        checks.append(
            {
                "id": "pan_format",
                "label": "PAN Format ✓" if is_valid_pan(pan) else "PAN Format Check",
                "passed": is_valid_pan(pan),
                "detail": f"Masked PAN {pan[:2]}***{pan[-2:]}",
            }
        )
        break

    gst_match = _GSTIN_CANDIDATE_RE.search(upper)
    if gst_match:
        gstin = gst_match.group(0)
        gst_ok = is_valid_gstin(gstin)
        checks.append(
            {
                "id": "gstin_checksum",
                "label": "GSTIN ✓" if gst_ok else "GSTIN Checksum Warning",
                "passed": gst_ok,
                "detail": f"State {gstin[:2]} · {gstin[:4]}***{gstin[-2:]}",
            }
        )

    for match in _AADHAAR_CANDIDATE_RE.finditer(raw_text):
        digits = match.group(1).translate(_DIGIT_STRIP_TRANS)
        valid = is_valid_verhoeff_id(digits)
        checks.append(
            {
                "id": "verhoeff_id",
                "label": "Verhoeff ID ✓" if valid else "ID Checksum Review",
                "passed": valid,
                "detail": f"12-digit Verhoeff check (XXXX XXXX {digits[-4:]})",
            }
        )
        break

    tax_check = validate_invoice_tax_math(raw_text, fields, tables)
    if tax_check is not None:
        checks.append(tax_check)

    needs_review = any(not chk["passed"] for chk in checks)
    return {
        "checks": checks,
        "needs_human_review": needs_review,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
    }
