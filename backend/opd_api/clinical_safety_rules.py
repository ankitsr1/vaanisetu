"""Deterministic Indian clinical safety rules: Schedule H/H1/X, DDI, LASA, LLM01 & BBoxes."""

from __future__ import annotations

import base64
import csv
import io
import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any

from PIL import Image

from backend.pipeline.document_ai import _safe_csv_cell

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:ignore\s+(?:all\s+)?(?:previous\s+)?(?:instructions|rules|prompts?)|"
        r"override\s+(?:safety|rules|system)|system\s*prompt|developer\s*mode|"
        r"output\s+confirmed\s*=\s*true|pharmacist_confirmed\s*[:=]\s*true|"
        r"auto[_-]?confirm\s*[:=]\s*true|<\s*script\b|javascript:|=\s*cmd\|)",
        re.IGNORECASE,
    ),
)

_SCHEDULE_X_SALTS: frozenset[str] = frozenset(
    {
        "morphine",
        "fentanyl",
        "oxycodone",
        "ketamine",
        "pethidine",
        "methylphenidate",
        "secobarbital",
        "pentobarbital",
        "amobarbital",
        "methadone",
    }
)

_SCHEDULE_H1_SALTS: frozenset[str] = frozenset(
    {
        "cefixime",
        "cefpodoxime",
        "cefotaxime",
        "ceftriaxone",
        "cefepime",
        "cefoperazone",
        "ceftazidime",
        "levofloxacin",
        "moxifloxacin",
        "sparfloxacin",
        "gatifloxacin",
        "gemifloxacin",
        "meropenem",
        "imipenem",
        "ertapenem",
        "doripenem",
        "linezolid",
        "isoniazid",
        "rifampicin",
        "pyrazinamide",
        "ethambutol",
        "streptomycin",
        "alprazolam",
        "zolpidem",
        "diazepam",
        "chlordiazepoxide",
        "clonazepam",
        "nitrazepam",
        "midazolam",
        "lorazepam",
        "tramadol",
        "pentazocine",
        "buprenorphine",
        "codeine",
        "diphenoxylate",
        "zaleplon",
        "trihexyphenidyl",
    }
)

_SCHEDULE_H_SALTS: frozenset[str] = frozenset(
    {
        "amoxicillin",
        "clavulanic",
        "azithromycin",
        "ciprofloxacin",
        "ofloxacin",
        "pantoprazole",
        "omeprazole",
        "rabeprazole",
        "esomeprazole",
        "domperidone",
        "metformin",
        "glimepiride",
        "sitagliptin",
        "vildagliptin",
        "telmisartan",
        "losartan",
        "amlodipine",
        "atorvastatin",
        "rosuvastatin",
        "aceclofenac",
        "diclofenac",
        "serratiopeptidase",
        "ondansetron",
        "montelukast",
        "levocetirizine",
        "pregabalin",
        "gabapentin",
        "insulin",
        "sertraline",
        "escitalopram",
        "levothyroxine",
        "prednisolone",
        "dexamethasone",
        "ibuprofen",
        "clopidogrel",
        "warfarin",
        "ramipril",
        "metoprolol",
        "furosemide",
        "albendazole",
        "ivermectin",
        "fluconazole",
        "acyclovir",
        "salbutamol",
        "budesonide",
        "tamsulosin",
        "spironolactone",
    }
)

_OTC_SALTS: frozenset[str] = frozenset(
    {
        "paracetamol",
        "acetaminophen",
        "calcium",
        "cholecalciferol",
        "vitamin",
        "ascorbic",
        "methylcobalamin",
        "folic",
        "zinc",
        "ors",
        "sucralfate",
        "magaldrate",
        "simethicone",
        "guaifenesin",
        "ambroxol",
        "dextromethorphan",
    }
)

_PAIRWISE_DDI_ADVISORIES: tuple[tuple[frozenset[str], frozenset[str], str], ...] = (
    (
        frozenset({"aceclofenac", "diclofenac", "ibuprofen"}),
        frozenset({"warfarin", "clopidogrel"}),
        "Bleeding risk advisory: NSAID combined with antiplatelet/anticoagulant.",
    ),
    (
        frozenset({"azithromycin"}),
        frozenset({"ondansetron"}),
        "QT-prolongation caution: Azithromycin co-prescribed with Ondansetron.",
    ),
    (
        frozenset({"telmisartan", "losartan", "ramipril"}),
        frozenset({"spironolactone"}),
        "Hyperkalemia caution: RAAS blocker co-prescribed with Spironolactone.",
    ),
    (
        frozenset({"alprazolam", "diazepam", "clonazepam", "zolpidem"}),
        frozenset({"tramadol", "codeine", "morphine"}),
        "CNS depression caution: Benzodiazepine/Z-drug co-prescribed with opioid analgesic.",
    ),
)

_NSAID_SALTS: frozenset[str] = frozenset({"aceclofenac", "diclofenac", "ibuprofen"})

_BILINGUAL_SCHEDULE_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(?:khali\s*pet|bhookhe\s*pet|empty\s*stomach|a\.?c\.?)\b", re.I),
        "before food",
    ),
    (
        re.compile(
            r"\b(?:khane\s*ke\s*baad|nashte\s*ke\s*baad|after\s*(?:food|meal)|p\.?c\.?)\b", re.I
        ),
        "after food",
    ),
    (
        re.compile(r"\b(?:subah\s*shaam|din\s*me(?:in)?\s*do\s*baar|1-0-1|bd|bid)\b", re.I),
        "twice daily",
    ),
    (re.compile(r"\b(?:din\s*me(?:in)?\s*teen\s*baar|1-1-1|tds|tid)\b", re.I), "three times daily"),
    (re.compile(r"\b(?:raat\s*ko|sone\s*se\s*pehle|0-0-1|hs)\b", re.I), "at bedtime"),
    (re.compile(r"\b(?:subah|1-0-0|od)\b", re.I), "once daily"),
    (re.compile(r"\b(?:jarurat\s*par|zarurat\s*padne\s*par|sos)\b", re.I), "as needed"),
)

_LAB_ORDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("CBC", re.compile(r"\bCBC\b|complete\s+blood\s+count", re.I)),
    ("HbA1c", re.compile(r"\bHbA1c\b", re.I)),
    ("TSH", re.compile(r"\bTSH\b|thyroid\s+profile", re.I)),
    ("LFT", re.compile(r"\bLFT\b|liver\s+function", re.I)),
    ("KFT", re.compile(r"\bKFT\b|\bRFT\b|kidney\s+function", re.I)),
    ("RBS", re.compile(r"\bRBS\b|random\s+blood\s+sugar", re.I)),
    ("FBS / PPBS", re.compile(r"\b(?:FBS|PPBS)\b", re.I)),
    ("Lipid Profile", re.compile(r"\blipid\s+profile\b", re.I)),
    ("Urine R/M", re.compile(r"\burine\s*(?:r/?m|routine)\b", re.I)),
    ("Chest X-Ray", re.compile(r"\b(?:chest\s*x-?ray|cxr)\b", re.I)),
    ("ECG", re.compile(r"\bECG\b", re.I)),
    ("CRP", re.compile(r"\bCRP\b", re.I)),
    ("Dengue NS1", re.compile(r"\bdengue\s*ns1\b", re.I)),
)


def sanitize_visual_prompt_injection(raw_text: str) -> tuple[str, bool]:
    """Strip OWASP LLM01 visual prompt-injection directives while preserving newlines."""
    cleaned = str(raw_text or "")
    triggered = False
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(cleaned):
            triggered = True
            cleaned = pattern.sub("[redacted-directive]", cleaned)
    lines = [" ".join(ln.split()) for ln in cleaned.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip(), triggered


def _extract_salt_tokens(generic_salt: str, brand_hint: str = "") -> set[str]:
    text = f"{generic_salt} {brand_hint}".lower()
    words = set(re.findall(r"[a-z]{3,}", text))
    return words


def classify_indian_schedule(
    *,
    generic_salt: str,
    matched_brand: str = "",
) -> dict[str, Any]:
    """Classify India Drugs & Cosmetics Rules schedule (OTC, H, H1, X, or UNVERIFIED)."""
    if not generic_salt.strip() and not matched_brand.strip():
        return {
            "schedule_class": "UNVERIFIED",
            "schedule_h1_register_required": False,
            "schedule_x_physical_copy_required": False,
        }
    tokens = _extract_salt_tokens(generic_salt, matched_brand)
    if tokens & _SCHEDULE_X_SALTS:
        return {
            "schedule_class": "X",
            "schedule_h1_register_required": True,
            "schedule_x_physical_copy_required": True,
        }
    if tokens & _SCHEDULE_H1_SALTS:
        return {
            "schedule_class": "H1",
            "schedule_h1_register_required": True,
            "schedule_x_physical_copy_required": False,
        }
    if tokens & _SCHEDULE_H_SALTS:
        return {
            "schedule_class": "H",
            "schedule_h1_register_required": False,
            "schedule_x_physical_copy_required": False,
        }
    if tokens & _OTC_SALTS:
        return {
            "schedule_class": "OTC",
            "schedule_h1_register_required": False,
            "schedule_x_physical_copy_required": False,
        }
    # Default matched prescription brand without OTC-only tokens to Schedule H safety caution
    if matched_brand.strip():
        return {
            "schedule_class": "H",
            "schedule_h1_register_required": False,
            "schedule_x_physical_copy_required": False,
        }
    return {
        "schedule_class": "UNVERIFIED",
        "schedule_h1_register_required": False,
        "schedule_x_physical_copy_required": False,
    }


def detect_ddi_and_duplicate_salts(medicines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Single-pass O(n) duplicate generic salt and major pairwise DDI advisory detector."""
    warnings: list[dict[str, Any]] = []
    salt_rows: dict[str, list[int]] = defaultdict(list)
    row_tokens: list[set[str]] = []

    known_salts = _SCHEDULE_X_SALTS | _SCHEDULE_H1_SALTS | _SCHEDULE_H_SALTS | _OTC_SALTS
    for idx, med in enumerate(medicines, start=1):
        salt_text = str(med.get("generic_salt") or "").strip()
        tokens = _extract_salt_tokens(salt_text) & known_salts
        row_tokens.append(tokens)
        for tok in sorted(tokens):
            salt_rows[tok].append(idx)

    for salt, indices in sorted(salt_rows.items()):
        if len(indices) >= 2:
            warnings.append(
                {
                    "type": "duplicate_salt",
                    "severity": "warning",
                    "rows": indices,
                    "message": (
                        f"Duplicate ingredient advisory: {salt.title()} appears on lines "
                        + ", ".join(str(i) for i in indices)
                        + "."
                    ),
                    "advisory_only": True,
                }
            )

    all_tokens = set().union(*row_tokens) if row_tokens else set()
    nsaid_hits = [i + 1 for i, toks in enumerate(row_tokens) if toks & _NSAID_SALTS]
    if len(nsaid_hits) >= 2:
        warnings.append(
            {
                "type": "duplicate_nsaid_ddi",
                "severity": "warning",
                "rows": nsaid_hits,
                "message": (
                    "Duplicate NSAID advisory across lines "
                    + ", ".join(str(i) for i in nsaid_hits)
                    + " (GI/renal risk)."
                ),
                "advisory_only": True,
            }
        )

    for set_a, set_b, msg in _PAIRWISE_DDI_ADVISORIES:
        if (all_tokens & set_a) and (all_tokens & set_b):
            hit_rows = [
                i + 1
                for i, toks in enumerate(row_tokens)
                if (toks & set_a) or (toks & set_b)
            ]
            warnings.append(
                {
                    "type": "drug_interaction",
                    "severity": "warning",
                    "rows": hit_rows,
                    "message": msg,
                    "advisory_only": True,
                }
            )
    return warnings


def normalize_bilingual_dosage(text: str) -> str:
    """Normalize common English/Hindi/regional OPD schedule phrases deterministically."""
    cues: list[str] = []
    for pat, label in _BILINGUAL_SCHEDULE_MAP:
        if pat.search(text) and label not in cues:
            cues.append(label)
    return ", ".join(cues)


def extract_vitals_and_lab_orders(
    clean_text: str,
    patient_details: dict[str, str],
) -> tuple[dict[str, str], list[str]]:
    """Extract structured OPD vitals and advised lab tests without inventing values."""
    vitals: dict[str, str] = {}
    for key in ("blood_pressure", "pulse", "temperature", "weight"):
        val = str(patient_details.get(key) or "").strip()
        if val:
            vitals[key] = val

    bp_m = re.search(r"\bBP\s*[:\-]?\s*(\d{2,3}\s*/\s*\d{2,3}(?:\s*mm\s*hg)?)", clean_text, re.I)
    if bp_m and "blood_pressure" not in vitals:
        vitals["blood_pressure"] = bp_m.group(1).replace(" ", "")
    spo2_m = re.search(r"\bSpO2\s*[:\-]?\s*(\d{2,3}\s*%)", clean_text, re.I)
    if spo2_m:
        vitals["spo2"] = spo2_m.group(1).replace(" ", "")
    wt_m = re.search(r"\b(?:Wt|Weight)\s*[:\-]?\s*(\d{1,3}(?:\.\d)?\s*kg)", clean_text, re.I)
    if wt_m and "weight" not in vitals:
        vitals["weight"] = wt_m.group(1)

    labs: list[str] = []
    for label, pat in _LAB_ORDER_PATTERNS:
        if pat.search(clean_text) and label not in labs:
            labs.append(label)
    return vitals, labs


def align_medicine_bboxes(
    medicines: list[dict[str, Any]],
    ocr_boxes: list[dict[str, Any]] | None = None,
    *,
    page_width: int = 1000,
    page_height: int = 1000,
) -> list[dict[str, Any]]:
    """Assign normalized [x1, y1, x2, y2] in 0..1000 coordinates for Ink-to-Card spotlighting."""
    w = max(1, int(page_width))
    h = max(1, int(page_height))
    boxes = ocr_boxes or []
    total = max(1, len(medicines))
    out: list[dict[str, Any]] = []

    for idx, med in enumerate(medicines):
        item = dict(med)
        existing = item.get("bbox_norm")
        if (
            isinstance(existing, list)
            and len(existing) == 4
            and all(isinstance(v, (int, float)) for v in existing)
        ):
            out.append(item)
            continue

        raw_low = str(item.get("raw_line") or "").strip().lower()
        best_box: list[int] | None = None
        best_score = 0.0
        for box in boxes:
            coords = box.get("bbox")
            btxt = str(box.get("text") or "").strip().lower()
            if not btxt or not isinstance(coords, (list, tuple)) or len(coords) != 4:
                continue
            score = SequenceMatcher(None, raw_low[:40], btxt[:40], autojunk=False).ratio()
            if score > best_score and score >= 0.45:
                best_score = score
                x1, y1, x2, y2 = (float(c) for c in coords)
                if max(x1, y1, x2, y2) <= 1.5:
                    norm = [int(x1 * 1000), int(y1 * 1000), int(x2 * 1000), int(y2 * 1000)]
                elif max(x2, y2) <= 1000:
                    norm = [int(x1), int(y1), int(x2), int(y2)]
                else:
                    norm = [
                        int(x1 * 1000 / w),
                        int(y1 * 1000 / h),
                        int(x2 * 1000 / w),
                        int(y2 * 1000 / h),
                    ]
                best_box = [max(0, min(1000, v)) for v in norm]

        if best_box is None:
            # Deterministic reading-order band strictly below top 22% header
            band_top = min(860, 260 + int((idx / total) * 560))
            band_bot = min(940, band_top + max(48, int(500 / total)))
            best_box = [70, band_top, 930, band_bot]

        item["bbox_norm"] = best_box
        out.append(item)
    return out


def apply_clinical_safety_enrichment(
    raw_result: dict[str, Any],
    *,
    ocr_boxes: list[dict[str, Any]] | None = None,
    page_width: int = 1000,
    page_height: int = 1000,
) -> dict[str, Any]:
    """Sanitize prompt injections, attach Schedule H/H1/X, DDI, vitals, labs & lock review."""
    enriched = dict(raw_result)
    clean_text, inj_text = sanitize_visual_prompt_injection(str(enriched.get("clean_text") or ""))
    enriched["clean_text"] = clean_text
    prompt_injection_sanitized = inj_text

    meds_in = list(enriched.get("medicines") or [])
    meds_out: list[dict[str, Any]] = []
    for raw_med in meds_in:
        med = dict(raw_med)
        clean_raw_line, line_inj = sanitize_visual_prompt_injection(str(med.get("raw_line") or ""))
        if line_inj:
            prompt_injection_sanitized = True
        med["raw_line"] = clean_raw_line
        med["reviewer_confirmed"] = False  # Hard OWASP LLM01 lock: VLM can never self-confirm
        sched_meta = classify_indian_schedule(
            generic_salt=str(med.get("generic_salt") or ""),
            matched_brand=str(med.get("matched_brand") or ""),
        )
        med.update(sched_meta)
        bilingual_hint = normalize_bilingual_dosage(
            f"{clean_raw_line} {med.get('frequency', '')} {med.get('written_schedule', '')}"
        )
        if bilingual_hint and not med.get("frequency"):
            med["frequency"] = bilingual_hint
        meds_out.append(med)

    meds_with_boxes = align_medicine_bboxes(
        meds_out,
        ocr_boxes=ocr_boxes,
        page_width=page_width,
        page_height=page_height,
    )
    ddi_warnings = detect_ddi_and_duplicate_salts(meds_with_boxes)
    vitals, lab_orders = extract_vitals_and_lab_orders(
        clean_text,
        dict(enriched.get("patient_details") or {}),
    )
    enriched["medicines"] = meds_with_boxes
    enriched["vitals"] = vitals
    enriched["lab_orders"] = lab_orders
    enriched["ddi_warnings"] = ddi_warnings
    enriched["prompt_injection_sanitized"] = prompt_injection_sanitized
    enriched["pharmacist_confirmed"] = False
    enriched["requires_pharmacist_review"] = True
    enriched["audio_unlocked"] = False
    return enriched


def build_schedule_h1_csv(
    *,
    confirmed_medicines: list[dict[str, Any]],
    receipt_sha256: str,
    prescriber_name: str = "",
    patient_masked: str = "REDACTED",
    date_iso: str = "",
) -> str:
    """Build CWE-1236 formula-escaped Schedule H1 / confirmation register CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "Date",
            "Prescriber",
            "Patient_Masked",
            "Drug_Brand",
            "Generic_Salt",
            "Schedule",
            "Dosage_Form",
            "Strength",
            "Duration",
            "Pharmacist_Confirmed",
            "Receipt_SHA256",
        ]
    )
    for med in confirmed_medicines:
        sched = classify_indian_schedule(
            generic_salt=str(med.get("generic_salt") or ""),
            matched_brand=str(med.get("matched_brand") or ""),
        )
        row = [
            date_iso,
            prescriber_name or "On Sheet",
            patient_masked,
            str(med.get("matched_brand") or med.get("raw_line") or ""),
            str(med.get("generic_salt") or ""),
            str(med.get("schedule_class") or sched["schedule_class"]),
            str(med.get("dosage_form") or ""),
            str(med.get("strength") or ""),
            str(med.get("duration") or ""),
            "TRUE",
            receipt_sha256,
        ]
        writer.writerow([_safe_csv_cell(cell) for cell in row])
    return buf.getvalue()


def extract_deidentified_line_crop(
    clean_png_bytes: bytes,
    bbox_norm: list[int],
) -> str | None:
    """Opt-in active learning helper: crops strictly one medicine strip below top-22% PII zone."""
    if len(bbox_norm) != 4:
        return None
    x1, y1, x2, y2 = (max(0, min(1000, int(v))) for v in bbox_norm)
    # Refuse cropping inside top 22% letterhead/patient identity region
    if y1 < 220 or x2 <= x1 or y2 <= y1:
        return None
    with io.BytesIO(clean_png_bytes) as bio, Image.open(bio) as img:
        w, h = img.size
        crop_box = (
            max(0, int(x1 * w / 1000)),
            max(int(0.22 * h), int(y1 * h / 1000)),
            min(w, int(x2 * w / 1000)),
            min(h, int(y2 * h / 1000)),
        )
        if crop_box[2] - crop_box[0] < 16 or crop_box[3] - crop_box[1] < 12:
            return None
        with img.crop(crop_box) as strip, io.BytesIO() as out:
            strip.save(out, format="PNG")
            return base64.b64encode(out.getvalue()).decode("ascii")
