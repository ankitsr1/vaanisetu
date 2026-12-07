"""Phase 36 tests: O(1) /health RTT + Server-Timing, Ollama keep-alive, and 15-30 DPI robustness."""

from __future__ import annotations

import io
import json
import sqlite3
import time
import urllib.request
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api.ws_stream import create_app
from backend.core.daemon_health import DaemonHealthSupervisor
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.storage.category_store import DocumentCategoryStore
from backend.storage.sqlite_store import VaaniStateStore

ROOT_DIR = Path(__file__).resolve().parents[1]


def _make_low_dpi_pan_bytes(width: int, height: int, *, letterbox: bool = False) -> bytes:
    """Synthesize an in-memory PAN-like image at 15-30 DPI dimensions or black-bar screenshot."""
    card = Image.new("RGB", (max(120, width), max(75, height)), (158, 203, 232))
    draw = ImageDraw.Draw(card)
    draw.rectangle([4, 4, card.width - 5, card.height - 5], outline=(32, 90, 145), width=1)
    draw.text((10, 8), "INCOME TAX DEPARTMENT GOVT OF INDIA", fill=(20, 35, 65))
    draw.text((10, 22), "GKEPD5429N", fill=(10, 20, 40))
    draw.text((10, 36), "Name SURUCHI DAS", fill=(15, 25, 45))
    draw.text((10, 48), "Father's Name NANPI DAS", fill=(15, 25, 45))
    draw.text((10, 60), "01/02/1960", fill=(15, 25, 45))

    if letterbox:
        canvas = Image.new("RGB", (620, 1386), (0, 0, 0))
        scaled_card = card.resize((520, 340))
        canvas.paste(scaled_card, (50, 520))
        d2 = ImageDraw.Draw(canvas)
        d2.text((70, 960), "REDMI NOTE 5 PRO", fill=(235, 235, 235))
        target = canvas
    else:
        target = card

    buf = io.BytesIO()
    target.save(buf, format="PNG")
    return buf.getvalue()


def test_health_is_o1_nonblocking_with_server_timing_and_ollama_warm(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "categories.db"))

    recorded_payloads: list[dict[str, object]] = []

    class _FakeResp:
        status = 200

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"done":true}'

    def _fake_urlopen(req: urllib.request.Request, timeout: float = 4.0) -> _FakeResp:
        assert timeout > 0
        recorded_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    app = create_app(runtime=build_mock_runtime())
    status_calls: list[int] = []
    orig_status = VaaniStateStore.status
    monkeypatch.setattr(
        VaaniStateStore,
        "status",
        lambda self: (status_calls.append(1), orig_status(self))[1],
    )

    with TestClient(app) as client:
        t0 = time.perf_counter()
        res1 = client.get("/health")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert res1.status_code == 200
        assert elapsed_ms < 250.0
        assert status_calls == [], "/health must use status_fast(), not SQLite SELECT COUNT(*)"
        assert "app;dur=" in res1.headers.get("Server-Timing", "")
        assert "Server-Timing" in res1.headers.get("Access-Control-Expose-Headers", "")
        assert "no-store" in res1.headers.get("Cache-Control", "")
        body1 = res1.json()
        assert body1["ollama_warm"] is False
        assert body1["persistence"]["audio_bytes_persisted"] == 0
        assert body1["daemon"]["keep_alive"] == "30m"

        app.state.daemon_supervisor.warm_ollama_once(timeout_sec=1.0)
        assert recorded_payloads == [
            {
                "model": "glm-ocr:q8_0",
                "prompt": "",
                "keep_alive": "30m",
                "stream": False,
            }
        ]
        res2 = client.get("/health")
        body2 = res2.json()
        assert body2["ollama_warm"] is True
        assert body2["daemon"]["keepalive_pings"] == 1


def test_daemon_health_supervisor_keepalive_and_offline_safety(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("VAANISETU_GLM_OCR_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("OLLAMA_KEEP_ALIVE", "30m")

    sup = DaemonHealthSupervisor(interval_sec=60.0)
    assert sup.ollama_url == "http://127.0.0.1:11434"
    assert sup.keep_alive == "30m"

    def _raise_refused(*_args: object, **_kwargs: object) -> object:
        raise OSError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _raise_refused)
    snap = sup.warm_ollama_once(timeout_sec=0.5)
    assert snap["ollama_warm"] is False
    assert snap["last_ping_ok"] is False
    assert snap["keepalive_pings"] == 1
    assert "Connection refused" in str(snap["last_error"])

    assert sup.start_background_keepalive(warm_immediately=True) is True
    assert sup.start_background_keepalive(warm_immediately=False) is False
    time.sleep(0.05)
    assert sup.get_o1_snapshot()["background_active"] is True
    sup.stop(timeout_sec=1.0)
    assert sup.get_o1_snapshot()["background_active"] is False

    # Mock profile must never start background keepalive threads even when flag is set
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "mock_state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "mock_cats.db"))
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    monkeypatch.setenv("VAANISETU_ENABLE_OLLAMA_KEEPALIVE", "1")
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app):
        assert app.state.daemon_supervisor.get_o1_snapshot()["background_active"] is False


def test_low_dpi_15_20_30_pan_extract_and_dynamic_category_persistence(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "state.db"))
    cats_db = tmp_path / "cats.db"
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(cats_db))

    cat_store = DocumentCategoryStore(db_path=cats_db)
    app = create_app(runtime=build_mock_runtime(), category_store=cat_store)
    with TestClient(app) as client:
        cases = (
            (128, 82, False),
            (170, 108, False),
            (255, 162, False),
            (255, 162, True),
        )
        for w, h, letterbox in cases:
            png_bytes = _make_low_dpi_pan_bytes(w, h, letterbox=letterbox)
            resp = client.post(
                "/v1/documents/extract",
                files={"file": (f"pan_{w}x{h}_{int(letterbox)}.png", png_bytes, "image/png")},
                data={"target_lang": "hi", "redact_pii": "false", "force_auto_crop": "true"},
            )
            assert resp.status_code == 200, resp.text
            payload = resp.json()
            assert payload["bytes_stored_on_disk"] == 0
            assert payload["redacted_pii"] is False
            iq = payload.get("image_quality") or {}
            if not letterbox:
                assert iq.get("low_dpi_detected") is True
                assert float(iq.get("upscale_factor") or 0) > 1.0
                dpi_note = str(payload.get("low_dpi_note") or iq.get("low_dpi_note") or "")
                assert "DPI" in dpi_note
            else:
                assert iq.get("auto_cropped") is True or iq.get("was_auto_cropped") is True

        # General Document fallback must never persist into SQLite categories
        rec, created = cat_store.resolve_or_create_category("General Document")
        assert rec.slug == "general_document"
        assert created is False

        # Dynamic new category creation persists across store reload in SQLite WAL
        dl_rec, dl_new = cat_store.resolve_or_create_category(
            "Driving License", ["dl_number", "holder_name"]
        )
        assert dl_new is True
        assert dl_rec.label == "Driving License"

    reopened = DocumentCategoryStore(db_path=cats_db)
    try:
        labels = [c["label"] for c in reopened.list_categories()]
        assert "Driving License" in labels
        assert "General Document" not in labels
    finally:
        reopened.close()

    with sqlite3.connect(cats_db) as conn:
        rows = conn.execute(
            "SELECT slug FROM document_categories WHERE slug = 'general_document'"
        ).fetchall()
        assert rows == []


def test_worker_cors_server_timing_and_daemon_scripts_hardened() -> None:
    worker_js = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").read_text(
        encoding="utf-8"
    )
    assert "Access-Control-Expose-Headers" in worker_js
    assert "Server-Timing" in worker_js

    bat_raw = (ROOT_DIR / "start_vaanisetu_gpu.bat").read_bytes()
    assert b"\r\n" in bat_raw and b"\n" not in bat_raw.replace(b"\r\n", b"")
    bat_text = bat_raw.decode("utf-8")
    assert "OLLAMA_KEEP_ALIVE=30m" in bat_text
    assert "VAANISETU_ENABLE_OLLAMA_KEEPALIVE=1" in bat_text

    vc_ps1 = (ROOT_DIR / "scripts" / "start_vc_demo.ps1").read_text(encoding="utf-8")
    assert "OLLAMA_KEEP_ALIVE" in vc_ps1
    assert "VAANISETU_ENABLE_OLLAMA_KEEPALIVE" in vc_ps1
    assert "keep_alive" in vc_ps1
    assert "$IsQuickTunnel" in vc_ps1
    assert "Publish-VaaniSetuKvBackend -TargetWsUrl $WsUrl" in vc_ps1
