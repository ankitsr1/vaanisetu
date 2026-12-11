"""Full-page OPD extraction with source text and medicine candidates kept intact."""

from __future__ import annotations

import io
import re
from functools import lru_cache
from typing import Annotated, Literal

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    DocumentValidationError,
    _validate_pil_image_bounds,
    compute_batch_vlm_deadline,
)
from backend.pipeline.indian_medicine_matcher import (
    IndianMedicineCatalog,
    MatchedPrescriptionMedicine,
)
from backend.pipeline.opd_handwriting import extract_candidate_prescription_lines

SAFETY_NOTICE = "Verify matched medicines with a licensed doctor or pharmacist before dispensing."
PHOTO_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
FIELD_NAMES = {
    "patient": "patient_name",
    "patient name": "patient_name",
    "name": "patient_name",
    "age": "age",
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
    missing_fields: list[str]
    full_page_preserved: Literal[True] = True
    auto_crop_disabled: Literal[True] = True
    bytes_stored_on_disk: Literal[0] = 0
    original_dimensions: tuple[int, int]
    low_dpi_enhanced: bool
    enhanced_preview_b64: (
        Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9+/]+={0,2}$")] | None
    ) = None
    clean_text: str
    patient_voice_summary: str
    clinical_safety_notice: str = SAFETY_NOTICE


@lru_cache(maxsize=1)
def _catalog() -> IndianMedicineCatalog:
    return IndianMedicineCatalog()


def process_opd_prescription(processor: DocumentAIProcessor, data: bytes) -> OpdPrescriptionResult:
    try:
        with Image.open(io.BytesIO(data)) as photo:
            _validate_pil_image_bounds(photo)
            extension = PHOTO_FORMATS.get(photo.format or "")
            if not extension or getattr(photo, "n_frames", 1) != 1:
                raise DocumentValidationError(
                    "Upload one still JPEG, PNG, or WebP image.", status_code=415
                )
            dimensions = photo.size
    except Image.DecompressionBombError as exc:
        raise DocumentValidationError("Image exceeds the safety limit.", status_code=413) from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise DocumentValidationError(
            "Upload a readable prescription image.", status_code=400
        ) from exc

    analysis = processor.process_document(
        data=data,
        filename=f"prescription.{extension}",
        domain="medical",
        target_lang="en",
        schema_mode="medical_prescription",
        force_auto_crop=False,
        handwritten_opd=True,
        vlm_deadline=compute_batch_vlm_deadline(),
    )
    text = analysis.raw_text[:32_000]
    fields: dict[str, str] = {}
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
    medicine_lines = extract_candidate_prescription_lines(text)
    catalog = _catalog()
    medicines = [catalog.match_line(line) for line in medicine_lines]
    missing = [
        key
        for key in ("patient_name", "clinic_name", "doctor_name", "diagnosis", "follow_up_date")
        if key not in fields
    ]
    if not medicines:
        missing.append("medicines")
    for index, medicine in enumerate(medicines, 1):
        missing.extend(
            f"medicine_{index}_{key}"
            for key in ("matched_brand", "strength", "frequency", "duration")
            if not getattr(medicine, key)
        )

    return OpdPrescriptionResult(
        patient_details={
            key: fields[key]
            for key in ("patient_name", "age", "blood_pressure", "pulse", "temperature")
            if key in fields
        },
        doctor_clinic_details={
            key: fields[key]
            for key in ("clinic_name", "doctor_name", "registration_number")
            if key in fields
        },
        diagnosis=fields.get("diagnosis", ""),
        follow_up_date=fields.get("follow_up_date", ""),
        medicines=medicines,
        missing_fields=missing,
        original_dimensions=dimensions,
        low_dpi_enhanced=bool(analysis.image_quality.get("low_dpi_detected")),
        enhanced_preview_b64=(
            analysis.page_previews[0]["data_b64"] if analysis.page_previews else None
        ),
        clean_text=text,
        patient_voice_summary=(
            f"The prescription scan found {len(medicines)} possible medicine entries. "
            f"{SAFETY_NOTICE} Ask them to confirm the dose, schedule and duration "
            "from the original sheet."
        ),
    )
