"""VaaniSetu metered third-party OPD API core modules (auth, metering, sanitizer, safety, FHIR)."""

from __future__ import annotations

from backend.opd_api.abdm_fhir_mapper import build_abdm_fhir_r4_bundle
from backend.opd_api.auth_and_metering import (
    OPD_INTENDED_USE_NOTICE,
    OPD_PRICING_TIERS,
    OPD_SCOPES,
    AuthenticatedTenantKey,
    OpdApiMeteringStore,
    OpdAuthError,
    OpdBillingError,
    ReservationResult,
    is_safe_webhook_url,
    sign_webhook_payload,
    verify_webhook_signature,
)
from backend.opd_api.clinical_safety_rules import (
    align_medicine_bboxes,
    apply_clinical_safety_enrichment,
    build_schedule_h1_csv,
    classify_indian_schedule,
    detect_ddi_and_duplicate_salts,
    extract_deidentified_line_crop,
    extract_vitals_and_lab_orders,
    normalize_bilingual_dosage,
    sanitize_visual_prompt_injection,
)
from backend.opd_api.image_sanitizer import (
    MAX_OPD_API_DIM,
    MAX_OPD_API_PIXELS,
    MAX_OPD_API_UPLOAD_BYTES,
    SanitizedUpload,
    SanitizerError,
    sanitize_opd_upload,
)

__all__ = [
    "AuthenticatedTenantKey",
    "MAX_OPD_API_DIM",
    "MAX_OPD_API_PIXELS",
    "MAX_OPD_API_UPLOAD_BYTES",
    "OPD_INTENDED_USE_NOTICE",
    "OPD_PRICING_TIERS",
    "OPD_SCOPES",
    "OpdApiMeteringStore",
    "OpdAuthError",
    "OpdBillingError",
    "ReservationResult",
    "SanitizedUpload",
    "SanitizerError",
    "align_medicine_bboxes",
    "apply_clinical_safety_enrichment",
    "build_abdm_fhir_r4_bundle",
    "build_schedule_h1_csv",
    "classify_indian_schedule",
    "detect_ddi_and_duplicate_salts",
    "extract_deidentified_line_crop",
    "extract_vitals_and_lab_orders",
    "is_safe_webhook_url",
    "normalize_bilingual_dosage",
    "sanitize_opd_upload",
    "sanitize_visual_prompt_injection",
    "sign_webhook_payload",
    "verify_webhook_signature",
]
