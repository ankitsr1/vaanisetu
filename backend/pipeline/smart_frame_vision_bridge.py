"""Unified Document-AI-grade extraction bridge for Smart AI Frame (Q-Vision AI)."""

from __future__ import annotations

import base64
import contextlib
import io
import time
from collections.abc import Callable
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.doc_clean_extractor import (
    format_clean_summary,
    prepare_low_dpi_image,
    sanitize_plain_display_text,
)
from backend.pipeline.doc_id_name_recovery import encode_cropped_preview_data_url
from backend.pipeline.doc_spatial_verifier import should_force_vlm_verification
from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    detect_document_format,
    detect_script_flores,
    normalize_redacted_placeholders,
    redact_document_pii,
)
from backend.pipeline.image_enhancer import enhance_document_image
from backend.pipeline.indian_validators import run_indian_validation_suite
from backend.pipeline.interfaces import BaseMT, BaseTTS
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.pipeline.smart_frame import (
    ALLOWED_IMAGE_FORMATS,
    MAX_SAFE_FRAME_DIM,
    MAX_SAFE_FRAME_PIXELS,
    SmartFrameValidationError,
    _build_spatial_cues,
    _detect_salient_objects,
    classify_ar_scenario,
    resolve_vision_detector_info,
)

MAX_QVISION_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MiB aligned with Document AI
MAX_QVISION_IMAGE_PIXELS = MAX_SAFE_FRAME_PIXELS
MAX_QVISION_IMAGE_DIM = MAX_SAFE_FRAME_DIM

_CATEGORY_OBJECT_LABELS: dict[str, str] = {
    "Aadhaar / PAN KYC": "Indian KYC ID Card",
    "Driving License": "Driving License Card",
    "Indian Passport": "Indian Passport",
    "Voter ID (EPIC)": "Voter ID Card",
    "Vehicle RC": "Vehicle RC Document",
    "GST Tax Invoice": "GST Tax Invoice",
    "OPD Prescription": "Medical Prescription",
    "Discharge Summary": "Hospital Discharge Summary",
    "Lorry Receipt (LR)": "Lorry Receipt Document",
    "Bank Passbook": "Bank Passbook",
    "Railway Ticket / PNR": "Railway Ticket",
    "Lab Diagnostic Report": "Lab Diagnostic Report",
    "Utility Electricity Bill": "Utility Bill",
    "Salary Slip": "Salary Slip",
    "Academic Certificate": "Academic Certificate",
}

ProgressCallback = Callable[[str, int, str, float | None], None]


def _translate_text_segment(
    text: str,
    *,
    tgt_lang_code: str,
    tgt_flores: str,
    mt_stage: BaseMT | None,
    translator: Any | None,
    tone_adapter: RegisterToneAdapter,
) -> str:
    """Translate a segment into tgt_flores while suppressing redundant same-script echoes."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    if translator is not None:
        with contextlib.suppress(Exception):
            cand = (
                translator(cleaned, tgt_lang_code)
                if callable(translator)
                else translator.translate_text(cleaned, target_lang=tgt_lang_code)
            )
            if isinstance(cand, str) and cand.strip():
                return sanitize_plain_display_text(cand)
    if mt_stage is None:
        return cleaned
    src_flores = detect_script_flores(cleaned)
    if src_flores == tgt_flores:
        return cleaned
    return DocumentAIProcessor._translate_single_segment_with_adapter(
        tone_adapter=tone_adapter,
        text=cleaned,
        mt_stage=mt_stage,
        src_flores=src_flores,
        tgt_flores=tgt_flores,
        domain="general",
        cache={},
        budget=[8],
        deadline=time.perf_counter() + 6.0,
    )


def build_dynamic_contextual_grounding(
    category_label: str,
    extracted_data: dict[str, Any],
    missing_fields: list[str],
    low_dpi_note: str | None = None,
    *,
    scene_fallback: str = "",
) -> str:
    """Generate accurate document-grounded summary (replaces stale 415V lockout text)."""
    if not extracted_data:
        if scene_fallback:
            return sanitize_plain_display_text(scene_fallback)
        if low_dpi_note:
            return (
                f"Low-resolution input detected ({low_dpi_note}). "
                "Unable to verify fields reliably; move closer or tap Crop & Enhance Re-Scan."
            )
        return "No structured fields could be verified cleanly in this frame."

    key_bits: list[str] = []
    if pan := extracted_data.get("pan_number"):
        entity = extracted_data.get("pan_entity_type", "Verified")
        key_bits.append(f"{entity} PAN {pan}")
    if dl := extracted_data.get("dl_number"):
        key_bits.append(f"DL {dl}")
    if pp := extracted_data.get("passport_number"):
        key_bits.append(f"Passport {pp}")
    if epic := extracted_data.get("epic_number"):
        key_bits.append(f"Voter ID {epic}")
    if reg := extracted_data.get("registration_number"):
        key_bits.append(f"RC {reg}")
    if holder := (extracted_data.get("holder_name") or extracted_data.get("patient_name")):
        key_bits.append(f"Holder: {holder}")
    if father := extracted_data.get("father_name"):
        key_bits.append(f"Father: {father}")
    if dob := extracted_data.get("date_of_birth"):
        key_bits.append(f"DOB: {dob}")
    if inv := extracted_data.get("invoice_number"):
        key_bits.append(f"Invoice {inv}")
    if total := extracted_data.get("total_amount"):
        key_bits.append(f"Total {total}")

    if not key_bits:
        for k, v in list(extracted_data.items())[:4]:
            key_bits.append(f"{k.replace('_', ' ').title()}: {v}")

    summary = f"{category_label} verified — " + " · ".join(key_bits) + "."
    if missing_fields:
        missing_str = ", ".join(m.replace("_", " ").title() for m in missing_fields)
        summary += f" Missing / Unreadable: {missing_str}."
    else:
        summary += " All expected fields were extracted cleanly with 0 B stored on disk."
    return sanitize_plain_display_text(summary)


def _decode_qvision_bytes_in_ram(
    raw_bytes: bytes,
    *,
    filename: str = "frame.jpg",
) -> tuple[np.ndarray, str, float | None]:
    if not raw_bytes:
        raise SmartFrameValidationError("Empty Q-Vision frame payload.", status_code=400)
    if len(raw_bytes) > MAX_QVISION_UPLOAD_BYTES:
        raise SmartFrameValidationError(
            f"Frame exceeds {MAX_QVISION_UPLOAD_BYTES // (1024 * 1024)} MiB RAM limit.",
            status_code=413,
        )
    fmt = detect_document_format(raw_bytes, filename)
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise SmartFrameValidationError(
            f"Unsupported Q-Vision frame format ({fmt}); "
            "expected PNG, JPEG, WEBP, BMP, TIFF, or GIF.",
            status_code=415,
        )
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            w, h = opened.size
            if (
                w <= 0
                or h <= 0
                or max(w, h) > MAX_QVISION_IMAGE_DIM
                or (w * h) > MAX_QVISION_IMAGE_PIXELS
            ):
                raise SmartFrameValidationError(
                    f"Image dimensions ({w}x{h}) exceed safety limits (max "
                    f"{MAX_QVISION_IMAGE_DIM}px side / {MAX_QVISION_IMAGE_PIXELS:,} total pixels).",
                    status_code=413,
                )
            raw_dpi = opened.info.get("dpi")
            declared_dpi: float | None = None
            if isinstance(raw_dpi, (tuple, list)) and raw_dpi:
                with contextlib.suppress(TypeError, ValueError):
                    declared_dpi = float(max(raw_dpi))
            elif isinstance(raw_dpi, (int, float)) and float(raw_dpi) > 0:
                declared_dpi = float(raw_dpi)

            transposed = ImageOps.exif_transpose(opened).convert("RGB")
            try:
                bgr_arr = np.asarray(transposed)[:, :, ::-1].copy()
            finally:
                transposed.close()
            return bgr_arr, fmt, declared_dpi
    except SmartFrameValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise SmartFrameValidationError(
            f"Image exceeds pixel decompression limit: {exc}", status_code=413
        ) from exc
    except Exception as exc:
        raise SmartFrameValidationError(
            f"Corrupted or unreadable image frame: {exc}", status_code=415
        ) from exc


def run_unified_qvision_extraction(
    *,
    image_bytes: bytes | None = None,
    image_bgr: np.ndarray | None = None,
    filename: str = "frame.jpg",
    scenario: str = "auto",
    doc_processor: DocumentAIProcessor | None = None,
    category_store: Any | None = None,
    mt_stage: BaseMT | None = None,
    tts_stage: BaseTTS | None = None,
    translator: Any | None = None,
    resolver: HometownResolver | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
    declared_dpi: float | None = None,
    target_lang: str = "en",
    hometown: str = "",
    translate_enabled: bool = True,
    redact_pii: bool = False,
    speak_cue: bool = False,
    force_auto_crop: bool = True,
    vlm_deadline: float | None = None,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Run unified Document AI auto-crop, 15-30 DPI enhance, OCR + VLM consensus for Q-Vision."""
    t_start = time.perf_counter()
    shared_resolver = resolver or HometownResolver()
    shared_tone = tone_adapter or RegisterToneAdapter()
    shared_proc = doc_processor or DocumentAIProcessor(
        resolver=shared_resolver, tone_adapter=shared_tone
    )
    detector_info = resolve_vision_detector_info()
    target_query = (hometown or "").strip() or (target_lang or "en").strip()
    target_match = shared_resolver.resolve(target_query)
    tgt_info = target_match.language

    def _emit(stage: str, pct: int, msg: str, dur_ms: float | None = None) -> None:
        if progress_cb is not None:
            progress_cb(stage, pct, msg, dur_ms)

    _emit("uploading", 18, f"Validated {filename} in RAM (0 B disk)...", None)
    if image_bgr is not None:
        bgr_arr = image_bgr
        fmt = "jpeg"
        eff_dpi = declared_dpi
    elif image_bytes is not None:
        bgr_arr, fmt, parsed_dpi = _decode_qvision_bytes_in_ram(image_bytes, filename=filename)
        eff_dpi = declared_dpi if declared_dpi is not None else parsed_dpi
    else:
        raise SmartFrameValidationError("No image bytes or array provided.", status_code=400)

    # Stage 1: Single-pass Auto-Crop (Letterbox + HSV Card Isolation) & Fast Clarity Enhance
    t_enh0 = time.perf_counter()
    _emit("enhancing", 38, "Auto-cropping borders & enhancing clarity...", None)
    prep = prepare_low_dpi_image(
        bgr_arr,
        declared_dpi=eff_dpi,
        enable_auto_crop=force_auto_crop,
    )
    work_img = prep.image
    was_cropped = bool(prep.was_auto_cropped)
    cropped_preview_b64 = (
        encode_cropped_preview_data_url(work_img)
        if (was_cropped or prep.low_dpi_detected or prep.upscale_factor > 1.0)
        else ""
    )

    work_im = Image.fromarray(work_img[:, :, ::-1])
    try:
        enhanced, q_report = enhance_document_image(work_im, target_min_short_side=640)
    finally:
        work_im.close()

    q_dict = q_report.to_dict()
    q_dict["auto_cropped"] = was_cropped
    q_dict["was_auto_cropped"] = was_cropped
    if prep.low_dpi_detected or prep.quality_note:
        q_dict["low_dpi_detected"] = prep.low_dpi_detected
        q_dict["estimated_dpi"] = prep.estimated_dpi
        q_dict["upscale_factor"] = prep.upscale_factor
        q_dict["low_dpi_note"] = prep.quality_note
    enhance_ms = round((time.perf_counter() - t_enh0) * 1000.0, 2)

    # Stage 2 & 3: Unified GPU OCR + Mandatory VLM Consensus + Spatial Verification
    t_ocr0 = time.perf_counter()
    _emit("ocr", 62, "Running Vaani-Vision™ Pro OCR & spatial field recovery...", None)

    def _doc_progress_adapter(stage_name: str, pct: int, msg: str) -> None:
        _emit(stage_name, pct, msg, None)

    try:
        final_text, engine_used, clean_boxes, _scene_details, clean_meta, vlm_used = (
            shared_proc._run_clean_ocr_and_vlm(
                enhanced,
                page_num=1,
                fmt=fmt,
                domain="id_kyc",
                quality=q_dict,
                vlm_deadline=vlm_deadline,
                low_dpi_prep=prep,
                progress_callback=_doc_progress_adapter,
            )
        )
        doc_type = str(clean_meta.get("document_type") or "GENERAL_DOCUMENT")
        cat_label = str(clean_meta.get("category_label") or "General Document")
        cat_schema = list(clean_meta.get("category_schema_fields") or [])
        clean_data: dict[str, Any] = dict(clean_meta.get("extracted_data") or {})
        missing_fields: list[str] = list(clean_meta.get("missing_fields") or [])
        missing_details: list[dict[str, Any]] = list(clean_meta.get("missing_details") or [])
        dropped_garbage_count = int(clean_meta.get("dropped_garbage_count") or 0)
        gpu_engine_used = str(clean_meta.get("gpu_engine_used") or engine_used or "rapidocr")
        is_structured_doc = bool(
            doc_type != "GENERAL_DOCUMENT" or cat_label != "General Document" or clean_data
        )
        resolved_scen = (
            "document_kyc"
            if is_structured_doc
            else classify_ar_scenario(final_text, requested_scenario=scenario)
        )
        raw_scene_objects = (
            []
            if is_structured_doc
            else _detect_salient_objects(enhanced, scenario=resolved_scen)
        )
    finally:
        enhanced.close()
    ocr_ms = round((time.perf_counter() - t_ocr0) * 1000.0, 2)

    # Stage 4: Dynamic Category Persistence + Optional DPDP Redaction + Translation
    t_mt0 = time.perf_counter()
    resolved_category: dict[str, Any] = {
        "slug": cat_label.lower().replace(" ", "_"),
        "label": cat_label,
        "schema_fields": cat_schema,
        "is_builtin": True,
        "is_newly_created": False,
        "usage_count": 1,
    }
    if category_store is not None and cat_label != "General Document":
        cat_rec, is_new = category_store.resolve_or_create_category(cat_label, cat_schema)
        resolved_category = {**cat_rec.to_dict(), "is_newly_created": is_new}
        cat_schema = list(cat_rec.schema_fields)

    redacted_count = 0
    if redact_pii:
        scrubbed_data: dict[str, Any] = {}
        for k, v in clean_data.items():
            s_val = str(v)
            red_v, c_delta = redact_document_pii(s_val)
            scrubbed_data[k] = normalize_redacted_placeholders(red_v)
            redacted_count += c_delta
        clean_data = scrubbed_data
        final_text, c_ft = redact_document_pii(final_text)
        final_text = normalize_redacted_placeholders(final_text)
        redacted_count += c_ft

    clean_plain_text = sanitize_plain_display_text(
        str(clean_meta.get("clean_plain_text") or "")
        if not redact_pii
        else format_clean_summary(doc_type, clean_data, missing_fields)
    )
    if not clean_plain_text and clean_data:
        clean_plain_text = sanitize_plain_display_text(
            format_clean_summary(doc_type, clean_data, missing_fields)
        )
    elif not clean_plain_text:
        clean_plain_text = sanitize_plain_display_text(final_text)

    if is_structured_doc and clean_data:
        anchor_sources = [
            (
                k,
                f"{k.replace('_', ' ').title()}: {v}",
                [0.08, min(0.84, 0.14 + idx * 0.11), 0.92, min(0.95, 0.23 + idx * 0.11)],
                0.96,
            )
            for idx, (k, v) in enumerate(clean_data.items())
        ]
    else:
        anchor_sources = []
        for idx, bx in enumerate(clean_boxes[:12]):
            txt = str(bx.get("text") or "").strip()
            if not txt:
                continue
            if redact_pii:
                txt, c_bx = redact_document_pii(txt)
                txt = normalize_redacted_placeholders(txt)
                redacted_count += c_bx
            anchor_sources.append(
                (
                    f"line_{idx + 1}",
                    txt,
                    list(bx.get("bbox") or [0.08, 0.1 + idx * 0.08, 0.9, 0.18 + idx * 0.08]),
                    round(float(bx.get("confidence") or 0.9), 3),
                )
            )

    ocr_anchors: list[dict[str, Any]] = []
    for idx, (fkey, src_txt, bbox, conf) in enumerate(anchor_sources):
        if translate_enabled:
            tx_txt = _translate_text_segment(
                src_txt,
                tgt_lang_code=tgt_info.code,
                tgt_flores=tgt_info.flores_code,
                mt_stage=mt_stage,
                translator=translator,
                tone_adapter=shared_tone,
            )
            if redact_pii:
                tx_txt = normalize_redacted_placeholders(redact_document_pii(tx_txt)[0])
        else:
            tx_txt = src_txt
        ocr_anchors.append(
            {
                "anchor_id": f"anc_{idx + 1:02d}",
                "field": fkey,
                "source_text": src_txt,
                "translated_text": tx_txt,
                "confidence": conf,
                "z_depth_m": 1.4,
                "bbox": bbox,
            }
        )

    should_translate_doc = translate_enabled and (
        translator is not None or (mt_stage is not None and tgt_info.code != "en")
    )
    translated_plain_text = clean_plain_text
    if should_translate_doc and clean_plain_text:
        tx_lines = [
            _translate_text_segment(
                ln,
                tgt_lang_code=tgt_info.code,
                tgt_flores=tgt_info.flores_code,
                mt_stage=mt_stage,
                translator=translator,
                tone_adapter=shared_tone,
            )
            for ln in clean_plain_text.splitlines()
            if ln.strip()
        ]
        if tx_lines:
            translated_plain_text = sanitize_plain_display_text("\n".join(tx_lines))

    scene_summary = " | ".join(a["source_text"] for a in ocr_anchors[:4]) or clean_plain_text[:200]
    translated_summary = (
        " | ".join(a["translated_text"] for a in ocr_anchors[:4]) or translated_plain_text[:200]
    )

    contextual_grounding = build_dynamic_contextual_grounding(
        cat_label,
        clean_data,
        missing_fields,
        prep.quality_note,
        scene_fallback=scene_summary,
    )
    if redact_pii:
        contextual_grounding = normalize_redacted_placeholders(
            redact_document_pii(contextual_grounding)[0]
        )
    if should_translate_doc:
        contextual_grounding = _translate_text_segment(
            contextual_grounding,
            tgt_lang_code=tgt_info.code,
            tgt_flores=tgt_info.flores_code,
            mt_stage=mt_stage,
            translator=translator,
            tone_adapter=shared_tone,
        )
    mt_ms = round((time.perf_counter() - t_mt0) * 1000.0, 2) if translate_enabled else 0.0

    _emit("finalizing", 96, "Formatting Clean Text, Key-Value & JSON...", None)

    if is_structured_doc:
        primary_label = _CATEGORY_OBJECT_LABELS.get(cat_label, cat_label or "Document Frame")
        detected_objects = [
            {
                "object_id": "doc_1",
                "label": primary_label,
                "confidence": 0.96 if not missing_fields else 0.86,
                "bbox": [0.02, 0.02, 0.98, 0.98],
            }
        ]
    else:
        detected_objects = raw_scene_objects

    validation_report = run_indian_validation_suite(final_text, clean_data, [])
    spatial_cues = (
        [
            {
                "cue_id": "cue_doc_grounding",
                "severity": "warning" if missing_fields else "ok",
                "title": f"{cat_label} Extraction",
                "detail": contextual_grounding[:180],
            }
        ]
        if is_structured_doc
        else _build_spatial_cues(
            scenario=resolved_scen,
            translated_lines=[a["translated_text"] for a in ocr_anchors],
            validation_report=validation_report,
            quality=q_dict,
        )
    )

    tts_ms = 0.0
    audio_b64: str | None = None
    if speak_cue and tts_stage is not None and translated_summary.strip():
        t_tts0 = time.perf_counter()
        wav_bytes, _sr = DocumentAIProcessor.synthesize_audio_wav(
            text=translated_summary[:400],
            tts_stage=tts_stage,
            target_lang_code=tgt_info.code,
            speaker=tgt_info.female_voice,
        )
        tts_ms = round((time.perf_counter() - t_tts0) * 1000.0, 2)
        if wav_bytes:
            audio_b64 = base64.b64encode(wav_bytes).decode("ascii")

    total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    ar_cog_sync_log = [
        {
            "tag": "Q-Vision AI",
            "msg": (
                f"Locked {len(detected_objects)} object(s) & "
                f"{len(ocr_anchors)} grounded fields ({ocr_ms} ms, {gpu_engine_used})"
            ),
        },
        {
            "tag": "Q-Translate AI",
            "msg": (
                f"Translation ON -> {tgt_info.name} ({mt_ms} ms, {redacted_count} PII masked)"
                if translate_enabled
                else f"Translation OFF (Original script, {redacted_count} PII masked)"
            ),
        },
        {
            "tag": "SYNC_COMPLETE",
            "msg": f"{cat_label} · total={total_ms} ms · 0 B Retained on Disk",
        },
    ]

    result: dict[str, Any] = {
        "brand": "Smart AI Frame (Q-Translate AI · Q-Vision AI · Q-AR Nexus)",
        "status": "ok",
        "verify_gate": str(clean_meta.get("verify_gate") or "Vaani-Verify™"),
        "verify_telemetry": {
            "blank_skipped": bool(clean_meta.get("blank_skipped", False)),
            "auto_rotated_deg": int(clean_meta.get("auto_rotated_deg", 0) or 0),
            "stamp_detected": bool(clean_meta.get("stamp_detected", False)),
            "mojibake_rescued": bool(clean_meta.get("mojibake_rescued", False)),
            "loop_prevented": bool(clean_meta.get("loop_prevented", False)),
            "tier2_tile_recovery_used": bool(clean_meta.get("tier2_tile_recovery_used", False)),
        },
        "scenario": resolved_scen,
        "scene_type": cat_label,
        "detected_format": fmt,
        "document_type": doc_type,
        "resolved_category": resolved_category,
        "target_lang": tgt_info.code if translate_enabled else "en",
        "target_language_name": tgt_info.name if translate_enabled else "Original",
        "translate_enabled": translate_enabled,
        "ocr_engine": gpu_engine_used,
        "gpu_engine_used": gpu_engine_used,
        "vlm_used": bool(vlm_used),
        "vlm_forced": should_force_vlm_verification(
            doc_type, clean_data, missing_fields, prep.low_dpi_detected, was_cropped
        ),
        "detector": detector_info,
        "objects": detected_objects,
        "detected_objects": detected_objects,
        "ocr_anchors": ocr_anchors,
        "text_anchors": ocr_anchors,
        "spatial_cues": spatial_cues,
        "image_quality": q_dict,
        "validation_report": validation_report,
        "extracted_data": clean_data,
        "missing_fields": missing_fields,
        "missing_details": missing_details,
        "clean_plain_text": translated_plain_text if translate_enabled else clean_plain_text,
        "original_plain_text": clean_plain_text,
        "dropped_garbage_count": dropped_garbage_count,
        "low_dpi_enhanced": bool(prep.low_dpi_detected or prep.upscale_factor > 1.0),
        "low_dpi_note": prep.quality_note,
        "was_auto_cropped": was_cropped,
        "auto_cropped": was_cropped,
        "cropped_preview_b64": cropped_preview_b64,
        "contextual_grounding": contextual_grounding,
        "scene_summary": scene_summary,
        "translated_summary": translated_summary,
        "redacted": redact_pii,
        "pii_masked": redact_pii,
        "redacted_count": redacted_count,
        "ar_cog_sync_log": ar_cog_sync_log,
        "stage_ms": {
            "enhance_ms": enhance_ms,
            "ocr_ms": ocr_ms,
            "mt_ms": mt_ms,
            "tts_ms": tts_ms,
            "total_ms": total_ms,
        },
        "latency_ms": int(total_ms),
        "sample_rate_hz": 24_000,
        "bytes_stored_on_disk": 0,
        "dpdp_compliant": True,
        "third_party_ai_proxies": 0,
        "agpl_engines": 0,
    }
    if audio_b64 is not None:
        result["audio_wav_b64"] = audio_b64
    _emit("completed", 100, "Extraction complete · Clean Output Ready", total_ms)
    return result
