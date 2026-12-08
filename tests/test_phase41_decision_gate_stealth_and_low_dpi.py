"""Phase 41 TDD tests: Vaani-Verify decision gate, roll reconciler, low-DPI & stealth."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api.ws_stream import create_app
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.indic_roll_reconciler import (
    canonicalize_indic_gender,
    normalize_indic_nfc,
    reconcile_multi_page_serial_records,
    repair_positional_epic_or_pan,
)
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.ocr_decision_gate import (
    VaaniVerifyDecisionGate,
    audit_pdf_text_layer_indic,
    detect_repetition_loop_deterministic,
    rotate_image_if_needed,
)
from backend.pipeline.smart_frame_vision_bridge import run_unified_qvision_extraction
from backend.security.ip_stealth import (
    FORBIDDEN_PUBLIC_LEAK_RE,
    sanitize_public_payload,
    sanitize_public_text,
)

PUBLIC_PROXY_HEADERS = {
    "Origin": "https://vaanisetu.pages.dev",
    "Host": "vaanisetu-api.hukum-ki-tikki.workers.dev",
    "Cf-Ray": "8a1b2c3d4e5f-BOM",
    "Cf-Connecting-Ip": "203.0.113.42",
    "X-Forwarded-For": "203.0.113.42",
}

ROOT_DIR = Path(__file__).resolve().parents[1]


def _make_letterboxed_pan_bytes(dpi: int = 20) -> bytes:
    img = Image.new("RGB", (1240, 2772), (10, 10, 10))
    draw = ImageDraw.Draw(img)
    draw.rectangle([120, 920, 1120, 1560], fill=(176, 212, 238), outline=(40, 90, 140), width=4)
    draw.text((160, 960), "INCOME TAX DEPARTMENT GOVT OF INDIA", fill=(15, 25, 60))
    draw.text((160, 1020), "GKEPD5429N", fill=(10, 10, 10))
    draw.text((160, 1080), "SURUCHI DAS", fill=(10, 10, 10))
    draw.text((160, 1140), "Father's Name: NANPI DAS", fill=(10, 10, 10))
    draw.text((160, 1200), "01/02/1960", fill=(10, 10, 10))
    draw.text((60, 2680), "REDMI NOTE 5 PRO", fill=(210, 210, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", dpi=(dpi, dpi), quality=88)
    img.close()
    return buf.getvalue()


def test_audit_pdf_text_layer_indic_unicode_vs_krutidev_mojibake_and_blank() -> None:
    clean_hi = audit_pdf_text_layer_indic(
        "भारत निर्वाचन आयोग\nमतदाता सूची 2026\nमतदाता का नाम: रमेश कुमार वर्मा\nआयु: 34"
    )
    assert clean_hi.is_clean_unicode is True
    assert clean_hi.needs_ocr is False
    assert clean_hi.mojibake_rescued is False

    clean_en = audit_pdf_text_layer_indic(
        "INCOME TAX DEPARTMENT GOVT OF INDIA\nPermanent Account Number\nSURUCHI DAS\n01/02/1960"
    )
    assert clean_en.needs_ocr is False
    assert clean_en.mojibake_rescued is False

    krutidev = audit_pdf_text_layer_indic(
        "ekrk dk uke % lhrk nsoh\nfirk dk uke % jke yky\ndzekad 15 okMZ 12 uxj fuxe"
    )
    assert krutidev.is_clean_unicode is False
    assert krutidev.needs_ocr is True
    assert krutidev.mojibake_rescued is True

    empty_scan = audit_pdf_text_layer_indic("   \n  ")
    assert empty_scan.needs_ocr is True
    assert empty_scan.mojibake_rescued is False


def test_vaani_verify_decision_gate_blank_rotate_stamp_loop_and_ssrf_guard(
    monkeypatch: Any,
) -> None:
    gate = VaaniVerifyDecisionGate()

    # 1. Blank page skip completes in < 50 ms
    blank = np.full((600, 800, 3), 255, dtype=np.uint8)
    t0 = time.perf_counter()
    blank_res = gate.triage_page(blank, mode="image")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert blank_res.blank_skipped is True
    assert blank_res.verify_gate == "Vaani-Verify™"
    assert elapsed_ms < 50.0

    # 2. Rotated horizontal document image (sideways 90 deg) auto-restores upright
    upright = np.full((320, 960, 3), 255, dtype=np.uint8)
    for y in (60, 120, 180, 240):
        cv2.rectangle(upright, (60, y), (880, y + 18), (20, 20, 20), -1)
    sideways = cv2.rotate(upright, cv2.ROTATE_90_CLOCKWISE)
    restored, deg = rotate_image_if_needed(sideways)
    assert deg in (90, 270)
    assert restored.shape[1] > restored.shape[0]

    # 2b. Pastel PAN card with outer blue border must NOT false-trigger stamp detection
    pan_clean = np.full((640, 1000, 3), (238, 212, 176), dtype=np.uint8)
    cv2.rectangle(pan_clean, (4, 4), (995, 635), (140, 90, 40), 4)
    assert gate.triage_page(pan_clean, mode="image").stamp_detected is False

    # 3. Stamp / official seal detection triggers high-precision escalation
    stamped = upright.copy()
    cv2.circle(stamped, (740, 160), 54, (200, 35, 35), 6)
    cv2.circle(stamped, (740, 160), 42, (200, 35, 35), 3)
    stamp_res = gate.triage_page(stamped, mode="image")
    assert stamp_res.stamp_detected is True
    assert stamp_res.escalate_vlm is True

    # 4. Hallucinated repetition loop prevention
    repeated_text = "\n".join(["Father Name: NANPI DAS"] * 6)
    loop_rep = detect_repetition_loop_deterministic(repeated_text)
    assert loop_rep.loop_detected is True
    verified = gate.verify_ocr_output("GKEPD5429N\nSURUCHI DAS", vlm_text=repeated_text)
    assert verified.loop_prevented is True
    assert verified.accepted is False

    # 5. SSRF guard rejects cloud metadata / RFC1918 targets cleanly
    monkeypatch.setenv("VAANISETU_DECISION_GATE_URL", "http://169.254.169.254/latest/meta-data")
    unsafe_gate = VaaniVerifyDecisionGate()
    assert unsafe_gate.sidecar_enabled is False

    # 6. Loopback 8012 mock sidecar callable is allowed cleanly
    calls: list[str] = []

    def _mock_sidecar(_bgr: np.ndarray) -> dict[str, Any]:
        calls.append("called")
        return {"rotation_deg": 180, "stamp_detected": True, "blank_skipped": False}

    local_gate = VaaniVerifyDecisionGate(
        sidecar_url="http://127.0.0.1:8012/v1/triage",
        sidecar_caller=_mock_sidecar,
    )
    assert local_gate.sidecar_enabled is True
    triage_out = local_gate.triage_page(upright, mode="image")
    assert calls == ["called"]
    assert triage_out.auto_rotated_deg == 180
    assert triage_out.stamp_detected is True


def test_indic_roll_reconciler_serial_gap_positional_id_repair_and_gender() -> None:
    decomposed = "र" + "म\u0947" + "श"
    assert normalize_indic_nfc(decomposed) == "रमेश"
    assert canonicalize_indic_gender("पु०") == "Male"
    assert canonicalize_indic_gender("महिला") == "Female"
    assert canonicalize_indic_gender("பெண்") == "Female"
    assert canonicalize_indic_gender("పురుషుడు") == "Male"

    assert repair_positional_epic_or_pan("GKEPD5429N", kind="pan") == "GKEPD5429N"
    assert repair_positional_epic_or_pan("0KEPDS429N", kind="pan") == "OKEPD5429N"
    assert repair_positional_epic_or_pan("ABC1Z34O67", kind="epic") == "ABC1234067"

    page1_recs = [
        {"serial_no": s, "name": f"मतदाता {s}", "id_no": f"ABC1Z34O{s:02d}", "gender": "पु०"}
        for s in range(1, 15)
    ]
    page2_recs = [
        {
            "serial_no": s,
            "name": "=CMD|'/c calc'!A0" if s == 16 else f"मतदाता {s}",
            "id_no": f"0KEPDS4{s:02d}N" if s == 17 else f"XYZ{s:07d}",
            "gender": "महिला",
        }
        for s in range(16, 31)
    ]
    report = reconcile_multi_page_serial_records(
        [{"page": 1, "records": page1_recs}, {"page": 2, "records": page2_recs}]
    )
    assert report["total_expected"] == 30
    assert report["total_extracted"] == 29
    assert report["completeness_pct"] < 100.0
    assert any(item["serial_no"] == 15 for item in report["missing_serials"])
    # CSV formula injection must be neutralized with leading apostrophe
    assert "'=CMD" in report["csv"]
    assert "\n=CMD" not in report["csv"]
    assert report["records"][0]["id_no"].startswith("ABC12340")


def test_document_ai_and_qvision_vaani_verify_integration_low_dpi_and_krutidev_pdf(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "cats.db"))

    # 1. KrutiDev Mojibake PDF must trigger mojibake_rescued=True and rescue optical OCR text
    import fitz  # noqa: PLC0415

    pdf_doc = fitz.open()
    pg = pdf_doc.new_page(width=595, height=420)
    pg.insert_text((40, 60), "ekrk dk uke % lhrk nsoh", fontsize=12)
    pg.insert_text((40, 82), "firk dk uke % jke yky dzekad 15 okMZ 12", fontsize=12)
    pg.insert_text((40, 104), "uxj fuxe tkfr irk", fontsize=12)
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    def _mock_ocr(self: Any, image: Image.Image, *, page: int = 1, already_enhanced: bool = False):
        _ = (image, already_enhanced)
        boxes = [
            {
                "bbox": [0.08, 0.12, 0.55, 0.18],
                "text": "GKEPD5429N",
                "confidence": 0.96,
                "page": page,
            },
            {
                "bbox": [0.08, 0.22, 0.58, 0.28],
                "text": "SURUCHI DAS",
                "confidence": 0.95,
                "page": page,
            },
            {
                "bbox": [0.08, 0.32, 0.65, 0.38],
                "text": "Father's Name: NANPI DAS",
                "confidence": 0.94,
                "page": page,
            },
            {
                "bbox": [0.08, 0.42, 0.45, 0.48],
                "text": "01/02/1960",
                "confidence": 0.96,
                "page": page,
            },
        ]
        return "\n".join(b["text"] for b in boxes), "rtx_cuda_rapidocr", boxes

    monkeypatch.setattr(DocumentAIProcessor, "_run_ocr_with_boxes", _mock_ocr)
    proc = DocumentAIProcessor(
        vlm_caller=lambda _im, _cat: {
            "text": "GKEPD5429N\nSURUCHI DAS\nFather's Name: NANPI DAS\n01/02/1960",
            "vlm_fields": {
                "pan_number": "GKEPD5429N",
                "holder_name": "SURUCHI DAS",
                "father_name": "NANPI DAS",
                "dob": "01/02/1960",
            },
            "engine_used": "glm_ocr_http",
        }
    )

    kruti_res = proc.process_document(
        data=pdf_bytes, filename="legacy_krutidev.pdf", redact_pii=False
    )
    assert kruti_res.image_quality.get("mojibake_rescued") is True
    assert kruti_res.extracted_data.get("pan_number") == "GKEPD5429N"

    # 2. Low-DPI (15 DPI) parity across Document AI + Q-Vision with Vaani-Verify telemetry
    pan_15 = _make_letterboxed_pan_bytes(dpi=15)
    doc_15 = proc.process_document(
        data=pan_15, filename="pan_15dpi.jpg", domain="id_kyc", redact_pii=False
    )
    assert doc_15.extracted_data.get("holder_name") == "SURUCHI DAS"
    assert doc_15.image_quality.get("verify_gate") == "Vaani-Verify™"

    qv_15 = sanitize_public_payload(
        run_unified_qvision_extraction(
            image_bytes=pan_15,
            filename="pan_15dpi.jpg",
            doc_processor=proc,
            translate_enabled=False,
            redact_pii=False,
        )
    )
    assert qv_15["verify_gate"] == "Vaani-Verify™"
    assert qv_15["extracted_data"].get("pan_number") == "GKEPD5429N"
    assert qv_15["extracted_data"].get("holder_name") == "SURUCHI DAS"
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(json.dumps(qv_15))

    # 3. POST /v1/documents/reconcile-batch enforces origin guard & 0 B disk
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        spoof = client.post(
            "/v1/documents/reconcile-batch",
            json={"pages": [{"page": 1, "records": [{"serial_no": 1, "name": "Asha"}]}]},
            headers={"Origin": "https://evil-attacker.example"},
        )
        assert spoof.status_code == 403

        ok = client.post(
            "/v1/documents/reconcile-batch",
            json={
                "pages": [
                    {
                        "page": 1,
                        "records": [
                            {
                                "serial_no": 1,
                                "name": "रमेश कुमार",
                                "id_no": "ABC1Z34O67",
                                "gender": "पु०",
                            },
                            {
                                "serial_no": 3,
                                "name": "सीता देवी",
                                "id_no": "XYZ1234567",
                                "gender": "महिला",
                            },
                        ],
                    }
                ]
            },
            headers=PUBLIC_PROXY_HEADERS,
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["bytes_stored_on_disk"] == 0
        assert body["verify_gate"] == "Vaani-Verify™"
        assert [m["serial_no"] for m in body["missing_serials"]] == [2]
        assert not FORBIDDEN_PUBLIC_LEAK_RE.search(json.dumps(body))


def test_zero_public_leak_across_mcp_worker_manifest_and_api_surfaces() -> None:
    scrubbed = sanitize_public_text(
        "Running flide ocr-decision-0.8b via paddleocr and bodhan on http://127.0.0.1:8000"
    )
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(scrubbed), scrubbed

    mcp_txt = (ROOT_DIR / "packages" / "vaanisetu-mcp" / "src" / "server.mjs").read_text(
        encoding="utf-8"
    )
    assert "RapidOCR" not in mcp_txt
    assert "Vaani-Vision™ Pro" in mcp_txt

    worker_txt = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").read_text(
        encoding="utf-8"
    )
    assert "Upstream RTX" not in worker_txt
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(worker_txt), worker_txt

    manifest = json.loads(
        (ROOT_DIR / "web_platform" / "public" / "assets" / "phase3_pack_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(manifest.get("packs", [])) == 17
    dumped_manifest = json.dumps(manifest)
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(dumped_manifest), dumped_manifest
    assert "ai4bharat" not in dumped_manifest.lower()

    for rel in (
        "web_platform/public/llms.txt",
        "web_platform/functions/_middleware.js",
        "web_platform/src/pages/DevelopersPage.tsx",
        "web_platform/src/components/SdkQuickstart.tsx",
        "web_platform/src/components/Navbar.tsx",
        "web_platform/src/components/Footer.tsx",
    ):
        txt = (ROOT_DIR / rel).read_text(encoding="utf-8")
        assert "trycloudflare" not in txt.lower(), rel
        assert "127.0.0.1:8000" not in txt, rel
        assert "26-gate" not in txt.lower(), rel
        assert "gate 19" not in txt.lower(), rel
        assert "o(1) hot paths" not in txt.lower(), rel
        if rel.endswith(("DevelopersPage.tsx", "Footer.tsx")):
            assert "Apache-2.0" not in txt, rel
