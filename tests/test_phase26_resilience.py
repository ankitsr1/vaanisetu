"""Regression tests for 23-lang TTS script pivoting, BCP-47 locales, JSON docs & env limits."""

from __future__ import annotations

import io
import json
import threading
import time
import wave
import zipfile
from typing import Any

import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.document_ai import (
    _VLM_CONCURRENCY_SEM,
    DocumentAIProcessor,
    DocumentValidationError,
    _align_fields_to_bboxes,
    _close_vlm_http_client,
    _get_vlm_http_client,
    _route_openai_vlm_endpoint,
    _should_invoke_vlm,
)
from backend.pipeline.image_enhancer import enhance_document_image
from backend.pipeline.interfaces import BaseTTS, TTSChunk, synthesize_stream_resilient
from backend.pipeline.local_rtx_profile import (
    MITHI_SUPPORTED_LANGS,
    build_mock_runtime,
    floats_to_pcm16_bytes,
)
from backend.pipeline.register_agent import (
    RegisterToneAdapter,
    SpeechTone,
    transliterate_indic_to_latin,
)
from backend.security.guard import AdaptiveTokenBucketRateLimiter, TokenBucketPolicy


class _MithiStrictMockTTS(BaseTTS):
    """Mimics Mithi v1 Flash strict 11-language contract inside deterministic unit tests."""

    sample_rate = 24_000

    def __init__(self) -> None:
        self.called_langs: list[str] = []

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: Any = None,
    ):
        _ = (text, speaker, cancel_event)
        code = tgt_lang.strip().lower()
        self.called_langs.append(code)
        if code not in MITHI_SUPPORTED_LANGS:
            raise ValueError(
                f"Language {tgt_lang!r} is in Beta for TTS and not yet in Mithi v1 Flash; "
                f"supported languages: {sorted(MITHI_SUPPORTED_LANGS)}"
            )
        samples = np.full(2400, 0.1, dtype=np.float32)
        yield TTSChunk(
            pcm16_bytes=floats_to_pcm16_bytes(samples), sample_rate=24_000, is_final=True
        )


def test_resilient_tts_supports_all_23_languages_without_beta_crash() -> None:
    resolver = HometownResolver()
    tts = _MithiStrictMockTTS()
    proc = DocumentAIProcessor(resolver=resolver)
    rt = build_mock_runtime()
    rt.tts = tts
    gw = InferenceGateway(runtime_getter=lambda: rt)

    all_codes = [lang.code for lang in resolver.list_languages()]
    assert len(all_codes) == 23

    for code in all_codes:
        pcm, sr, _ = gw.synthesize_pcm16("नमस्ते काउंटर 2 तैयार है।", tgt_lang=code)
        assert sr == 24_000
        assert len(pcm) > 0, f"Empty PCM for language {code}"

        wav_bytes, doc_sr = proc.synthesize_audio_wav(
            text="Patient fee Rs 500.", tts_stage=tts, target_lang_code=code
        )
        assert doc_sr == 24_000
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            assert wf.getnframes() > 0

        chunks = list(synthesize_stream_resilient(tts, "Hello", tgt_lang=code))
        assert len(chunks) == 1 and len(chunks[0].pcm16_bytes) > 0

    # Script mismatch guard: Devanagari passed to 'ml' pivots safely to 'hi' instead of stalling
    ml_chunks = list(synthesize_stream_resilient(tts, "नमस्ते", tgt_lang="ml"))
    assert len(ml_chunks) == 1
    assert tts.called_langs[-1] == "hi"
    # Native Malayalam script stays 'ml'
    ml_native_chunks = list(synthesize_stream_resilient(tts, "നമസ്കാരം", tgt_lang="ml"))
    assert len(ml_native_chunks) == 1
    assert tts.called_langs[-1] == "ml"


def test_hometown_resolver_supports_bcp47_locale_tags() -> None:
    resolver = HometownResolver()
    for tag, expected in [
        ("hi_IN", "hi"),
        ("hi-IN", "hi"),
        ("ta-IN", "ta"),
        ("ta_IN", "ta"),
        ("en_US", "en"),
        ("ml-IN", "ml"),
        ("ur_PK", "ur"),
        ("kok_IN", "kok"),
    ]:
        assert resolver.resolve(tag).language.code == expected
        assert resolver.get_language(tag).code == expected


def test_document_ai_accepts_safe_json_and_blocks_xss_json() -> None:
    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=b'{"invoice": "INV-101", "total": "11800"}',
        filename="invoice.json",
        translate=False,
    )
    assert res.detected_format == "text"
    assert "INV-101" in res.raw_text

    with pytest.raises(DocumentValidationError):
        proc.process_document(
            data=b'{"html": "<script>alert(1)</script>"}',
            filename="bad.json",
            translate=False,
        )


def test_env_rate_limit_override_allows_interactive_bursts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VAANISETU_DOCS_PER_MIN", "35")
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)
    statuses = [
        client.post(
            "/v1/documents/speak",
            json={"text": "Hello", "target_lang": "hi"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ).status_code
        for _ in range(15)
    ]
    assert all(code == 200 for code in statuses)


def test_o_n_glossary_formal_tone_and_smart_vlm_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = RegisterToneAdapter()
    assert adapter.parse_tone("formal") == SpeechTone.POLITE
    normed = adapter.normalize_glossary(
        "Pay opd fee via upi or atm with gst", domain="banking"
    )
    assert "UPI" in normed and "ATM" in normed and "GST" in normed and "OPD" in normed
    assert transliterate_indic_to_latin("नमस्ते") == "nmste"

    # Crisp high-confidence RapidOCR skips blocking VLM under auto mode
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    crisp_boxes = [{"confidence": 0.94}, {"confidence": 0.91}]
    assert (
        _should_invoke_vlm(
            text="BHARAT FREIGHT GST TAX INVOICE\nGSTIN: 09AABCU9603R1ZM\nTotal: Rs 11800",
            boxes=crisp_boxes,
            quality={"is_blurry": False},
            category="GST_INVOICE",
        )
        is False
    )
    # Blurry or sparse OCR or general picture invokes VLM
    assert (
        _should_invoke_vlm(
            text="blurred text",
            boxes=[{"confidence": 0.55}],
            quality={"is_blurry": True},
            category="GST_INVOICE",
        )
        is True
    )
    assert (
        _should_invoke_vlm(
            text="A" * 80,
            boxes=[{"confidence": 0.95}],
            quality={"is_blurry": False},
            category="GENERAL_PICTURE",
        )
        is True
    )
    # Camera photo quality artifacts (blur_detected, glare_detected, dewarp, moderate ID conf)
    assert (
        _should_invoke_vlm(
            text="A" * 80,
            boxes=[{"confidence": 0.92}],
            quality={"blur_detected": True},
            category="GST_INVOICE",
        )
        is True
    )
    assert (
        _should_invoke_vlm(
            text="A" * 80,
            boxes=[{"confidence": 0.92}],
            quality={"enhancements_applied": ["perspective_dewarp"]},
            category="GST_INVOICE",
        )
        is True
    )
    assert (
        _should_invoke_vlm(
            text="Name: Sunita Devi\nAadhaar: 7992 7398 7135\nDOB: 1989",
            boxes=[{"confidence": 0.83}],
            quality={"blur_detected": False},
            category="ID_AADHAAR",
        )
        is True
    )


def test_extract_accepts_plain_field_name_arrays_and_coordinate_field_boxes() -> None:
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)

    doc_txt = (
        b"Patient Name: Kavita Nair\n"
        b"Diagnosis: Viral Fever\n"
        b"Total Amount: Rs. 650.00\n"
    )
    resp = client.post(
        "/v1/documents/extract",
        files={"file": ("rx.txt", doc_txt, "text/plain")},
        data={
            "fields_schema": json.dumps(["patient_name", "total_amount", "absent_doctor"]),
            "redact_pii": "true",
        },
        headers={"Origin": "https://vaanisetu.pages.dev"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["extracted"]["patient_name"] == "Kavita Nair"
    assert "650" in str(payload["extracted"]["total_amount"])
    assert payload["extracted"]["absent_doctor"] is None

    # Coordinate bbox matcher preserves real normalized [x0, y0, x1, y1] coords per field
    boxes = [
        {
            "page": 1,
            "bbox": [0.1, 0.2, 0.6, 0.28],
            "text": "Patient Name: Kavita Nair",
            "confidence": 0.97,
            "field_key": "Patient Name",
        },
        {
            "page": 1,
            "bbox": [0.1, 0.5, 0.55, 0.58],
            "text": "Total Amount: Rs. 650.00",
            "confidence": 0.95,
            "field_key": "",
        },
    ]
    aligned = _align_fields_to_bboxes(
        {"Patient Name": "Kavita Nair", "Total Amount": "Rs. 650.00"},
        boxes,
    )
    assert aligned[0]["bbox"] == [0.1, 0.2, 0.6, 0.28]
    assert aligned[0]["grounding"] == "coordinate_matched"
    assert aligned[1]["bbox"] == [0.1, 0.5, 0.55, 0.58]


def test_structured_vlm_json_fallback_and_parallel_pdf_sse_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import Image

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    calls: list[dict[str, Any]] = []

    class _FakeHttpxClient:
        def __init__(self, timeout: float = 20.0) -> None:
            _ = timeout

        def __enter__(self) -> _FakeHttpxClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, json: dict[str, Any]) -> _FakeResp:
            calls.append(json)
            if "response_format" in json:
                return _FakeResp(400, {"error": "response_format unsupported"})
            return _FakeResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '{"markdown":"Patient: Meera\\nTotal: Rs. 400",'
                                    '"fields":{"Patient":"Meera","Total":"Rs. 400"},'
                                    '"field_boxes":[{"label":"Patient","value":"Meera","bbox":[0.1,0.2,0.5,0.3]}]}'
                                )
                            }
                        }
                    ]
                },
            )

    monkeypatch.setenv("VAANISETU_GLM_OCR_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setattr("backend.pipeline.document_ai.httpx.Client", _FakeHttpxClient)
    vlm_res = _route_openai_vlm_endpoint(
        image=Image.new("RGB", (120, 80), color=(255, 255, 255)),
        category="RECEIPT",
    )
    assert len(calls) == 2  # First sent response_format, gracefully retried on HTTP 400
    assert vlm_res is not None
    assert vlm_res["vlm_fields"]["Patient"] == "Meera"
    assert vlm_res["vlm_boxes"][0]["bbox"] == [0.1, 0.2, 0.5, 0.3]

    # Parallel multi-page PDF streaming SSE via /v1/documents/process-stream
    pdf = fitz.open()
    for pno in (1, 2, 3):
        pg = pdf.new_page()
        pg.insert_text(
            (40, 60),
            f"Page {pno} Patient: Arvind Kulkarni\nConsultation Fee: Rs. {pno * 100}",
        )
    pdf_bytes = pdf.tobytes()
    pdf.close()

    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)
    with client.stream(
        "POST",
        "/v1/documents/process-stream",
        files={"file": ("three_pages.pdf", pdf_bytes, "application/pdf")},
        data={"target_lang": "en", "domain": "medical", "redact_pii": "true", "translate": "true"},
        headers={"Origin": "https://vaanisetu.pages.dev"},
    ) as stream_resp:
        assert stream_resp.status_code == 200
        assert stream_resp.headers["content-type"].startswith("text/event-stream")
        body = "".join(chunk for chunk in stream_resp.iter_text())

    assert "event: page" in body
    assert "event: complete" in body
    assert '"page": 1' in body and '"page": 3' in body

    # Distinct line-level PDF bboxes (Patient != Consultation Fee)
    proc = DocumentAIProcessor()
    pdf_res = proc.process_document(data=pdf_bytes, filename="three_pages.pdf", translate=False)
    assert len(pdf_res.field_boxes) >= 2
    assert pdf_res.field_boxes[0]["bbox"] != pdf_res.field_boxes[1]["bbox"]

    # VLM JSON {"text": "..."} wrapper unwraps cleanly instead of leaking JSON keys into text
    class _TextOnlyResp:
        status_code = 200

        @staticmethod
        def json() -> dict[str, Any]:
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"text":"Name: Sunita Devi\\nDOB: 14/08/1989"}'
                        }
                    }
                ]
            }

    class _TextOnlyClient:
        def __init__(self, timeout: float = 20.0) -> None:
            _ = timeout

        def __enter__(self) -> _TextOnlyClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, json: dict[str, Any]) -> _TextOnlyResp:
            _ = (url, json)
            return _TextOnlyResp()

    monkeypatch.setattr("backend.pipeline.document_ai.httpx.Client", _TextOnlyClient)
    wrapped_res = _route_openai_vlm_endpoint(
        image=Image.new("RGB", (120, 80), color=(255, 255, 255)),
        category="ID_AADHAAR",
    )
    assert wrapped_res is not None
    assert not wrapped_res["text"].lstrip().startswith("{")
    assert "Name: Sunita Devi" in wrapped_res["text"]


def test_adaptive_token_bucket_rate_limiter_isolates_route_classes() -> None:
    rl = AdaptiveTokenBucketRateLimiter(
        policies={
            "heavy_doc": TokenBucketPolicy(capacity=2.0, refill_per_sec=0.01),
            "lightweight_tts": TokenBucketPolicy(capacity=30.0, refill_per_sec=2.0),
        }
    )
    assert rl.allow("1.2.3.4", route_class="heavy_doc") is True
    assert rl.allow("1.2.3.4", route_class="heavy_doc") is True
    heavy_denied = rl.check("1.2.3.4", route_class="heavy_doc")
    assert heavy_denied.allowed is False
    assert heavy_denied.retry_after_sec > 0
    # Exhausting heavy_doc never starves lightweight_tts for the same IP
    assert all(rl.allow("1.2.3.4", route_class="lightweight_tts") for _ in range(25))


def test_unified_id_taxonomy_auto_extract_template_and_shared_ocr() -> None:
    app = create_app(runtime=build_mock_runtime())
    aadhaar_doc = (
        b"Unique Identification Authority of India\n"
        b"Name: Sunita Devi Verma\n"
        b"DOB: 14/08/1989\n"
        b"Gender: Female\n"
        b"Aadhaar No: 2345 6789 0123\n"
        b"Address: Sector 14, Gurugram, Haryana 122001\n"
    )
    gst_doc = (
        b"TAX INVOICE\n"
        b"Invoice No: INV-2026-991\n"
        b"Supplier GSTIN: 09AAACM1234F1Z5\n"
        b"Grand Total: Rs. 11,800.00\n"
    )

    with TestClient(app) as client:
        # 1. Unified taxonomy: Classify matches Parse -> ID_AADHAAR (not generic ID_KYC)
        cls_resp = client.post(
            "/v1/documents/classify",
            files={"file": ("aadhaar.txt", aadhaar_doc, "text/plain")},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert cls_resp.status_code == 200
        assert cls_resp.json()["predicted_type"] == "ID_AADHAAR"
        assert cls_resp.json()["doc_category"] == "ID_AADHAAR"

        # Legacy custom caller passing "ID_KYC" still matches cleanly via alias
        cls_legacy = client.post(
            "/v1/documents/classify",
            files={"file": ("aadhaar.txt", aadhaar_doc, "text/plain")},
            data={"categories": json.dumps(["ID_KYC", "GST_INVOICE"])},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert cls_legacy.status_code == 200
        assert cls_legacy.json()["predicted_type"] == "ID_KYC"

        # 2. Backend auto-template inference when template_id omitted or "auto"
        ext_auto = client.post(
            "/v1/documents/extract",
            files={"file": ("aadhaar.txt", aadhaar_doc, "text/plain")},
            data={"redact_pii": "true"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert ext_auto.status_code == 200
        ext_data = ext_auto.json()
        assert ext_data["template_id"] == "aadhaar_kyc"
        assert ext_data["auto_inferred_template"] is True
        assert ext_data["extracted"]["full_name"] == "Sunita Devi Verma"
        assert ext_data["extracted"]["pin_code"] == "122001"

        ext_gst = client.post(
            "/v1/documents/extract",
            files={"file": ("bill.txt", gst_doc, "text/plain")},
            data={"template_id": "auto", "redact_pii": "true"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert ext_gst.status_code == 200
        assert ext_gst.json()["template_id"] == "gst_invoice"
        assert ext_gst.json()["auto_inferred_template"] is True

        # Explicit unknown template still fails closed with HTTP 400
        ext_bad = client.post(
            "/v1/documents/extract",
            files={"file": ("aadhaar.txt", aadhaar_doc, "text/plain")},
            data={"template_id": "nonexistent_tpl_xyz"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert ext_bad.status_code == 400

    # 3. Shared RapidOCR singleton + warmup telemetry
    p1 = DocumentAIProcessor()
    p2 = DocumentAIProcessor()
    assert p1._ocr_backend is p2._ocr_backend
    warm = p1.warmup_ocr()
    assert warm["loaded"] is True
    assert warm["warmed"] is True
    assert warm["execution_provider"] in {"CUDAExecutionProvider", "CPUExecutionProvider"}


def test_sse_stream_redacts_page_pii_and_rejects_corrupt_or_encrypted_docs_cleanly(
    monkeypatch,
) -> None:
    app = create_app(runtime=build_mock_runtime())
    hdrs = {"Origin": "https://vaanisetu.pages.dev"}

    pdf = fitz.open()
    pg = pdf.new_page()
    pg.insert_text((40, 60), "TAX INVOICE\nPhone: +91-9830010099\nGrand Total: Rs. 500")
    plain_pdf = pdf.tobytes()
    pdf.close()

    enc = fitz.open()
    epg = enc.new_page()
    epg.insert_text((40, 60), "Secret")
    ebuf = io.BytesIO()
    enc.save(ebuf, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw2")
    enc.close()

    bad_xlsx = io.BytesIO()
    with zipfile.ZipFile(bad_xlsx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<broken")

    empty_zip = io.BytesIO()
    with zipfile.ZipFile(empty_zip, "w") as zf:
        zf.writestr("empty_dir/", b"")

    with TestClient(app, raise_server_exceptions=False) as client:
        # 1. SSE event: page MUST redact PII BEFORE reaching wire
        sse = client.post(
            "/v1/documents/process-stream",
            files={"file": ("stream.pdf", plain_pdf, "application/pdf")},
            data={"target_lang": "hi", "translate": "false", "redact_pii": "true"},
            headers=hdrs,
        )
        assert sse.status_code == 200
        assert "9830010099" not in sse.text
        assert "[REDACTED_PHONE]" in sse.text

        # 2. Corrupt PDF, encrypted PDF, corrupt XLSX, empty ZIP fail gracefully (400/422, not 500)
        assert (
            client.post(
                "/v1/documents/process",
                files={"file": ("bad.pdf", b"%PDF-1.7\nbad_stream", "application/pdf")},
                headers=hdrs,
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/v1/documents/process",
                files={"file": ("locked.pdf", ebuf.getvalue(), "application/pdf")},
                headers=hdrs,
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/documents/process",
                files={"file": ("bad.xlsx", bad_xlsx.getvalue(), "application/octet-stream")},
                headers=hdrs,
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/v1/documents/process",
                files={"file": ("dir.zip", empty_zip.getvalue(), "application/zip")},
                headers=hdrs,
            ).status_code
            == 400
        )

    # 3. Stage 0.5 downscales >2400px inputs & DocumentAIProcessor calls enhancer ONCE per image
    from PIL import Image  # noqa: PLC0415

    huge_img = Image.new("RGB", (3200, 2200), (255, 255, 255))
    scaled_img, q_rep = enhance_document_image(huge_img)
    assert max(scaled_img.size) <= 2400
    assert "downscale_2400px" in q_rep.enhancements_applied

    enhance_calls = 0
    real_enhancer = enhance_document_image

    def _counting_enhancer(im: Image.Image) -> Any:
        nonlocal enhance_calls
        enhance_calls += 1
        return real_enhancer(im)

    monkeypatch.setattr("backend.pipeline.document_ai.enhance_document_image", _counting_enhancer)
    buf = io.BytesIO()
    Image.new("RGB", (800, 500), (245, 245, 245)).save(buf, format="PNG")
    proc = DocumentAIProcessor()
    proc.process_document(data=buf.getvalue(), filename="once.png", translate=False)
    assert enhance_calls == 1


def test_pdf_lazy_worker_o1_memory_and_vlm_bounded_semaphore_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify O(1) lazy per-worker PDF rendering, VLM deadline cutoff, and BoundedSemaphore(1)."""
    # 1. Mixed scanned + native 3-page PDF renders rasters lazily inside workers
    pdf_doc = fitz.open()
    p1 = pdf_doc.new_page(width=612, height=792)
    p1.draw_rect(fitz.Rect(40, 40, 260, 120), color=(0, 0, 0), fill=(0.92, 0.92, 0.92))
    p2 = pdf_doc.new_page(width=612, height=792)
    p2.insert_text(
        (50, 80),
        "Tax Invoice GSTIN 27AAACP1234A1Z5 Total INR 1,250.00 Verified Native Page 2",
    )
    p3 = pdf_doc.new_page(width=612, height=792)
    p3.draw_rect(fitz.Rect(40, 40, 260, 120), color=(0, 0, 0), fill=(0.88, 0.88, 0.88))
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    proc = DocumentAIProcessor()
    observed_items: list[tuple[int, bool, bool]] = []
    orig_worker = DocumentAIProcessor._process_pdf_work_item

    def _spy_worker(
        self: DocumentAIProcessor, item: dict[str, Any], **kwargs: Any
    ) -> dict[str, Any]:
        observed_items.append(
            (int(item["page"]), "scan_img" in item, "preview_img" in item)
        )
        return orig_worker(self, item, **kwargs)

    monkeypatch.setattr(DocumentAIProcessor, "_process_pdf_work_item", _spy_worker)
    records = list(proc.iter_pdf_page_records(pdf_bytes, domain="finance"))
    assert len(records) == 3
    assert [(pg, False, False) for pg in (1, 2, 3)] == sorted(observed_items)
    assert "27AAACP1234A1Z5" in records[1][0]["text"]
    assert records[1][0]["engine_used"] == "pymupdf_native"

    # 2. Expired deadline exits _route_openai_vlm_endpoint before any HTTP request
    monkeypatch.setenv("VAANISETU_GLM_OCR_URL", "http://127.0.0.1:59999/v1")
    from PIL import Image  # noqa: PLC0415

    sample_im = Image.new("RGB", (320, 200), (240, 240, 240))
    called_http = False

    def _fail_if_called(*_a: Any, **_kw: Any) -> Any:
        nonlocal called_http
        called_http = True
        raise AssertionError("httpx.Client must not run after deadline")

    monkeypatch.setattr("httpx.Client", _fail_if_called)
    assert (
        _route_openai_vlm_endpoint(
            image=sample_im,
            category="ID_AADHAAR",
            deadline=time.monotonic() - 1.0,
        )
        is None
    )
    assert called_http is False

    # 3. _VLM_CONCURRENCY_SEM serializes concurrent GPU VLM requests (peak active == 1)
    lock = threading.Lock()
    active_vlm = 0
    peak_active = 0

    class _FakeHttpResp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "markdown": "Aadhaar Card",
                                    "fields": {"name": "Asha Devi"},
                                }
                            )
                        }
                    }
                ]
            }

    class _FakeHttpxClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        def __enter__(self) -> _FakeHttpxClient:
            return self

        def __exit__(self, *_args: Any) -> bool:
            return False

        def post(self, *_a: Any, **_kw: Any) -> _FakeHttpResp:
            nonlocal active_vlm, peak_active
            with lock:
                active_vlm += 1
                peak_active = max(peak_active, active_vlm)
            try:
                time.sleep(0.06)
                return _FakeHttpResp()
            finally:
                with lock:
                    active_vlm -= 1

    monkeypatch.setattr("httpx.Client", _FakeHttpxClient)
    results: list[dict[str, Any] | None] = []
    threads = [
        threading.Thread(
            target=lambda: results.append(
                _route_openai_vlm_endpoint(
                    image=sample_im,
                    category="ID_AADHAAR",
                    timeout_s=5.0,
                    deadline=time.monotonic() + 10.0,
                )
            )
        )
        for _ in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)

    assert len(results) == 3
    assert all(r is not None and r.get("engine_used") == "glm_ocr_http" for r in results)
    assert peak_active == 1
    assert _VLM_CONCURRENCY_SEM._value == 1  # noqa: SLF001

    # 4. >5-page scanned PDF chunks reuse a shared fitz handle per worker chunk
    pdf_big = fitz.open()
    for idx in range(7):
        pg = pdf_big.new_page(width=612, height=792)
        if idx % 2 == 0:
            pg.draw_rect(fitz.Rect(30, 30, 240, 120), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
        else:
            pg.insert_text((40, 80), f"Native Page {idx + 1} GSTIN 27AAACP1234A1Z5 Total 500")
    big_bytes = pdf_big.tobytes()
    pdf_big.close()

    shared_handle_pages: list[tuple[int, bool]] = []

    def _spy_shared_doc(
        self: DocumentAIProcessor, item: dict[str, Any], **kwargs: Any
    ) -> dict[str, Any]:
        shared_handle_pages.append((int(item["page"]), kwargs.get("open_doc") is not None))
        return orig_worker(self, item, **kwargs)

    monkeypatch.setattr(DocumentAIProcessor, "_process_pdf_work_item", _spy_shared_doc)
    monkeypatch.setattr(
        "backend.pipeline.document_ai._route_openai_vlm_endpoint",
        lambda **_kw: {"text": "chunk ok", "engine_used": "glm_ocr_http"},
    )
    big_recs = list(proc.iter_pdf_page_records(big_bytes, domain="general"))
    assert len(big_recs) == 7
    shared_tail = [has_doc for pg_num, has_doc in sorted(shared_handle_pages) if pg_num >= 2]
    assert all(shared_tail)

    # 5. >4 blurry IDs inside one ZIP share a non-None VLM deadline across parallel workers
    zip_buf = io.BytesIO()
    png_buf = io.BytesIO()
    Image.new("RGB", (640, 400), (242, 242, 242)).save(png_buf, format="PNG")
    img_bytes = png_buf.getvalue()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        for idx in range(5):
            zf.writestr(f"id_{idx}.png", img_bytes)

    seen_deadlines: list[float | None] = []

    def _spy_vlm_zip(**kw: Any) -> dict[str, Any]:
        seen_deadlines.append(kw.get("deadline"))
        return {"text": "ID Aadhaar 7992 7398 7135", "engine_used": "glm_ocr_http"}

    monkeypatch.setattr(
        "backend.pipeline.document_ai._route_openai_vlm_endpoint", _spy_vlm_zip
    )
    monkeypatch.setattr("backend.pipeline.document_ai._should_invoke_vlm", lambda **_kw: True)
    app = create_app(runtime=build_mock_runtime())
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "zip-vlm-budget"}
    with TestClient(app) as client:
        zresp = client.post(
            "/v1/documents/process",
            files={"file": ("ids_5.zip", zip_buf.getvalue(), "application/zip")},
            data={"target_lang": "en", "translate": "false"},
            headers=hdrs,
        )
    assert zresp.status_code == 200
    assert len(seen_deadlines) == 5
    assert all(d is not None for d in seen_deadlines)
    assert len({round(float(d), 2) for d in seen_deadlines if d is not None}) == 1


def test_tiff_gif_csv_json_and_zip_work_across_all_five_pillars() -> None:
    """Verify multi-frame TIFF, GIF, CSV/JSON formatting, BOM text, and ZIP across 5 pillars."""
    from backend.storage.sqlite_store import VaaniStateStore  # noqa: PLC0415

    store = VaaniStateStore(":memory:")
    st = store.status()
    assert st["engine"] == "sqlite3"
    assert set(st["counts"].keys()) == {
        "preferences",
        "agents",
        "agent_insights",
        "campaigns",
        "clone_profiles",
    }

    from PIL import Image  # noqa: PLC0415

    # 1. Multi-frame TIFF + GIF payloads
    tiff_buf = io.BytesIO()
    frames = [
        Image.new("RGB", (320, 200), (245, 245, 245)),
        Image.new("RGB", (320, 200), (235, 240, 250)),
    ]
    frames[0].save(tiff_buf, format="TIFF", save_all=True, append_images=frames[1:])
    gif_buf = io.BytesIO()
    Image.new("RGB", (320, 200), (250, 248, 240)).save(gif_buf, format="GIF")

    # 2. CSV (UTF-8-SIG BOM) & JSON documents
    csv_bom = "\ufeffInvoice No,Grand Total,Vendor Phone\nINV-901,1180,+91-9811223344\n".encode()
    json_doc = json.dumps(
        {
            "gstin": "27AAACP1234A1Z5",
            "invoice_number": "INV-2026-42",
            "grand_total": "1180.00",
        }
    ).encode("utf-8")

    # 3. ZIP bundle used across Extract, Classify, and Batch Translate (previously 415!)
    zip_bundle = io.BytesIO()
    with zipfile.ZipFile(zip_bundle, "w") as zf:
        zf.writestr(
            "invoice.txt",
            "TAX INVOICE\nGSTIN: 27AAACP1234A1Z5\nGrand Total: Rs. 1,180.00\n",
        )
        zf.writestr(
            "rx.txt",
            "MEDICAL PRESCRIPTION\nPatient: Asha Devi\nTab Paracetamol 650mg\n",
        )

    nested_zip = io.BytesIO()
    with zipfile.ZipFile(nested_zip, "w") as zf:
        zf.writestr("inner.zip", zip_bundle.getvalue())

    app = create_app(runtime=build_mock_runtime())
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "all-formats"}
    with TestClient(app) as client:
        t_resp = client.post(
            "/v1/documents/process",
            files={"file": ("fax.tiff", tiff_buf.getvalue(), "image/tiff")},
            data={"target_lang": "en", "translate": "false"},
            headers=hdrs,
        )
        assert t_resp.status_code == 200
        assert t_resp.json()["detected_format"] == "tiff"
        assert t_resp.json()["page_count"] == 2

        g_resp = client.post(
            "/v1/documents/process",
            files={"file": ("scan.gif", gif_buf.getvalue(), "image/gif")},
            data={"target_lang": "en", "translate": "false"},
            headers=hdrs,
        )
        assert g_resp.status_code == 200
        assert g_resp.json()["detected_format"] == "gif"

        c_resp = client.post(
            "/v1/documents/process",
            files={"file": ("ledger.csv", csv_bom, "text/csv")},
            data={"target_lang": "en", "translate": "false", "redact_pii": "true"},
            headers=hdrs,
        )
        assert c_resp.status_code == 200
        cj = c_resp.json()
        assert len(cj["tables"]) >= 1
        assert "9811223344" not in c_resp.text

        j_resp = client.post(
            "/v1/documents/extract",
            files={"file": ("rec.json", json_doc, "application/json")},
            data={"fields_schema": '["gstin", "invoice_number", "grand_total"]'},
            headers=hdrs,
        )
        assert j_resp.status_code == 200
        assert j_resp.json()["extracted"]["gstin"] == "27AAACP1234A1Z5"

        # ZIP works on Extract, Classify, AND Batch Translate (not just Split/Process!)
        z_ext = client.post(
            "/v1/documents/extract",
            files={"file": ("pack.zip", zip_bundle.getvalue(), "application/zip")},
            data={"fields_schema": '["gstin", "grand_total"]'},
            headers=hdrs,
        )
        assert z_ext.status_code == 200
        assert z_ext.json()["extracted"]["gstin"] == "27AAACP1234A1Z5"

        z_cls = client.post(
            "/v1/documents/classify",
            files={"file": ("pack.zip", zip_bundle.getvalue(), "application/zip")},
            headers=hdrs,
        )
        assert z_cls.status_code == 200
        assert z_cls.json()["predicted_type"]

        z_tx = client.post(
            "/v1/documents/translate-batch",
            files={"file": ("pack.zip", zip_bundle.getvalue(), "application/zip")},
            data={"target_langs": '["en", "hi"]'},
            headers=hdrs,
        )
        assert z_tx.status_code == 200
        assert set(z_tx.json()["translations"].keys()) == {"en", "hi"}

        n_resp = client.post(
            "/v1/documents/extract",
            files={"file": ("nested.zip", nested_zip.getvalue(), "application/zip")},
            headers=hdrs,
        )
        assert n_resp.status_code == 415


def test_vlm_http_keepalive_pool_and_worker_gateway_ssrf_guards() -> None:
    """Pooled httpx.Client reuses sockets across VLM calls and gateway hardens SSRF/KV."""
    from pathlib import Path

    _close_vlm_http_client()
    try:
        c1 = _get_vlm_http_client()
        c2 = _get_vlm_http_client()
        assert c1 is c2
        assert not c1.is_closed
    finally:
        _close_vlm_http_client()
    assert c1.is_closed

    c3 = _get_vlm_http_client()
    assert c3 is not c1
    _close_vlm_http_client()

    gateway_js = (
        Path(__file__).resolve().parents[1] / "deploy" / "cf_worker_gateway" / "src" / "index.js"
    ).read_text(encoding="utf-8")
    assert "isPrivateOrMetadataHost" in gateway_js
    assert "VAANISETU_RUNTIME" in gateway_js
    assert "resolveUpstreamBase" in gateway_js
    assert "/gateway/info" in gateway_js


def test_capabilities_formats_and_pdf_cancel_event_halt() -> None:
    """Verify full format parity on /capabilities and cooperative PDF cancel_event exit."""
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        caps = client.get("/v1/documents/capabilities")
        assert caps.status_code == 200
        fmts = set(caps.json()["supported_formats"])
        assert {"pdf", "tiff", "tif", "gif", "csv", "tsv", "json", "zip"}.issubset(fmts)

    pdf = fitz.open()
    for pno in (1, 2, 3):
        pg = pdf.new_page()
        pg.insert_text((40, 60), f"Page {pno} Invoice: INR {pno * 100}")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    proc = DocumentAIProcessor()
    cancel_ev = threading.Event()
    cancel_ev.set()
    early_records = list(proc.iter_pdf_page_records(pdf_bytes, cancel_event=cancel_ev))
    assert early_records == []

    # Null-on-absent precision guard: absent schema fields must NEVER borrow sibling values
    from backend.pipeline.document_ai import extract_structured_schema

    rx_sparse = extract_structured_schema(
        proc,
        data=b"Patient Name: Asha Verma\nDiagnosis: Viral Fever\n",
        filename="rx.txt",
        template_id="medical_rx",
    )
    assert rx_sparse["extracted"]["patient_name"] == "Asha Verma"
    assert rx_sparse["extracted"]["diagnosis"] == "Viral Fever"
    assert rx_sparse["extracted"]["clinic_name"] is None
    assert rx_sparse["extracted"]["age_gender"] is None
    assert rx_sparse["extracted"]["doctor_name"] is None

    slip_sparse = extract_structured_schema(
        proc,
        data=b"SALARY SLIP\nEmployee Name: Vikram Joshi\nNet Pay: Rs. 84,500.00\n",
        filename="slip.txt",
        template_id="auto",
    )
    assert slip_sparse["template_id"] == "salary_slip"
    assert slip_sparse["extracted"]["employee_name"] == "Vikram Joshi"
    assert slip_sparse["extracted"]["net_pay"] == "Rs. 84,500.00"
    assert slip_sparse["extracted"]["employee_id"] is None
    assert slip_sparse["extracted"]["pay_period"] is None
    assert slip_sparse["extracted"]["basic_pay"] is None
