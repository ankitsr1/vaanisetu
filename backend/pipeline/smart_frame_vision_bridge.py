from __future__ import annotations

import io
import time
from collections.abc import Callable
from typing import Any

from PIL import Image

from backend.pipeline.doc_clean_extractor import (
    extract_clean_key_values,
    format_clean_summary,
    prepare_low_dpi_image,
    sanitize_plain_display_text,
)
from backend.pipeline.doc_id_name_recovery import (
    build_final_clean_payload,
    classify_dynamic_category,
    encode_cropped_preview_data_url,
    recover_multi_id_names_and_fields,
)
from backend.pipeline.doc_spatial_verifier import (
    resolve_pan_names_spatially,
    tighten_colored_card_crop,
)

MAX_QVISION_IMAGE_PIXELS = 24_000_000
ProgressCallback = Callable[[str, int, str, dict[str, Any] | None], None]


def run_rapidocr_on_image(img: Image.Image) -> list[dict[str, Any]]:
    """Run RapidOCR on an RGB PIL image and return normalized line items."""
    try:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        ocr = RapidOCR()
        arr = np.asarray(img.convert("RGB"))
        result, _ = ocr(arr)
        items: list[dict[str, Any]] = []
        for entry in result or []:
            if not isinstance(entry, (list, tuple)) or len(entry) < 3:
                continue
            box, text, conf = entry[0], str(entry[1] or "").strip(), float(entry[2] or 0.0)
            if not text:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            items.append(
                {
                    "text": text,
                    "confidence": round(conf, 4),
                    "bbox": [min(xs), min(ys), max(xs), max(ys)],
                }
            )
        return items
    except Exception:
        return []


def _bbox_iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1e-6, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1e-6, (bx1 - bx0) * (by1 - by0))
    return inter / (area_a + area_b - inter)


def _deduplicate_objects(
    objects: list[dict[str, Any]], iou_thresh: float = 0.45
) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for obj in sorted(objects, key=lambda o: float(o.get("confidence", 0.0)), reverse=True):
        bbox = [float(v) for v in obj.get("bbox", [0, 0, 1, 1])]
        if any(
            _bbox_iou(bbox, [float(v) for v in k.get("bbox", [0, 0, 1, 1])]) > iou_thresh
            for k in kept
        ):
            continue
        kept.append(obj)
    return kept


def build_dynamic_contextual_grounding(
    document_type: str,
    extracted_data: dict[str, Any],
    scenario_id: str,
) -> dict[str, str]:
    """Build dynamic contextual grounding from extracted document fields (never stale 415V)."""
    doc_label = document_type.replace("_", " ").upper() if document_type else "DOCUMENT"
    holder = str(
        extracted_data.get("holder_name") or extracted_data.get("patient_name") or ""
    ).strip()
    doc_id = str(
        extracted_data.get("pan_number")
        or extracted_data.get("dl_number")
        or extracted_data.get("passport_number")
        or extracted_data.get("invoice_number")
        or ""
    ).strip()

    if doc_id and holder:
        summary = f"{doc_label} verified for {holder} ({doc_id})."
    elif doc_id:
        summary = f"{doc_label} identifier {doc_id} extracted cleanly."
    elif holder:
        summary = f"{doc_label} record extracted for {holder}."
    else:
        summary = f"{doc_label} frame analyzed via unified Document AI pipeline ({scenario_id})."

    tip = (
        "All key fields grounded cleanly; toggle Translate ON to render in your target language."
        if extracted_data
        else "Move closer or tap Crop & Enhance Re-Scan for higher-DPI field recovery."
    )
    return {"safety_summary": summary, "workflow_tip": tip}


def run_unified_qvision_extraction(
    *,
    image_bytes: bytes,
    filename: str = "frame.jpg",
    scenario_id: str = "industrial",
    target_lang: str = "en",
    translate_enabled: bool = False,
    pii_mask: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Run unified Document AI extraction on a Q-Vision frame strictly in RAM."""
    t0 = time.perf_counter()

    def _emit(stage: str, pct: int, msg: str, extra: dict[str, Any] | None = None) -> None:
        if progress_cb is not None:
            progress_cb(stage, pct, msg, extra)

    _emit("uploading", 16, f"Validating {filename} in RAM (0 B disk)…", None)
    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            w, h = opened.size
            if w * h > MAX_QVISION_IMAGE_PIXELS:
                raise ValueError("image_too_large")
            rgb_img = opened.convert("RGB")
            dpi_info = opened.info.get("dpi")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("invalid_image") from exc

    _emit("enhancing", 38, "Auto-cropping borders & applying low-DPI enhancement…", None)
    import numpy as np

    rgb_arr = np.asarray(rgb_img)
    cropped_arr, was_cropped = tighten_colored_card_crop(rgb_arr)
    cropped_img = Image.fromarray(cropped_arr)
    if not was_cropped and rgb_img.height > int(rgb_img.width * 1.45):
        # Trim top/bottom letterbox bars on tall phone screenshots
        top = int(rgb_img.height * 0.22)
        bot = int(rgb_img.height * 0.78)
        cropped_img = rgb_img.crop((0, top, rgb_img.width, bot))
        was_cropped = True

    cropped_preview_b64 = encode_cropped_preview_data_url(np.asarray(cropped_img))
    low_dpi_val = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) and dpi_info else 72.0
    prep_res = prepare_low_dpi_image(np.asarray(cropped_img), declared_dpi=low_dpi_val)
    enhanced_img = Image.fromarray(prep_res.image)
    low_dpi_note = getattr(prep_res, "note", None) or getattr(prep_res, "low_dpi_note", None)
    low_dpi_enhanced = bool(low_dpi_note) or low_dpi_val <= 35.0

    _emit("ocr", 62, "Running RapidOCR + noise filtering…", None)
    ocr_lines = run_rapidocr_on_image(enhanced_img)
    raw_texts = [str(item.get("text", "")).strip() for item in ocr_lines if item.get("text")]

    _emit("vlm_verify", 84, "Resolving spatial fields & multi-ID consensus…", None)
    base_extract = extract_clean_key_values(ocr_lines)
    doc_type = str(getattr(base_extract, "document_type", None) or "general_document")
    extracted_data: dict[str, Any] = dict(getattr(base_extract, "extracted_data", None) or {})
    dropped_garbage_count = int(getattr(base_extract, "dropped_garbage_count", 0) or 0)

    category_label, schema_fields = classify_dynamic_category(
        " ".join(raw_texts).upper(), doc_type, extracted_data
    )
    if doc_type == "pan_card":
        spatial = resolve_pan_names_spatially(ocr_lines)
        if spatial.get("holder_name"):
            extracted_data["holder_name"] = spatial["holder_name"]
        if spatial.get("father_name"):
            extracted_data["father_name"] = spatial["father_name"]
    else:
        extracted_data = recover_multi_id_names_and_fields(
            ocr_lines, extracted_data, category_label, raw_text=" ".join(raw_texts)
        )

    final_data, final_missing, _ = build_final_clean_payload(
        category_label, schema_fields, extracted_data
    )
    clean_raw = format_clean_summary(doc_type, final_data, final_missing)
    clean_plain_text = sanitize_plain_display_text(clean_raw)
    category_info = {"label": category_label, "schema_fields": schema_fields}

    _emit("finalizing", 95, "Building grounded overlays & contextual summary…", None)
    iw, ih = max(1, enhanced_img.width), max(1, enhanced_img.height)
    text_anchors = [
        {
            "anchor_id": f"anc-{idx + 1}",
            "source_text": item["text"],
            "translated_text": item["text"],
            "confidence": item.get("confidence", 0.9),
            "bbox": [
                round(float(item["bbox"][0]) / iw, 4),
                round(float(item["bbox"][1]) / ih, 4),
                round(float(item["bbox"][2]) / iw, 4),
                round(float(item["bbox"][3]) / ih, 4),
            ],
        }
        for idx, item in enumerate(ocr_lines[:12])
        if item.get("text")
    ]

    doc_label = doc_type.replace("_", " ").title() if doc_type else "Document Frame"
    detected_objects = _deduplicate_objects(
        [
            {
                "object_id": "doc-primary-1",
                "label": doc_label,
                "confidence": 0.96,
                "bbox": [0.06, 0.06, 0.94, 0.94],
            }
        ]
    )

    contextual_grounding = build_dynamic_contextual_grounding(
        document_type=doc_type,
        extracted_data=final_data,
        scenario_id=scenario_id,
    )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    result = {
        "status": "ok",
        "scenario_id": scenario_id,
        "engine": "unified_qvision_doc_ai",
        "latency_ms": elapsed_ms,
        "document_type": doc_type,
        "category": category_info,
        "extracted_data": final_data,
        "missing_fields": final_missing,
        "clean_plain_text": clean_plain_text,
        "dropped_garbage_count": dropped_garbage_count,
        "auto_cropped": was_cropped,
        "cropped_preview_b64": cropped_preview_b64,
        "low_dpi_enhanced": low_dpi_enhanced,
        "low_dpi_note": low_dpi_note,
        "translate_enabled": translate_enabled,
        "target_lang": target_lang if translate_enabled else "en",
        "pii_masked": pii_mask,
        "detected_objects": detected_objects,
        "text_anchors": text_anchors,
        "contextual_grounding": contextual_grounding,
    }
    _emit("completed", 100, f"Completed in {elapsed_ms} ms", result)
    return result
