"""Regression tests for VaaniSetu Document AI clean extraction, defaults, and 15-30 DPI."""

from __future__ import annotations

import io
import json

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from backend.api.ws_stream import create_app
from backend.pipeline.doc_clean_extractor import (
    extract_clean_key_values,
    is_garbled_ocr_token,
    normalize_ocr_line,
    prepare_low_dpi_image,
)
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.interfaces import BaseMT
from backend.pipeline.local_rtx_profile import build_mock_runtime


class _SpyTranslateMT(BaseMT):
    """Detects whether translation was invoked when translate=False by default."""

    def __init__(self) -> None:
        self.calls = 0

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        self.calls += 1
        return f"[FORCED_TRANSLATION] {text}"


def _make_pan_card_png(
    *,
    width: int,
    height: int,
    dpi: int,
    pan: str = "GKEPD5429N",
    name: str = "SURUCHI DAS",
    father: str = "NANPI DAS",
    dob: str = "01/02/1960",
) -> bytes:
    """Synthesize a crisp Indian PAN card PNG in RAM at an explicit DPI."""
    # Render large at 1200x760 first then downsample cleanly to test true 15-30 DPI resolution
    base = Image.new("RGB", (1200, 760), color=(236, 245, 252))
    draw = ImageDraw.Draw(base)
    font_lg = ImageFont.load_default(size=42)
    font_md = ImageFont.load_default(size=34)
    draw.rectangle((20, 20, 1180, 740), outline=(20, 36, 75), width=4)
    draw.text((56, 52), "INCOME TAX DEPARTMENT", fill=(20, 36, 75), font=font_lg)
    draw.text((640, 52), "GOVT. OF INDIA", fill=(20, 36, 75), font=font_lg)
    draw.text((56, 132), "Permanent Account Number Card", fill=(35, 65, 115), font=font_md)
    draw.text((56, 220), pan, fill=(10, 15, 25), font=font_lg)
    draw.text((56, 330), name, fill=(10, 15, 25), font=font_lg)
    draw.text((56, 440), father, fill=(10, 15, 25), font=font_md)
    draw.text((56, 550), dob, fill=(10, 15, 25), font=font_md)

    downsampled = base.resize((width, height), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    downsampled.save(buf, format="PNG", dpi=(dpi, dpi))
    downsampled.close()
    base.close()
    return buf.getvalue()


def test_no_default_redaction_and_no_default_translation() -> None:
    """Default /process & /extract calls must NOT redact PII or force translation."""
    pan_txt = (
        b"INCOME TAX DEPARTMENT\n"
        b"GOVT. OF INDIA\n"
        b"Permanent Account Number Card\n"
        b"GKEPD5429N\n"
        b"SURUCHI DAS\n"
        b"NANPI DAS\n"
        b"01/02/1960\n"
    )
    spy_mt = _SpyTranslateMT()
    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=pan_txt,
        filename="pan_individual.txt",
        target_lang="hi",
        mt_stage=spy_mt,
    )
    assert res.redacted_pii is False
    assert res.redacted_count == 0
    assert spy_mt.calls == 0
    assert "[REDACTED_" not in res.raw_text
    assert res.translated_text == res.raw_text
    assert res.extracted_data["pan_number"] == "GKEPD5429N"
    assert res.extracted_data["holder_name"] == "SURUCHI DAS"
    assert res.extracted_data["father_name"] == "NANPI DAS"
    assert res.extracted_data["date_of_birth"] == "01/02/1960"
    assert res.missing_fields == []

    # FastAPI endpoints must share these exact defaults
    app = create_app(runtime=build_mock_runtime())
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "default-test"}
    with TestClient(app) as client:
        proc_resp = client.post(
            "/v1/documents/process",
            files={"file": ("pan.txt", pan_txt, "text/plain")},
            data={"target_lang": "ta"},
            headers=hdrs,
        )
        assert proc_resp.status_code == 200
        pj = proc_resp.json()
        assert pj["redacted_pii"] is False
        assert pj["extracted_data"]["pan_number"] == "GKEPD5429N"
        assert pj["missing_fields"] == []
        assert "[REDACTED_PAN]" not in json.dumps(pj)

        ext_resp = client.post(
            "/v1/documents/extract",
            files={"file": ("pan.txt", pan_txt, "text/plain")},
            headers=hdrs,
        )
        assert ext_resp.status_code == 200
        ej = ext_resp.json()
        assert ej["redacted_pii"] is False
        assert ej["extracted_data"]["pan_number"] == "GKEPD5429N"
        assert ej["extracted_data"]["holder_name"] == "SURUCHI DAS"
        assert ej["missing_fields"] == []

        # Explicit redact_pii=true must remain functional
        red_resp = client.post(
            "/v1/documents/extract",
            files={"file": ("pan.txt", pan_txt, "text/plain")},
            data={"redact_pii": "true"},
            headers=hdrs,
        )
        assert red_resp.status_code == 200
        rj = red_resp.json()
        assert rj["redacted_pii"] is True
        assert "GKEPD5429N" not in json.dumps(rj)
        assert rj["extracted_data"]["pan_number"] == "[REDACTED_PAN]"


def test_zero_garbled_tokens_and_corporate_pan_normalization() -> None:
    """Drop Hindi-misread garbage, phone watermarks, and normalize Indian headers."""
    assert normalize_ocr_line("INCOMETAXDEPARTMENT") == "INCOME TAX DEPARTMENT"
    assert normalize_ocr_line("GOVT.OFINDLA") == "GOVT. OF INDIA"
    assert normalize_ocr_line("COMPANYNAME") == "COMPANY NAME"
    assert normalize_ocr_line("NANPIDAS") == "NANPI DAS"

    assert is_garbled_ocr_token("fAHTOT", 0.57) is True
    assert is_garbled_ocr_token("Brea", 0.60) is True
    assert is_garbled_ocr_token("RHRCPR", 0.52) is True
    assert is_garbled_ocr_token("/e", 0.77) is True
    assert is_garbled_ocr_token("BreR/Signaturo", 0.70) is True
    assert is_garbled_ocr_token("REDMI NOTE 5 PRO", 0.96) is True
    assert is_garbled_ocr_token("Fold", 0.92) is True
    assert is_garbled_ocr_token("AAACA2222G", 0.90) is False

    noisy_ocr_lines = [
        {"text": "fAHTOT", "confidence": 0.57},
        {"text": "Brea", "confidence": 0.60},
        {"text": "RHRCPR", "confidence": 0.52},
        {"text": "/e", "confidence": 0.77},
        {"text": "BreR/Signaturo", "confidence": 0.70},
        {"text": "INCOMETAXDEPARTMENT", "confidence": 0.95},
        {"text": "GOVT.OFINDLA", "confidence": 0.94},
        {"text": "REDMI NOTE 5 PRO", "confidence": 0.98},
        {"text": "Fold", "confidence": 0.95},
        {"text": "COMPANYNAME", "confidence": 0.91},
        {"text": "ACME TECH SOLUTIONS PVT LTD", "confidence": 0.96},
        {"text": "01/01/2018", "confidence": 0.97},
        {"text": "AAACA2222G", "confidence": 0.98},
    ]
    res = extract_clean_key_values(noisy_ocr_lines)
    assert res.document_type == "ID_PAN"
    assert res.dropped_garbage_count >= 5
    assert res.needs_vlm_refinement is True
    assert res.extracted_data["pan_number"] == "AAACA2222G"
    assert res.extracted_data["pan_entity_type"] == "Company"
    assert res.extracted_data["holder_name"] == "ACME TECH SOLUTIONS PVT LTD"
    assert res.extracted_data["date_of_birth"] == "01/01/2018"
    assert "father_name" not in res.missing_fields

    cleaned_blob = "\n".join(ln["text"] for ln in res.clean_lines)
    for bad in ("fAHTOT", "Brea", "RHRCPR", "/e", "BreR/Signaturo", "REDMI NOTE 5 PRO", "Fold"):
        assert bad not in cleaned_blob
    assert "INCOME TAX DEPARTMENT" in cleaned_blob
    assert "GOVT. OF INDIA" in cleaned_blob


def test_missing_information_tracking_without_hallucination() -> None:
    """Missing expected fields must appear in missing_fields rather than being invented."""
    incomplete_pan = [
        {"text": "INCOME TAX DEPARTMENT", "confidence": 0.96},
        {"text": "GOVT. OF INDIA", "confidence": 0.95},
        {"text": "SURUCHI DAS", "confidence": 0.94},
        {"text": "GKEPD5429N", "confidence": 0.98},
    ]
    res = extract_clean_key_values(incomplete_pan)
    assert res.document_type == "ID_PAN"
    assert res.extracted_data["pan_number"] == "GKEPD5429N"
    assert res.extracted_data["holder_name"] == "SURUCHI DAS"
    assert "father_name" in res.missing_fields
    assert "date_of_birth" in res.missing_fields
    assert "father_name" not in res.extracted_data
    assert "date_of_birth" not in res.extracted_data

    # Verify via processor pipeline as well
    proc = DocumentAIProcessor()
    doc_res = proc.process_document(
        data=b"INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nSURUCHI DAS\nGKEPD5429N\n",
        filename="partial_pan.txt",
    )
    assert doc_res.missing_fields == ["father_name", "date_of_birth"]


def test_synthetic_15_and_30_dpi_image_enhancement_and_honest_tiny_stress() -> None:
    """Verify 15-30 DPI adaptive LANCZOS4 super-resolution, VLM fusion & 90px honest fallback."""
    # 1. Direct low-DPI unit validation at 240px (15 DPI) & 300px/360px (30 DPI)
    for width, height, dpi in ((240, 152, 15), (300, 190, 30), (360, 228, 30)):
        png_bytes = _make_pan_card_png(width=width, height=height, dpi=dpi)
        with Image.open(io.BytesIO(png_bytes)) as im:
            bgr = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)
        prep = prepare_low_dpi_image(bgr, declared_dpi=float(dpi))
        assert prep.low_dpi_detected is True
        assert prep.upscale_factor >= 2.0
        assert prep.force_vlm_fusion is True
        assert prep.image.shape[1] >= 1000
        assert f"{dpi} DPI" in str(prep.quality_note)

    # 2. End-to-end 15 DPI & 30 DPI FastAPI pipeline (with mock GLM-OCR VLM verifying escalation)
    vlm_calls: list[tuple[int, int]] = []

    def _mock_glm_ocr(img: Image.Image, cat: str) -> dict[str, object]:
        vlm_calls.append(img.size)
        assert max(img.size) >= 1000  # upscaled BEFORE VLM sees it
        if img.width < 1000 and img.height < 1000:
            raise AssertionError(f"Expected upscaled image for {cat}, got {img.size}")
        return {
            "engine_used": "glm_ocr_http",
            "text": (
                "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nGKEPD5429N\n"
                "SURUCHI DAS\nNANPI DAS\n01/02/1960"
            ),
            "vlm_fields": {
                "pan_number": "GKEPD5429N",
                "holder_name": "SURUCHI DAS",
                "father_name": "NANPI DAS",
                "date_of_birth": "01/02/1960",
            },
        }

    proc = DocumentAIProcessor(vlm_caller=_mock_glm_ocr)
    png_30dpi = _make_pan_card_png(width=300, height=190, dpi=30)
    res_30 = proc.process_document(data=png_30dpi, filename="pan_30dpi.png")
    assert res_30.bytes_stored_on_disk == 0
    assert res_30.image_quality["low_dpi_detected"] is True
    assert float(res_30.image_quality["upscale_factor"]) >= 2.0
    assert "30 DPI" in str(res_30.low_dpi_note)
    assert res_30.extracted_data["pan_number"] == "GKEPD5429N"
    assert res_30.extracted_data["holder_name"] == "SURUCHI DAS"
    assert res_30.missing_fields == []
    assert "glm_ocr" in res_30.gpu_engine_used
    assert len(vlm_calls) == 1

    # Also test HTTP endpoint with VAANISETU_VLM_MODE=off (CPU RapidOCR fallback on crisp 15 DPI)
    png_15dpi = _make_pan_card_png(width=240, height=152, dpi=15)
    app = create_app(runtime=build_mock_runtime())
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "dpi-http-test"}
    with TestClient(app) as client:
        resp = client.post(
            "/v1/documents/extract",
            files={"file": ("pan_15dpi.png", png_15dpi, "image/png")},
            headers=hdrs,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["bytes_stored_on_disk"] == 0
        assert body["image_quality"]["low_dpi_detected"] is True
        assert float(body["image_quality"]["upscale_factor"]) >= 2.0
        assert "15 DPI" in str(body["low_dpi_note"])
        assert "fAHTOT" not in json.dumps(body)

    # 3. Extreme 90px sub-pixel stress test: zero fabricated values or gibberish!
    tiny_png = _make_pan_card_png(width=90, height=56, dpi=15)
    tiny_proc = DocumentAIProcessor(
        ocr_fn=lambda _im: ("fAHTOT\n/e\nRHRCPR\n", "rapidocr_onnx"),
    )
    tiny_res = tiny_proc.process_document(data=tiny_png, filename="tiny_90px_pan.png")
    assert tiny_res.image_quality["low_dpi_detected"] is True
    assert float(tiny_res.image_quality["upscale_factor"]) >= 4.0
    assert "Extremely low resolution" in str(tiny_res.low_dpi_note)
    assert tiny_res.dropped_garbage_count >= 3
    assert len(tiny_res.missing_fields) >= 4
    assert "pan_number" not in tiny_res.extracted_data
    for bad in ("fAHTOT", "/e", "RHRCPR"):
        assert bad not in tiny_res.raw_text
        assert bad not in json.dumps(tiny_res.extracted_data)
