"""Full-page OPD extraction with source text and medicine candidates kept intact."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import time
from dataclasses import asdict
from typing import Annotated, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    DocumentValidationError,
    _validate_pil_image_bounds,
    compute_batch_vlm_deadline,
)
from backend.pipeline.indian_medicine_matcher import (
    MatchedPrescriptionMedicine,
    medicine_catalog,
)
from backend.pipeline.opd_handwriting import (
    MAX_MEDICINE_LINES,
    extract_candidate_prescription_lines,
)
from backend.pipeline.opd_handwriting_engine import negative_form
from backend.pipeline.opd_polarity import is_negative_sheet
from backend.pipeline.opd_zero_row_rescue import Reason, StageProfile, profile

_metrics_log = logging.getLogger("uvicorn.error.opd")
if os.getenv("VAANISETU_OPD_TIMINGS") == "1":
    _metrics_log.setLevel(logging.INFO)

SAFETY_NOTICE = "Verify matched medicines with a licensed doctor or pharmacist before dispensing."
PHOTO_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "BMP": "bmp"}
FIELD_NAMES = {
    "patient": "patient_name",
    "patient name": "patient_name",
    "name": "patient_name",
    "age": "age",
    "allergies": "allergies",
    "weight": "weight",
    "blood pressure": "blood_pressure",
    "visit date": "visit_date",
    "date": "visit_date",
    "bp": "blood_pressure",
    "pulse": "pulse",
    "temperature": "temperature",
    "doctor": "doctor_name",
    "doctor name": "doctor_name",
    "clinic": "clinic_name",
    "hospital": "clinic_name",
    "registration": "registration_number",
    "registration no": "registration_number",
    "diagnosis": "diagnosis",
    "follow up": "follow_up_date",
    "review": "follow_up_date",
    "follow up date": "follow_up_date",
}
FIELD_LINE = re.compile(r"^\s*([a-zA-Z .-]{2,35}):\s*(\S.*)$")


class OpdPrescriptionResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    patient_details: dict[str, str]
    doctor_clinic_details: dict[str, str]
    diagnosis: str
    follow_up_date: str
    medicines: list[MatchedPrescriptionMedicine]
    engine_label: Literal["Vaani-Rx™ Vision"] = "Vaani-Rx™ Vision"
    missing_fields_summary: list[str]
    missing_fields: list[str]
    full_page_preserved: Literal[True] = True
    auto_crop_disabled: Literal[True] = True
    bytes_stored_on_disk: Literal[0] = 0
    original_dimensions: tuple[int, int]
    auto_inverted: bool = False
    zero_row_reason: Reason = "ok"
    rescue_pass_triggered: bool = False
    low_dpi_enhanced: bool
    enhanced_preview_b64: (
        Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9+/]+={0,2}$")] | None
    ) = None
    clean_text: str
    patient_voice_summary: str
    clinical_safety_notice: str = SAFETY_NOTICE


class CatalogSearchRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    form: str = Field(default="", max_length=30)


class PrescriptionReviewRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    lines: list[Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\p{Cc}\p{Zl}\p{Zp}]+$",
    )]] = Field(max_length=MAX_MEDICINE_LINES)


class PrescriptionReview(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    medicines: list[MatchedPrescriptionMedicine]
    missing_fields: list[str]
    missing_fields_summary: list[str]
    patient_voice_summary: str


def review_medicine_lines(lines: list[str]) -> PrescriptionReview:
    catalog = medicine_catalog()
    return _summarize([catalog.match_line(line) for line in lines])


def _summarize(medicines: list[MatchedPrescriptionMedicine]) -> PrescriptionReview:
    for row in medicines:
        candidates = [c for c in row.alternatives if c.similarity >= 0.78]
        row.alternatives = candidates
        if row.top_candidate and row.top_candidate.similarity < 0.78:
            row.top_candidate = None
            row.visual_rerank_verified = False
            row.confidence = 0
        if row.match_status == "fuzzy_corrected" and row.confidence < 0.9:
            row.matched_brand = row.generic_salt = ""
            row.match_status = "needs_review"
    missing = [] if medicines else ["medicines"]
    for index, medicine in enumerate(medicines, 1):
        missing.extend(
            f"medicine_{index}_{key}"
            for key in ("matched_brand", "strength", "frequency", "duration")
            if not getattr(medicine, key) and not (key == "frequency" and medicine.written_schedule)
        )
    count = len(medicines)
    exact = sum(med.match_status == "catalog_exact" for med in medicines)
    incomplete = sum(
        not (m.strength and (m.frequency or m.written_schedule) and m.duration) for m in medicines
    )
    grouped = []
    if incomplete:
        noun = "line" if incomplete == 1 else "lines"
        grouped.append(f"Confirm dose, schedule or duration on {incomplete} medicine {noun}.")
    if not medicines:
        grouped.append("No readable medicine lines.")
    summary = (
        f"Review {count} {'line' if count == 1 else 'lines'} against the original sheet. "
        f"Exact catalog matches: {exact}. "
        if count else "No medicine lines could be read. Try a clearer photo or enter the lines. "
    )
    return PrescriptionReview(
        medicines=medicines, missing_fields=missing, missing_fields_summary=grouped,
        patient_voice_summary=summary + SAFETY_NOTICE,
    )


def printed_fields(text: str) -> dict[str, str]:
    """Keep literal OCR readings, including uncertain spelling and date order."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if len(line) > 300:
            continue
        for key, pattern in (
            ("clinic_name", r"^(.+(?:medical\s*cent(?:re|er)|hospital|clinic))$"),
            ("doctor_name", r"^(Dr[.]?\s+[\w][\w .'-]{1,80})$"),
            (
                "patient_name",
                r"^(?:patient\s+)?name\s*[: ]\s*([\w][\w .'-]*?)(?=\s+(?:age|sex|date)\b|$)",
            ),
            ("age", r"\bage\s*[: ]\s*(\d{1,3})\b"),
            (
                "visit_date",
                r"(?:^|\s)date\s*[: ]\s*([0-9O]{1,4}[-/.][0-9O]{1,2}[-/.][0-9O]{2,4})\b",
            ),
        ):
            match = re.search(pattern, line, re.I)
            if match and match[1].strip().casefold() not in {"unknown", "unreadable"}:
                fields.setdefault(key, match[1].strip())
    return fields


def process_opd_prescription(processor: DocumentAIProcessor, data: bytes) -> OpdPrescriptionResult:
    start = time.monotonic()
    try:
        with Image.open(io.BytesIO(data)) as photo:
            _validate_pil_image_bounds(photo)
            extension = PHOTO_FORMATS.get(photo.format or "")
            if not extension or getattr(photo, "is_animated", False):
                raise DocumentValidationError(
                    "Upload one still JPEG, PNG, WebP, GIF or BMP image.", status_code=415
                )
            dimensions = photo.size
            inverted = is_negative_sheet(photo)
            if inverted:
                with ImageOps.exif_transpose(photo) as upright, upright.convert("RGB") as rgb:
                    rgb.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                    with ImageOps.invert(rgb) as positive, io.BytesIO() as output:
                        positive.save(output, "JPEG", quality=94)
                        data, extension = output.getvalue(), "jpg"
    except Image.DecompressionBombError as exc:
        raise DocumentValidationError("Image exceeds the safety limit.", status_code=413) from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise DocumentValidationError(
            "Upload a readable prescription image.", status_code=400
        ) from exc

    stats = StageProfile(preprocess_ms=(time.monotonic() - start) * 1000)
    diagnostic_token = profile.set(stats)
    token = negative_form.set(inverted)
    try:
        analysis = processor.process_document(
            data=data,
            filename=f"prescription.{extension}",
            domain="medical",
            target_lang="en",
            schema_mode="medical_prescription",
            force_auto_crop=False,
            handwritten_opd=True,
            vlm_deadline=min(compute_batch_vlm_deadline(), time.monotonic() + 32.0),
        )
    finally:
        negative_form.reset(token)
        profile.reset(diagnostic_token)
    text = analysis.raw_text[:32_000]
    fields = printed_fields(text)
    for line in text.splitlines():
        line = line.strip().lstrip("# ").strip()
        if not line:
            continue
        field = FIELD_LINE.match(line)
        key = FIELD_NAMES.get(field[1].strip().lower().replace("-", " ")) if field else None
        if field and key:
            value = field[2][:300]
            placeholder = value.strip("[]() -?._").casefold()
            if any(char.isalnum() for char in value) and placeholder not in {
                "illegible",
                "unknown",
                "unreadable",
                "not found",
                "n/a",
            }:
                fields.setdefault(key, value)
    start = time.monotonic()
    specialist_rows = analysis.image_quality.get("opd_medicines")
    if specialist_rows is not None:
        review = _summarize([
            MatchedPrescriptionMedicine.model_validate(row) for row in specialist_rows
        ])
    else:
        review = review_medicine_lines(extract_candidate_prescription_lines(text))
    stats.catalog_ms += (time.monotonic() - start) * 1000
    if not review.medicines and stats.reason == "ok":
        stats.reason = "filtered_all_rows" if text else "blank_or_unreadable"
    metrics = {k: round(v, 2) if isinstance(v, float) else v for k, v in asdict(stats).items()}
    _metrics_log.info(
        "opd_stages %s", json.dumps(dict(metrics, auto_inverted=inverted))
    )
    missing = [
        key
        for key in ("patient_name", "clinic_name", "doctor_name", "diagnosis", "follow_up_date")
        if key not in fields
    ]

    grouped = ["Missing sheet details — " + ", ".join(k.replace("_", " ") for k in missing)]
    return OpdPrescriptionResult(
        patient_details={
            key: fields[key]
            for key in (
                "patient_name",
                "age",
                "visit_date",
                "allergies",
                "weight",
                "blood_pressure",
                "pulse",
                "temperature",
            )
            if key in fields
        },
        doctor_clinic_details={
            key: fields[key]
            for key in ("clinic_name", "doctor_name", "registration_number")
            if key in fields
        },
        diagnosis=fields.get("diagnosis", ""),
        follow_up_date=fields.get("follow_up_date", ""),
        medicines=review.medicines,
        missing_fields=missing + review.missing_fields,
        missing_fields_summary=(grouped if missing else []) + review.missing_fields_summary,
        original_dimensions=dimensions,
        auto_inverted=inverted,
        zero_row_reason=stats.reason,
        rescue_pass_triggered=stats.rescue,
        low_dpi_enhanced=bool(analysis.image_quality.get("low_dpi_detected")),
        enhanced_preview_b64=(
            analysis.page_previews[0]["data_b64"] if analysis.page_previews else None
        ),
        clean_text=(
            "\n".join([text, *[row.raw_line for row in review.medicines]]).strip()
            if stats.reason == "rescued_plain_text" else text
        ),
        patient_voice_summary=review.patient_voice_summary,
    )
