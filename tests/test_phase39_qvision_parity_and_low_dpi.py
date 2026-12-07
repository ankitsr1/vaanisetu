from __future__ import annotations

import io
import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api.smart_frame import create_smart_frame_router


def _make_letterboxed_pan_image_bytes(
    width: int = 1240,
    height: int = 2772,
    dpi: int = 20,
) -> bytes:
    """Create a synthetic letterboxed phone screenshot of a PAN card."""
    img = Image.new("RGB", (width, height), (12, 12, 12))
    draw = ImageDraw.Draw(img)
    # Status bar noise at top
    draw.text((40, 20), "10:53  3.00 KB/S  61  93%", fill=(220, 220, 220))
    # PAN card in middle
    card_x0, card_y0, card_x1, card_y1 = 120, 900, 1120, 1550
    draw.rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        fill=(205, 225, 240),
        outline=(40, 90, 140),
        width=4,
    )
    draw.text((160, 940), "INCOME TAX DEPARTMENT  GOVT. OF INDIA", fill=(20, 40, 80))
    draw.text((160, 1020), "Permanent Account Number Card", fill=(20, 40, 80))
    draw.text((160, 1080), "GKEPD5429N", fill=(10, 10, 10))
    draw.text((160, 1160), "Name: SURUCHI DAS", fill=(10, 10, 10))
    draw.text((160, 1240), "Father's Name: NANPI DAS", fill=(10, 10, 10))
    draw.text((160, 1320), "Date of Birth: 01/02/1960", fill=(10, 10, 10))
    # Watermark at bottom
    draw.text((60, height - 80), "REDMI NOTE 5 PRO", fill=(210, 210, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", dpi=(dpi, dpi), quality=90)
    return buf.getvalue()


class _FakeSecurityPolicy:
    def enforce_http_guard(self, request: Any, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True}

    def validate_session_or_raise(self, session_id: str) -> None:
        return None


class _FakeRateLimiter:
    def check(self, key: str) -> None:
        return None


class _FakeSessionGuard:
    def validate(self, session_id: str) -> None:
        return None


class _FakeToneAdapter:
    def adapt(self, text: str, **kwargs: Any) -> str:
        return text


class _FakeGateway:
    async def translate_text(
        self, text: str, src_lang: str, target_lang: str, **kwargs: Any
    ) -> dict[str, Any]:
        return {"output_text": f"[{target_lang}] {text}", "engine": "fake-nmt"}


class _FakeRuntime:
    pass


def _build_test_app() -> FastAPI:
    import asyncio

    app = FastAPI()
    router = create_smart_frame_router(
        runtime_getter=lambda: _FakeRuntime(),
        gateway=_FakeGateway(),
        resolver=None,
        security_policy=_FakeSecurityPolicy(),
        tone_adapter=_FakeToneAdapter(),
        gpu_semaphore=asyncio.Semaphore(2),
        rate_limiter=_FakeRateLimiter(),
        session_guard=_FakeSessionGuard(),
    )
    app.include_router(router)
    return app


def test_qvision_bridge_letterboxed_pan_and_no_control_panel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.pipeline import smart_frame_vision_bridge as bridge

    def _fake_ocr(img: Image.Image) -> list[dict[str, Any]]:
        return [
            {"text": "10:53", "confidence": 0.91, "bbox": [40, 10, 120, 40]},
            {"text": "REDMI NOTE 5 PRO", "confidence": 0.95, "bbox": [40, 960, 340, 990]},
            {"text": "INCOME TAX DEPARTMENT", "confidence": 0.97, "bbox": [160, 120, 640, 160]},
            {"text": "GKEPD5429N", "confidence": 0.99, "bbox": [160, 220, 420, 260]},
            {"text": "SURUCHI DAS", "confidence": 0.98, "bbox": [160, 300, 440, 340]},
            {"text": "NANPI DAS", "confidence": 0.97, "bbox": [160, 380, 420, 420]},
            {"text": "01/02/1960", "confidence": 0.98, "bbox": [160, 460, 380, 500]},
        ]

    monkeypatch.setattr(bridge, "run_rapidocr_on_image", _fake_ocr, raising=False)
    raw = _make_letterboxed_pan_image_bytes(dpi=20)
    res = bridge.run_unified_qvision_extraction(
        image_bytes=raw,
        filename="1000533904.jpg",
        scenario_id="industrial",
        target_lang="en",
        translate_enabled=False,
        pii_mask=False,
    )

    assert res["auto_cropped"] is True
    assert str(res.get("cropped_preview_b64", "")).startswith("data:image/")
    extracted = res["extracted_data"]
    assert extracted.get("pan_number") == "GKEPD5429N"
    assert extracted.get("holder_name") == "SURUCHI DAS"
    assert extracted.get("father_name") == "NANPI DAS"
    assert res["missing_fields"] == []
    clean = res["clean_plain_text"]
    assert "#" not in clean and "*" not in clean and "---" not in clean
    assert "REDMI NOTE 5 PRO" not in clean
    assert "10:53" not in clean
    labels = [str(obj.get("label", "")).lower() for obj in res.get("detected_objects", [])]
    assert all("control panel" not in lbl for lbl in labels)
    grounding = json.dumps(res.get("contextual_grounding", {})).lower()
    assert "415v" not in grounding and "lockout" not in grounding
    assert "gkepd5429n" in grounding or "suruchi das" in grounding or "pan" in grounding


@pytest.mark.parametrize("dpi", [15, 20, 30])
def test_qvision_low_dpi_matrix_pan(dpi: int, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.pipeline import smart_frame_vision_bridge as bridge

    monkeypatch.setattr(
        bridge,
        "run_rapidocr_on_image",
        lambda img: [
            {"text": "GKEPD5429N", "confidence": 0.99, "bbox": [100, 100, 300, 140]},
            {"text": "SURUCHI DAS", "confidence": 0.98, "bbox": [100, 160, 300, 200]},
            {"text": "NANPI DAS", "confidence": 0.97, "bbox": [100, 220, 300, 260]},
            {"text": "01/02/1960", "confidence": 0.96, "bbox": [100, 280, 300, 320]},
        ],
        raising=False,
    )
    raw = _make_letterboxed_pan_image_bytes(width=620, height=1200, dpi=dpi)
    res = bridge.run_unified_qvision_extraction(
        image_bytes=raw,
        filename=f"pan_{dpi}dpi.jpg",
        scenario_id="industrial",
        target_lang="ta",
        translate_enabled=False,
        pii_mask=False,
    )
    assert res["extracted_data"].get("pan_number") == "GKEPD5429N"
    assert res.get("low_dpi_enhanced") is True
    assert not str(res.get("clean_plain_text", "")).startswith("[ta]")


def test_qvision_stream_sse_and_bomb_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _build_test_app()
    client = TestClient(app)

    from backend.pipeline import smart_frame_vision_bridge as bridge

    monkeypatch.setattr(
        bridge,
        "run_rapidocr_on_image",
        lambda img: [
            {"text": "GKEPD5429N", "confidence": 0.99, "bbox": [100, 100, 300, 140]},
            {"text": "SURUCHI DAS", "confidence": 0.98, "bbox": [100, 160, 300, 200]},
            {"text": "NANPI DAS", "confidence": 0.97, "bbox": [100, 220, 300, 260]},
            {"text": "01/02/1960", "confidence": 0.96, "bbox": [100, 280, 300, 320]},
        ],
        raising=False,
    )

    raw = _make_letterboxed_pan_image_bytes(width=620, height=900, dpi=30)
    resp = client.post(
        "/api/v1/smart-frame/analyze-frame-stream",
        files={"image": ("1000533904.jpg", raw, "image/jpeg")},
        data={
            "scenario_id": "industrial",
            "target_lang": "en",
            "translate_enabled": "false",
            "pii_mask": "false",
        },
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert '"percent": 100' in resp.text or '"percent":100' in resp.text
    assert '"stage": "completed"' in resp.text or '"stage":"completed"' in resp.text

    # 24 MP decompression bomb guard -> 413
    bomb = Image.new("RGB", (6000, 5000), (255, 255, 255))
    bomb_buf = io.BytesIO()
    bomb.save(bomb_buf, format="PNG")
    resp_bomb = client.post(
        "/api/v1/smart-frame/analyze-frame-stream",
        files={"image": ("bomb.png", bomb_buf.getvalue(), "image/png")},
        data={"scenario_id": "industrial", "target_lang": "en"},
    )
    assert resp_bomb.status_code in (413, 415)
