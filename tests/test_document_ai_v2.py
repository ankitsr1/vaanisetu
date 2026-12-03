"""Phase 14 tests for 4-stage blur restoration, Office Stage-0, ID checksums & VLM routing."""

from __future__ import annotations

import io

import docx
import openpyxl
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from pptx import Presentation

from backend.api.ws_stream import create_app
from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    DocumentValidationError,
    classify_document_category,
    detect_document_format,
)
from backend.pipeline.image_enhancer import enhance_document_image
from backend.pipeline.indian_validators import (
    compute_gstin_check_char,
    compute_verhoeff_check_digit,
    is_valid_gstin,
    is_valid_pan,
    is_valid_verhoeff_id,
    run_indian_validation_suite,
)
from backend.pipeline.interfaces import BaseMT
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.visual_retriever import EnterpriseVisualRetriever


class _StubIndicMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        return f"[TX] {text}"


def _make_blurred_text_image() -> Image.Image:
    im = Image.new("RGB", (640, 220), color=(248, 248, 248))
    draw = ImageDraw.Draw(im)
    draw.rectangle([24, 24, 616, 196], outline=(20, 20, 20), width=4)
    draw.text((48, 60), "TAX INVOICE GSTIN 27ABCDE1234F1Z5", fill=(10, 10, 10))
    draw.text((48, 110), "PAN ABCDE1234F Total INR 11800", fill=(15, 15, 15))
    return im.filter(ImageFilter.GaussianBlur(radius=3.5))


def test_blur_detection_and_adaptive_enhancement() -> None:
    blurred = _make_blurred_text_image()
    enhanced, report = enhance_document_image(blurred)
    assert report.blur_detected is True
    assert report.low_dpi_detected is True
    assert report.auto_enhanced is True
    assert "upscale_300dpi" in report.enhancements_applied
    assert "unsharp_mask" in report.enhancements_applied
    assert "clahe_glare_fix" in report.enhancements_applied
    assert max(enhanced.size) >= 1200
    assert enhanced.width > blurred.width

    blank = Image.new("RGB", (400, 400), color=(140, 140, 140))
    _, blank_report = enhance_document_image(blank)
    assert blank_report.needs_retake_warning is True


def test_indian_verhoeff_pan_gstin_and_invoice_math_validators() -> None:
    base11 = "23456789012"
    check = compute_verhoeff_check_digit(base11)
    valid_id = f"{base11}{check}"
    assert is_valid_verhoeff_id(valid_id) is True

    # Single-digit mutation and transposition fail Verhoeff check strictly
    bad_digit = f"{base11}{int(check) ^ 1 if int(check) < 9 else 0}"
    assert is_valid_verhoeff_id(bad_digit) is False
    swapped = valid_id[:3] + valid_id[4] + valid_id[3] + valid_id[5:]
    assert is_valid_verhoeff_id(swapped) is False

    assert is_valid_pan("ABCDE1234F") is False  # 'D' is not valid 4th holder code
    assert is_valid_pan("ABCPH1234F") is True
    assert is_valid_pan("BADPAN123") is False

    prefix14 = "27AABCP1234C1Z"
    gstin = f"{prefix14}{compute_gstin_check_char(prefix14)}"
    assert is_valid_gstin(gstin) is True
    assert is_valid_gstin(f"{prefix14}{'A' if gstin[-1] != 'A' else 'B'}") is False

    sample_text = (
        f"PAN: ABCPH1234F\nGSTIN: {gstin}\nAadhaar: {valid_id[:4]} {valid_id[4:8]} {valid_id[8:]}\n"
        "Taxable Value: INR 10,000.00\nCGST: 900.00\nSGST: 900.00\nGrand Total: INR 11,800.00\n"
    )
    suite = run_indian_validation_suite(sample_text, {}, [])
    assert suite["needs_human_review"] is False
    assert suite["checks_passed"] == 4
    # Must never leak raw Aadhaar or PAN digits in validation detail messages
    serialized = str(suite)
    assert valid_id[:8] not in serialized
    assert "ABCPH1234F" not in serialized


def test_stage0_office_docx_xlsx_pptx_and_safe_html_extraction() -> None:
    # 1. DOCX in RAM
    doc = docx.Document()
    doc.add_heading("Hospital Discharge Summary", level=1)
    doc.add_paragraph("Patient Phone: +91-9876501234")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Medicine"
    tbl.cell(0, 1).text = "Dose"
    tbl.cell(1, 0).text = "Azithromycin"
    tbl.cell(1, 1).text = "1-0-0"
    docx_buf = io.BytesIO()
    doc.save(docx_buf)

    proc = DocumentAIProcessor()
    res_docx = proc.process_document(
        data=docx_buf.getvalue(),
        filename="discharge.docx",
        target_lang="hi",
        mt_stage=_StubIndicMT(),
    )
    assert res_docx.detected_format == "docx"
    assert res_docx.ocr_engine == "python_docx_native"
    assert res_docx.doc_category == "DIGITAL_DOC"
    assert len(res_docx.tables) == 1
    assert "Azithromycin" in res_docx.csv
    assert "9876501234" not in res_docx.raw_text

    # 2. XLSX in RAM
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Freight"
    ws.append(["SKU", "Taxable INR"])
    ws.append(["Motor 5HP", 24000])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    res_xlsx = proc.process_document(
        data=xlsx_buf.getvalue(), filename="rates.xlsx", translate=False
    )
    assert res_xlsx.ocr_engine == "openpyxl_native"
    assert "Motor 5HP" in res_xlsx.csv

    # 3. PPTX in RAM
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Railway Diversion"
    slide.placeholders[1].text = "Train 12004 shifted to Platform 5"
    pptx_buf = io.BytesIO()
    prs.save(pptx_buf)
    res_pptx = proc.process_document(
        data=pptx_buf.getvalue(), filename="briefing.pptx", translate=False
    )
    assert res_pptx.ocr_engine == "python_pptx_native"
    assert "Railway Diversion" in res_pptx.raw_text

    # 4. Safe HTML strips <script> before layout
    raw_html = (
        b"<html><head><script>alert(9)</script></head>"
        b"<body><h1>Notice</h1><p>Open Counter 3</p></body></html>"
    )
    res_html = proc.process_document(data=raw_html, filename="notice.html", translate=False)
    assert "alert(9)" not in res_html.raw_text
    assert "Open Counter 3" in res_html.markdown

    # 5. Raw PK archive spoofing .zip/.pdf blocked with 415
    try:
        detect_document_format(b"PK\x03\x04\x14\x00\x00\x00fake", "malicious.zip")
        raise AssertionError("Expected raw ZIP upload rejection")
    except DocumentValidationError as exc:
        assert exc.status_code == 415


def test_stage1_classifier_and_stage2_vlm_picture_routing_with_pii_masking() -> None:
    assert (
        classify_document_category("INCOME TAX DEPARTMENT\nPAN: ABCPH1234F", fmt="png")
        == "ID_PAN"
    )
    assert classify_document_category("TAX INVOICE GSTIN 27...", fmt="png") == "GST_INVOICE"

    blurred = _make_blurred_text_image()
    buf = io.BytesIO()
    blurred.save(buf, format="PNG")

    def _mock_vlm(img: Image.Image, cat: str) -> dict[str, object]:
        assert img.width > 0
        assert cat == "GENERAL_PICTURE"
        return {
            "engine_used": "glm_ocr_mock",
            "text": "DOLO 650 Paracetamol IP\nBatch DL-4082\nHelpline +91-9810011223",
            "scene_details": {
                "mode": "general_picture",
                "scene_summary": "Medicine blister strip Dolo 650; call +91-9810011223 if allergic",
                "labels_and_brands": ["DOLO 650"],
                "actionable_details": "1 tablet SOS for fever",
            },
        }

    proc = DocumentAIProcessor(vlm_caller=_mock_vlm)
    res = proc.process_document(
        data=buf.getvalue(),
        filename="blister.png",
        target_lang="hi",
        domain="picture",
        redact_pii=True,
        translate=True,
        mt_stage=_StubIndicMT(),
    )
    assert res.doc_category == "GENERAL_PICTURE"
    assert res.ocr_engine == "glm_ocr_mock"
    assert res.image_quality["blur_detected"] is True
    assert res.image_quality["auto_enhanced"] is True
    assert "9810011223" not in str(res.scene_details)
    assert "[REDACTED_PHONE]" in str(res.scene_details)
    assert res.bytes_stored_on_disk == 0

    retriever = EnterpriseVisualRetriever()
    assert retriever.is_ready() is False


def test_fastapi_endpoints_expose_v2_capabilities_and_blurred_image_route() -> None:
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)

    caps = client.get("/v1/documents/capabilities")
    assert caps.status_code == 200
    body = caps.json()
    for ext in ("docx", "xlsx", "pptx", "html"):
        assert ext in body["supported_formats"]
    assert "indian_id_gst_tax_checksums" in body["features"]

    buf = io.BytesIO()
    _make_blurred_text_image().save(buf, format="PNG")
    resp = client.post(
        "/v1/documents/process",
        files={"file": ("blur_scan.png", buf.getvalue(), "image/png")},
        data={"target_lang": "ta", "domain": "picture"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert resp.status_code == 200
    parsed = resp.json()
    assert parsed["image_quality"]["blur_detected"] is True
    assert parsed["doc_category"] == "GENERAL_PICTURE"
    assert parsed["bytes_stored_on_disk"] == 0
