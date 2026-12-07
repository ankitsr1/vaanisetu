"""Phase 39 tests: Q-Vision AI full Document-AI parity, low-DPI matrix, SSE & security."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api.smart_frame import create_smart_frame_router
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.interfaces import BaseMT
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.pipeline.smart_frame_vision_bridge import run_unified_qvision_extraction
from backend.security.guard import SecurityPolicy
from backend.storage.category_store import DocumentCategoryStore


def _make_letterboxed_pan_image_bytes(
    width: int = 1240,
    height: int = 2772,
    dpi: int = 20,
) -> bytes:
    """Create a synthetic letterboxed phone screenshot (like 1000533904.jpg)."""
    img = Image.new("RGB", (width, height), (10, 10, 10))
    draw = ImageDraw.Draw(img)
    draw.text((40, 20), "10:53  3.00 KB/S  61  93%", fill=(220, 220, 220))
    card_x0 = int(width * 0.1)
    card_x1 = int(width * 0.9)
    card_y0 = int(height * 0.34)
    card_y1 = int(height * 0.62)
    draw.rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        fill=(182, 214, 238),
        outline=(40, 90, 140),
        width=4,
    )
    draw.text(
        (card_x0 + 30, card_y0 + 30),
        "INCOME TAX DEPARTMENT GOVT. OF INDIA",
        fill=(20, 40, 80),
    )
    draw.text((card_x0 + 30, card_y0 + 80), "GKEPD5429N", fill=(10, 10, 10))
    draw.text((card_x0 + 30, card_y0 + 130), "Name: SURUCHI DAS", fill=(10, 10, 10))
    draw.text((card_x0 + 30, card_y0 + 180), "Father's Name: NANPI DAS", fill=(10, 10, 10))
    draw.text((card_x0 + 30, card_y0 + 230), "Date of Birth: 01/02/1960", fill=(10, 10, 10))
    draw.text((60, height - 70), "REDMI NOTE 5 PRO", fill=(210, 210, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", dpi=(dpi, dpi), quality=90)
    img.close()
    return buf.getvalue()


def _make_card_image_bytes(
    *,
    width: int = 560,
    height: int = 360,
    dpi: int = 20,
    fill: tuple[int, int, int] = (232, 240, 250),
    label: str = "DOCUMENT CARD",
) -> bytes:
    img = Image.new("RGB", (width, height), fill)
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, width - 12, height - 12], outline=(24, 52, 92), width=3)
    draw.text((28, 36), label, fill=(15, 23, 42))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", dpi=(dpi, dpi), quality=90)
    img.close()
    return buf.getvalue()


class _FakeMT(BaseMT):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        self.calls.append((text, src_flores, tgt_flores))
        return f"[{tgt_flores}] {text}"


class _FakeRuntime:
    def __init__(self) -> None:
        self.mt = _FakeMT()
        self.tts = None


def _build_qvision_test_app(
    *,
    ocr_text: str,
    vlm_fields: dict[str, Any] | None = None,
    db_path: Path,
) -> tuple[FastAPI, _FakeRuntime]:
    runtime = _FakeRuntime()
    resolver = HometownResolver()
    tone = RegisterToneAdapter()
    vlm_cb = (
        (
            lambda _im, _cat: {
                "text": ocr_text,
                "vlm_fields": vlm_fields or {},
                "engine_used": "glm_ocr_http",
            }
        )
        if vlm_fields is not None
        else None
    )
    proc = DocumentAIProcessor(
        resolver=resolver,
        tone_adapter=tone,
        ocr_fn=lambda _im: (ocr_text, "rapidocr_onnx_test"),
        vlm_caller=vlm_cb,
    )
    store = DocumentCategoryStore(db_path=db_path)
    app = FastAPI()
    app.include_router(
        create_smart_frame_router(
            runtime_getter=lambda: runtime,
            gateway=InferenceGateway(runtime_getter=lambda: runtime),
            resolver=resolver,
            security_policy=SecurityPolicy(require_origin=False),
            tone_adapter=tone,
            gpu_semaphore=asyncio.Semaphore(2),
            doc_processor=proc,
            category_store=store,
        )
    )
    return app, runtime


def test_qvision_1000533904_letterbox_pan_parity(tmp_path: Path) -> None:
    noisy_ocr = "\n".join(
        [
            "10:53",
            "61 93%",
            "KB/S",
            "faArT",
            "INCOME TAX DEPARTMENT",
            "GOVT. OF INDIA",
            "Permanent Account Number Card",
            "GKEPD5429N",
            "Name",
            "SURUCHI DAS",
            "ne",
            "TT Father'sName",
            "NANPI DAS",
            "01/02/1960",
            "REDMI NOTE 5 PRO",
        ]
    )
    app, _ = _build_qvision_test_app(
        ocr_text=noisy_ocr,
        vlm_fields={
            "pan_number": "GKEPD5429N",
            "holder_name": "SURUCHI DAS",
            "father_name": "NANPI DAS",
            "date_of_birth": "01/02/1960",
        },
        db_path=tmp_path / "cats.db",
    )
    raw = _make_letterboxed_pan_image_bytes(width=1240, height=2772, dpi=20)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("1000533904.jpg", raw, "image/jpeg")},
            data={"scenario": "industrial", "target_lang": "en", "translate_enabled": "true"},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["bytes_stored_on_disk"] == 0
    assert body["was_auto_cropped"] is True
    assert str(body.get("cropped_preview_b64", "")).startswith("data:image/jpeg;base64,")

    ext = body["extracted_data"]
    assert ext["pan_number"] == "GKEPD5429N"
    assert ext["holder_name"] == "SURUCHI DAS"
    assert ext["father_name"] == "NANPI DAS"
    assert ext["date_of_birth"] == "01/02/1960"
    assert body["missing_fields"] == []

    clean_dump = body["clean_plain_text"] + "\n" + json.dumps(body["ocr_anchors"])
    for garbage in ("61 93%", "10:53", "KB/S", "faArT", "REDMI NOTE 5 PRO"):
        assert garbage not in clean_dump

    labels = [str(o.get("label", "")).lower() for o in body["objects"]]
    assert all("control panel" not in lbl and "control_panel" not in lbl for lbl in labels)
    assert "indian kyc id card" in labels

    grounding = str(body["contextual_grounding"]).lower()
    assert "415v" not in grounding
    assert "gkepd5429n" in grounding
    assert "suruchi das" in grounding


@pytest.mark.parametrize(
    ("doc_kind", "dpi", "ocr_text", "vlm_fields", "expected_cat", "id_key", "id_val"),
    [
        (
            "pan_card",
            15,
            (
                "INCOME TAX DEPARTMENT\nGKEPD5429N\n"
                "Name: SURUCHI DAS\nFather's Name: NANPI DAS\n01/02/1960"
            ),
            {
                "pan_number": "GKEPD5429N",
                "holder_name": "SURUCHI DAS",
                "father_name": "NANPI DAS",
                "date_of_birth": "01/02/1960",
            },
            "Aadhaar / PAN KYC",
            "pan_number",
            "GKEPD5429N",
        ),
        (
            "driving_license",
            20,
            (
                "UNION OF INDIA DRIVING LICENCE\nDL No: KA0120200012345\n"
                "Name: ARJUN MEHTA\nValid Till: 12/05/2035"
            ),
            {
                "dl_number": "KA0120200012345",
                "holder_name": "ARJUN MEHTA",
                "valid_till": "12/05/2035",
            },
            "Driving License",
            "dl_number",
            "KA0120200012345",
        ),
        (
            "indian_passport",
            30,
            (
                "REPUBLIC OF INDIA PASSPORT\nP<INDKUMAR<<ANANYA<<<<<<<<<<<<<<\n"
                "Passport No: Z4829104\nDate of Birth: 14/08/1994\nPlace of Issue: BENGALURU"
            ),
            {
                "passport_number": "Z4829104",
                "holder_name": "ANANYA KUMAR",
                "date_of_birth": "14/08/1994",
                "place_of_issue": "BENGALURU",
            },
            "Indian Passport",
            "passport_number",
            "Z4829104",
        ),
    ],
)
def test_qvision_low_dpi_multi_id_matrix_and_category_persistence(
    tmp_path: Path,
    doc_kind: str,
    dpi: int,
    ocr_text: str,
    vlm_fields: dict[str, Any],
    expected_cat: str,
    id_key: str,
    id_val: str,
) -> None:
    store = DocumentCategoryStore(db_path=tmp_path / "cats_matrix.db")
    resolver = HometownResolver()
    tone = RegisterToneAdapter()
    proc = DocumentAIProcessor(
        resolver=resolver,
        tone_adapter=tone,
        ocr_fn=lambda _im: (ocr_text, "rapidocr_onnx_test"),
        vlm_caller=lambda _im, _cat: {
            "text": ocr_text,
            "vlm_fields": vlm_fields,
            "engine_used": "glm_ocr_http",
        },
    )
    raw = _make_card_image_bytes(width=520, height=340, dpi=dpi, label=doc_kind.upper())
    res = run_unified_qvision_extraction(
        image_bytes=raw,
        filename=f"{doc_kind}_{dpi}dpi.jpg",
        scenario="industrial",
        doc_processor=proc,
        category_store=store,
        resolver=resolver,
        tone_adapter=tone,
        target_lang="en",
        translate_enabled=True,
        redact_pii=False,
    )
    assert res["low_dpi_enhanced"] is True
    assert res["extracted_data"][id_key] == id_val
    assert res["resolved_category"]["label"] == expected_cat
    if doc_kind == "driving_license":
        # father_name & date_of_birth omitted intentionally -> reported honestly in missing_fields
        assert "father_name" in res["missing_fields"]
        assert "date_of_birth" in res["missing_fields"]
    saved_labels = [c["label"] for c in store.list_categories()]
    assert expected_cat in saved_labels
    assert "General Document" not in saved_labels


def test_qvision_translate_toggle_sse_stream_and_security_guards(tmp_path: Path) -> None:
    pan_ocr = (
        "INCOME TAX DEPARTMENT\nGKEPD5429N\nName: SURUCHI DAS\n"
        "Father's Name: NANPI DAS\n01/02/1960"
    )
    app, runtime = _build_qvision_test_app(
        ocr_text=pan_ocr,
        vlm_fields={
            "pan_number": "GKEPD5429N",
            "holder_name": "SURUCHI DAS",
            "father_name": "NANPI DAS",
            "date_of_birth": "01/02/1960",
        },
        db_path=tmp_path / "cats_sse.db",
    )
    raw = _make_card_image_bytes(width=620, height=400, dpi=30, label="PAN")

    with TestClient(app) as client:
        # 1. translate_enabled=false skips MT even when target_lang="ta"
        r_off = client.post(
            "/api/v1/smart-frame/analyze-frame-stream",
            files={"file": ("pan.jpg", raw, "image/jpeg")},
            data={
                "scenario": "industrial",
                "target_lang": "ta",
                "translate_enabled": "false",
                "redact_pii": "false",
            },
        )
        assert r_off.status_code == 200
        assert "text/event-stream" in r_off.headers.get("content-type", "")
        assert '"percent": 100' in r_off.text
        assert '"stage": "completed"' in r_off.text
        assert "[tam_Taml]" not in r_off.text
        assert len(runtime.mt.calls) == 0

        # 2. translate_enabled=true translates cleanly into target_lang="ta"
        r_on = client.post(
            "/api/v1/smart-frame/analyze-frame-stream",
            files={"file": ("pan.jpg", raw, "image/jpeg")},
            data={
                "scenario": "industrial",
                "target_lang": "ta",
                "translate_enabled": "true",
                "redact_pii": "false",
            },
        )
        assert r_on.status_code == 200
        assert "[tam_Taml]" in r_on.text
        assert len(runtime.mt.calls) > 0

        # 3. 24 MP decompression bomb rejected with 413 on stream endpoint
        bomb = Image.new("1", (6001, 4001))
        bomb_buf = io.BytesIO()
        bomb.save(bomb_buf, format="PNG")
        bomb.close()
        r_bomb = client.post(
            "/api/v1/smart-frame/analyze-frame-stream",
            files={"file": ("bomb.png", bomb_buf.getvalue(), "image/png")},
            data={"target_lang": "en"},
        )
        assert r_bomb.status_code == 413

        # 4. Spoofed PDF bytes with .png extension rejected with 415
        r_spoof = client.post(
            "/api/v1/smart-frame/analyze-frame-stream",
            files={"file": ("spoof.png", b"%PDF-1.4\nFAKE_IMAGE", "image/png")},
            data={"target_lang": "en"},
        )
        assert r_spoof.status_code == 415
