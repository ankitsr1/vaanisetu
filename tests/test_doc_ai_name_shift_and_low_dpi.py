"""Regression suite for INne/SURLICHI name-shift bug, HSV card crop & 15-30 DPI matrix."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.document_ai import create_document_ai_router
from backend.pipeline.doc_clean_extractor import (
    auto_crop_document_card,
    extract_clean_key_values,
    prepare_low_dpi_image,
)
from backend.pipeline.doc_spatial_verifier import (
    is_valid_person_name,
    reconcile_ocr_and_vlm_names,
    resolve_pan_names_spatially,
    should_force_vlm_verification,
    tighten_colored_card_crop,
)
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.storage.category_store import DocumentCategoryStore


def test_rejects_inne_artifact_and_prevents_holder_father_name_shift() -> None:
    """Reproduces exact live screenshot bug on 1000533904.jpg (INne -> holder, SURLICHI -> dad)."""
    assert is_valid_person_name("INne") is False
    assert is_valid_person_name("fAHTOT") is False
    assert is_valid_person_name("SURUCHI DAS") is True
    assert is_valid_person_name("NANPI DAS") is True

    rapidocr_lines = [
        {"text": "INCOME TAX DEPARTMENT", "confidence": 0.98, "bbox": [0.12, 0.14, 0.48, 0.21]},
        {"text": "GOVT. OF INDIA", "confidence": 0.97, "bbox": [0.58, 0.14, 0.86, 0.21]},
        {"text": "GKEPD5429N", "confidence": 0.99, "bbox": [0.32, 0.34, 0.56, 0.40]},
        {"text": "INne", "confidence": 0.78, "bbox": [0.09, 0.47, 0.22, 0.52]},
        {"text": "SURLICHI DAS", "confidence": 0.91, "bbox": [0.09, 0.53, 0.34, 0.58]},
        {"text": "Father's Name", "confidence": 0.85, "bbox": [0.09, 0.61, 0.38, 0.65]},
        {"text": "NANPI DAS", "confidence": 0.89, "bbox": [0.09, 0.67, 0.29, 0.72]},
        {"text": "01/02/1960", "confidence": 0.97, "bbox": [0.09, 0.81, 0.26, 0.86]},
    ]

    spatial = resolve_pan_names_spatially(rapidocr_lines, pan_entity_type="Individual")
    assert spatial["holder_name"] == "SURLICHI DAS"
    assert spatial["father_name"] == "NANPI DAS"

    # Reconciling with glm-ocr:q8_0 fixes LI->U glyph confusion cleanly!
    vlm_verified = {"holder_name": "SURUCHI DAS", "father_name": "NANPI DAS"}
    final = reconcile_ocr_and_vlm_names(spatial, vlm_verified)
    assert final["holder_name"] == "SURUCHI DAS"
    assert final["father_name"] == "NANPI DAS"

    # Always force VLM cross-verification on ID cards so RapidOCR alone never ships misspellings
    assert should_force_vlm_verification("ID_PAN", final, [], False, True) is True


def test_processor_dual_engine_consensus_repairs_surichi_and_drops_inne() -> None:
    """End-to-end processor test confirming RapidOCR + VLM consensus eliminates INne/SURLICHI."""
    card = np.full((360, 560, 3), (210, 175, 110), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(card[:, :, ::-1]).save(buf, format="PNG")

    def _broken_rapidocr(_img: Image.Image) -> tuple[str, str]:
        return (
            "INCOME TAX DEPARTMENT\n"
            "GOVT. OF INDIA\n"
            "GKEPD5429N\n"
            "INne\n"
            "SURLICHI DAS\n"
            "Father's Name\n"
            "NANPI DAS\n"
            "01/02/1960",
            "rapidocr_onnx",
        )

    vlm_calls: list[str] = []

    def _mock_glm_vlm(_img: Image.Image, cat: str) -> dict[str, Any]:
        vlm_calls.append(cat)
        return {
            "text": (
                "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nGKEPD5429N\n"
                "SURUCHI DAS\nFather's Name\nNANPI DAS\n01/02/1960"
            ),
            "engine_used": "glm_ocr_http",
            "vlm_fields": {
                "document_type": "e-PAN Card",
                "pan_number": "GKEPD5429N",
                "holder_name": "SURUCHI DAS",
                "father_name": "NANPI DAS",
                "date_of_birth": "01/02/1960",
            },
        }

    proc = DocumentAIProcessor(ocr_fn=_broken_rapidocr)
    proc._vlm_caller = _mock_glm_vlm
    res = proc.process_document(data=buf.getvalue(), filename="1000533904.png")

    assert len(vlm_calls) >= 1
    assert res.extracted_data["pan_number"] == "GKEPD5429N"
    assert res.extracted_data["holder_name"] == "SURUCHI DAS"
    assert res.extracted_data["father_name"] == "NANPI DAS"
    assert "INne" not in res.clean_plain_text
    assert "SURLICHI" not in res.clean_plain_text


def test_hsv_colored_card_crop_removes_cloth_margin_and_redmi_watermark() -> None:
    """Blue PAN card embedded on white cloth + bottom REDMI NOTE 5 PRO bar gets tightly cropped."""
    canvas = np.full((1240, 1240, 3), (220, 222, 224), dtype=np.uint8)
    canvas[320:820, 220:1020] = (210, 170, 95)
    cv2.putText(canvas, "GKEPD5429N", (350, 520), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (20, 20, 20), 3)
    canvas[1150:1240, :] = (25, 25, 25)
    cv2.putText(
        canvas, "REDMI NOTE 5 PRO", (30, 1210), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (200, 200, 200), 2
    )

    cropped, did_crop = tighten_colored_card_crop(canvas)
    assert did_crop is True
    assert cropped.shape[0] < 700
    assert cropped.shape[1] < 950

    # auto_crop_document_card delegates to HSV isolation seamlessly too
    auto_res = auto_crop_document_card(canvas)
    assert auto_res.was_cropped is True
    assert auto_res.image.shape[0] < 700


def test_category_store_never_persists_general_document_and_prunes_legacy(tmp_path: Path) -> None:
    """Fallback General Document never clutters dynamic pills, while real categories persist."""
    db_file = tmp_path / "cats.db"
    s1 = DocumentCategoryStore(db_file)
    # Simulate legacy general_document row existing before upgrade
    with s1._lock:
        conn = s1._get_conn()
        conn.execute(
            """
            INSERT INTO document_categories
                (slug, label, schema_fields_json, is_builtin, usage_count, created_at)
            VALUES ('general_document', 'General Document', '["title"]', 0, 3, 1.0)
            """
        )
        conn.commit()
    s1.close()

    # Re-opening prunes legacy general_document row automatically
    s2 = DocumentCategoryStore(db_file)
    labels_on_boot = [c["label"] for c in s2.list_categories()]
    assert "General Document" not in labels_on_boot
    assert len(labels_on_boot) == 12

    rec, is_new = s2.resolve_or_create_category("General Document", ["title", "date"])
    assert rec.label == "General Document"
    assert is_new is False
    assert "General Document" not in [c["label"] for c in s2.list_categories()]

    # Genuine unseen categories still persist normally
    dl_rec, dl_new = s2.resolve_or_create_category(
        "Driving License", ["document_type", "dl_number"]
    )
    assert dl_rec.label == "Driving License"
    assert dl_new is True
    assert "Driving License" in [c["label"] for c in s2.list_categories()]
    s2.close()


@pytest.mark.parametrize(
    ("dpi", "w", "h"),
    [(15.0, 210, 132), (20.0, 250, 158), (30.0, 320, 202)],
)
def test_low_dpi_15_to_30_pipeline_input_vs_output_and_missing(dpi: float, w: int, h: int) -> None:
    card = np.full((h, w, 3), (215, 185, 120), dtype=np.uint8)
    prep = prepare_low_dpi_image(card, declared_dpi=dpi, enable_auto_crop=False)
    assert prep.low_dpi_detected is True
    assert prep.force_vlm_fusion is True
    assert prep.upscale_factor >= 2.0

    # Verify missing father_name is explicitly surfaced when unreadable (never filled with garbage)
    res = extract_clean_key_values(
        [
            {"text": "INCOME TAX DEPARTMENT", "confidence": 0.96},
            {"text": "GKEPD5429N", "confidence": 0.95},
            {"text": "INne", "confidence": 0.78},
            {"text": "SURUCHI DAS", "confidence": 0.92},
            {"text": "01/02/1960", "confidence": 0.94},
        ]
    )
    assert res.extracted_data.get("pan_number") == "GKEPD5429N"
    assert "INne" not in str(res.extracted_data)
    assert "father_name" in res.missing_fields


def test_sse_process_stream_emits_granular_progress_stages(tmp_path: Path) -> None:
    """Verify /v1/documents/process-stream emits stage SSE events cleanly across full lifecycle."""
    cat_store = DocumentCategoryStore(tmp_path / "sse_cats.db")
    img = np.full((300, 480, 3), (235, 226, 205), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG")

    def _mock_ocr(_im: Image.Image) -> tuple[str, str]:
        return (
            "INCOME TAX DEPARTMENT\nGKEPD5429N\nSURUCHI DAS\nNANPI DAS\n01/02/1960",
            "rapidocr_onnx",
        )

    proc = DocumentAIProcessor(ocr_fn=_mock_ocr)
    app = FastAPI()
    app.include_router(
        create_document_ai_router(
            runtime_getter=build_mock_runtime,
            processor=proc,
            category_store=cat_store,
        )
    )
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "sse-stage-test"}
    with (
        TestClient(app) as client,
        client.stream(
            "POST",
            "/v1/documents/process-stream",
            files={"file": ("pan_scan.png", buf.getvalue(), "image/png")},
            headers=hdrs,
        ) as resp,
    ):
        assert resp.status_code == 200
        body = "".join(chunk for chunk in resp.iter_text())

    assert "event: stage" in body
    assert '"stage": "uploading"' in body
    assert '"stage": "enhancing"' in body
    assert '"stage": "ocr"' in body
    assert '"stage": "finalizing"' in body
    assert "event: complete" in body
    cat_store.close()
