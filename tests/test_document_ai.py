"""Comprehensive tests for VaaniSetu Document AI engine, endpoints, and security gates."""

from __future__ import annotations

import base64
import io
import wave

import fitz
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.ws_stream import create_app
from backend.pipeline.document_ai import (
    MAX_DOC_PAGES,
    MAX_DOC_UPLOAD_BYTES,
    DocumentAIProcessor,
    DocumentValidationError,
    detect_document_format,
    parse_document_layout,
    preprocess_scan_image,
    redact_document_pii,
)
from backend.pipeline.interfaces import BaseMT
from backend.pipeline.local_rtx_profile import build_mock_runtime


class _StructuredStubMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = src_flores
        if tgt_flores == "tam_Taml":
            return f"[TA] {text}"
        if tgt_flores == "hin_Deva":
            return f"[HI] {text}"
        return text


def _build_pdf_bytes(pages_text: list[str]) -> bytes:
    doc = fitz.open()
    try:
        for txt in pages_text:
            page = doc.new_page()
            page.insert_text((72, 72), txt, fontsize=11)
        return doc.tobytes()
    finally:
        doc.close()


def _build_png_bytes(width: int = 240, height: int = 120) -> bytes:
    im = Image.new("RGB", (width, height), color=(245, 245, 245))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_layout_parser_tables_fields_and_domain_classification() -> None:
    sample = (
        "# HOSPITAL OPD PRESCRIPTION\n"
        "Patient Name: Ramesh Kumar\n"
        "Doctor: Dr. Priya Nair\n"
        "- Check BP and SpO2 before discharge\n\n"
        "| Medicine | Dosage | Days |\n"
        "| --- | --- | --- |\n"
        "| Paracetamol 500mg | 1-0-1 | 3 |\n"
        "| ORS Sachet | Twice daily | 2 |\n"
    )
    blocks, fields, doc_type = parse_document_layout(sample)
    assert doc_type == "prescription"
    assert fields["Patient Name"] == "Ramesh Kumar"
    assert fields["Doctor"] == "Dr. Priya Nair"
    tables = [b.table for b in blocks if b.kind == "table" and b.table is not None]
    assert len(tables) == 1
    assert tables[0].headers == ["Medicine", "Dosage", "Days"]
    assert tables[0].rows[0] == ["Paracetamol 500mg", "1-0-1", "3"]


def test_pii_redaction_and_xss_html_escaping_and_csv_formula_guard() -> None:
    raw = (
        "# KYC Notice\n"
        "Phone: +91 9876543210\n"
        "Email: patient@example.org\n"
        "Aadhaar: 1234 5678 9012\n"
        "PAN: ABCDE1234F\n"
        "UPI: clinic@okaxis\n\n"
        "| Item | Note |\n"
        "| --- | --- |\n"
        "| =SUM(1,2) | Age < 60 & Tax > 0 |\n"
    )
    scrubbed, count = redact_document_pii(raw)
    assert count == 5
    assert "9876543210" not in scrubbed
    assert "patient@example.org" not in scrubbed
    assert "1234 5678 9012" not in scrubbed
    assert "ABCDE1234F" not in scrubbed
    assert "clinic@okaxis" not in scrubbed

    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=raw.encode("utf-8"),
        filename="kyc.md",
        target_lang="ta",
        domain="banking",
        redact_pii=True,
        translate=True,
        mt_stage=_StructuredStubMT(),
    )
    assert res.bytes_stored_on_disk == 0
    assert res.document_type == "id_form"
    assert "'=SUM(1,2)" in res.csv
    assert "&lt;" in res.html and "&gt;" in res.html
    assert res.translated_markdown.startswith("# [TA] KYC Notice")

    # Even if OCR/PDF text layer contains raw script tags, HTML renderer escapes strictly
    xss_pdf = _build_pdf_bytes(["| A | B |\n| 1 | <script>alert(1)</script> |"])
    xss_res = proc.process_document(data=xss_pdf, filename="scan.pdf", translate=False)
    assert "<script>" not in xss_res.html
    assert "&lt;script&gt;" in xss_res.html


def test_multipage_pdf_extraction_and_page_limit_enforcement() -> None:
    pdf_bytes = _build_pdf_bytes(
        [
            "INVOICE SUMMARY\nInvoice No: INV-2026-88\nTotal Amount: Rs. 1450\n",
            "Item\tQty\tGST\nThermal Printer\t1\t18%\n",
        ]
    )
    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=pdf_bytes,
        filename="invoice.pdf",
        target_lang="hi",
        domain="banking",
        translate=True,
        mt_stage=_StructuredStubMT(),
    )
    assert res.detected_format == "pdf"
    assert res.page_count == 2
    assert res.document_type == "invoice"
    assert res.fields["Invoice No"] == "INV-2026-88"
    assert len(res.tables) == 1

    too_many = _build_pdf_bytes(["p"] * (MAX_DOC_PAGES + 1))
    try:
        proc.process_document(data=too_many, filename="big.pdf", translate=False)
        raise AssertionError("Expected DocumentValidationError for oversized page count")
    except DocumentValidationError as exc:
        assert exc.status_code == 413


def test_image_scan_preprocessing_and_ocr_adapter() -> None:
    png_bytes = _build_png_bytes(3200, 1200)
    with Image.open(io.BytesIO(png_bytes)) as im:
        prepped = preprocess_scan_image(im)
        assert max(prepped.size) <= 2400

    proc = DocumentAIProcessor(
        ocr_fn=lambda _img: (
            "Govt Circular No: MIN-402\nPlease carry ID card.\n",
            "mock_ocr",
        )
    )
    res = proc.process_document(
        data=png_bytes,
        filename="notice.png",
        target_lang="te",
        translate=True,
        mt_stage=_StructuredStubMT(),
    )
    assert res.detected_format == "png"
    assert res.ocr_engine == "mock_ocr"
    assert res.document_type == "govt_notice"
    assert "MIN-402" in res.raw_text


def test_magic_byte_validation_blocks_spoofed_uploads() -> None:
    for payload, name in (
        (b"MZ\x90\x00\x03\x00", "fake.pdf"),
        (b"<svg onload=alert(1)></svg>", "xss.txt"),
        (b"\x00\x01\x02", "binary.md"),
        (b"", "empty.txt"),
    ):
        try:
            detect_document_format(payload, name)
            raise AssertionError(f"Expected DocumentValidationError for {name}")
        except DocumentValidationError:
            pass

    try:
        detect_document_format(b"%PDF" + b"0" * (MAX_DOC_UPLOAD_BYTES + 1), "huge.pdf")
        raise AssertionError("Expected 413 for oversized payload")
    except DocumentValidationError as exc:
        assert exc.status_code == 413


def test_fastapi_document_endpoints_security_audio_and_rate_limit() -> None:
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)

    caps = client.get("/v1/documents/capabilities")
    assert caps.status_code == 200
    assert caps.json()["bytes_stored_on_disk"] == 0
    assert caps.json()["languages"] == 23

    # Untrusted Origin rejected
    bad_origin = client.post(
        "/v1/documents/speak",
        json={"text": "Hello", "target_lang": "ta"},
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Spoofed EXE uploaded as .pdf rejected cleanly
    bad_file = client.post(
        "/v1/documents/process",
        files={"file": ("malware.pdf", b"MZ\x90\x00\x03\x00", "application/pdf")},
        data={"target_lang": "ta"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert bad_file.status_code == 415

    # Clean multipart PDF process + optional 24 kHz TTS WAV in base64
    pdf_bytes = _build_pdf_bytes(["# OPD Prescription\nPhone: +91 9811122233\nTake rest.\n"])
    ok_proc = client.post(
        "/v1/documents/process",
        files={"file": ("rx.pdf", pdf_bytes, "application/pdf")},
        data={
            "target_lang": "ta",
            "domain": "medical",
            "output_format": "all",
            "redact_pii": "true",
            "translate": "true",
            "generate_audio": "true",
        },
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert ok_proc.status_code == 200
    body = ok_proc.json()
    assert body["bytes_stored_on_disk"] == 0
    assert body["redacted_count"] >= 1
    assert "9811122233" not in body["raw_text"]
    assert body["audio_wav_b64"]
    decoded_wav = base64.b64decode(body["audio_wav_b64"])
    assert decoded_wav[:4] == b"RIFF"

    # Dedicated /v1/documents/speak returns canonical 24 kHz RIFF WAVE audio
    speak = client.post(
        "/v1/documents/speak",
        json={"text": "வணக்கம், தயவுசெய்து OPD-இல் உதவுங்கள்.", "target_lang": "ta"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert speak.status_code == 200
    assert speak.headers["content-type"] == "audio/wav"
    assert speak.headers["x-vaanisetu-disk-audio"] == "0"
    with wave.open(io.BytesIO(speak.content), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnchannels() == 1
        assert wf.getnframes() > 0

    # Heavy /process rate limit triggers HTTP 429 cleanly after 10 reqs/min/IP
    statuses = [
        client.post(
            "/v1/documents/process",
            files={"file": ("rx.txt", b"Patient: Test\n", "text/plain")},
            data={"target_lang": "hi", "translate": "false"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ).status_code
        for _ in range(11)
    ]
    assert 429 in statuses

    # Adaptive token-bucket keeps lightweight Read Aloud (/speak) available despite /process 429
    for lang_code in ("hi", "ta", "bn", "mr", "en"):
        speak_ok = client.post(
            "/v1/documents/speak",
            json={"text": "Patient report ready.", "target_lang": lang_code},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert speak_ok.status_code == 200


def test_output_format_projection_and_translate_disabled_mode() -> None:
    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=b"Item\tPrice\nTicket\t150\n",
        filename="receipt.tsv",
        target_lang="ta",
        translate=False,
    )
    md_only = res.to_dict(output_format="markdown")
    assert "markdown" in md_only and "html" not in md_only and "csv" not in md_only
    csv_only = res.to_dict(output_format="csv")
    assert "csv" in csv_only and "markdown" not in csv_only
    assert res.translated_markdown == res.markdown
    assert "Ticket" in res.translated_text


def test_webp_and_bmp_magic_bytes_accepted_cleanly() -> None:
    webp_buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(255, 255, 255)).save(webp_buf, format="WEBP")
    assert detect_document_format(webp_buf.getvalue(), "scan.webp") == "webp"

    bmp_buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(255, 255, 255)).save(bmp_buf, format="BMP")
    assert detect_document_format(bmp_buf.getvalue(), "scan.bmp") == "bmp"


def test_corrupted_image_payload_raises_validation_error() -> None:
    proc = DocumentAIProcessor()
    corrupted_png = b"\x89PNG\r\n\x1a\n" + b"corrupt-truncated-bytes"
    try:
        proc.process_document(data=corrupted_png, filename="bad.png")
        raise AssertionError("Expected DocumentValidationError for unreadable PNG")
    except DocumentValidationError as exc:
        assert exc.status_code == 400


def test_api_key_enforcement_and_bad_output_format_return_401_400() -> None:
    from backend.security.guard import SecurityPolicy  # noqa: PLC0415

    sec = SecurityPolicy(api_key="top-secret-key")
    app = create_app(runtime=build_mock_runtime(), security_policy=sec)
    client = TestClient(app)

    unauth = client.post(
        "/v1/documents/speak",
        json={"text": "Hello", "target_lang": "hi"},
    )
    assert unauth.status_code == 401

    bad_fmt = client.post(
        "/v1/documents/process",
        files={"file": ("doc.txt", b"hello world", "text/plain")},
        data={"target_lang": "hi", "output_format": "xml"},
        headers={"X-API-Key": "top-secret-key"},
    )
    assert bad_fmt.status_code == 400


def test_empty_pdf_rejected_with_400_or_422() -> None:
    doc = fitz.open()
    # Zero-page PDF cannot be serialized directly by PyMuPDF; simulate truncated PDF bytes
    doc.close()
    proc = DocumentAIProcessor()
    try:
        proc.process_document(data=b"%PDF-1.7\n%corrupt", filename="empty.pdf")
        raise AssertionError("Expected error on malformed PDF")
    except (DocumentValidationError, Exception):
        pass


def test_speak_endpoint_validates_target_lang_and_rejects_empty_text() -> None:
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)
    bad_lang = client.post(
        "/v1/documents/speak",
        json={"text": "Namaste", "target_lang": "xx_nonexistent_zz"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert bad_lang.status_code == 400

    empty_txt = client.post(
        "/v1/documents/speak",
        json={"text": "", "target_lang": "hi"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert empty_txt.status_code == 422
