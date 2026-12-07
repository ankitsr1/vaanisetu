"""Phase 37 defensive security hardening regression tests."""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import struct
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    DocumentValidationError,
    build_exported_document,
)
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    TTSChunk,
)
from backend.pipeline.smart_frame import SmartFrameValidationError, analyze_ar_frame
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from backend.security.guard import (
    MAX_WS_BINARY_FRAME_BYTES,
    MAX_WS_PER_IP_DEFAULT,
    MAX_WS_TEXT_FRAME_BYTES,
    SecurityPolicy,
)

ROOT_DIR = Path(__file__).resolve().parents[1]


class _StubASR(BaseASR):
    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        _ = (pcm16_bytes, sample_rate, voiced_duration_sec)
        return ASRResult(text="hello", lang=lang or "hi", confidence=0.98, asr_ms=2.0)

    def reset_session(self) -> None:
        return None


class _StubPunct(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _StubMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        return f"[ok] {text}"


class _StubTTS(BaseTTS):
    sample_rate = 24_000

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        _ = (text, tgt_lang, speaker, cancel_event)
        yield TTSChunk(
            pcm16_bytes=struct.pack("<640h", *([120] * 640)),
            sample_rate=24_000,
            is_final=True,
        )


def _make_stub_runtime() -> PipelineRuntime:
    return PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
        asr=_StubASR(),
        punctuator=_StubPunct(),
        mt=_StubMT(),
        tts=_StubTTS(),
    )


def _make_1bit_png(width: int, height: int) -> bytes:
    """Create a tiny compressed PNG with large dimensions in RAM."""
    im = Image.new("1", (width, height), 0)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _node_run(script: str) -> dict[str, object]:
    """Execute an ES module snippet via Node cleanly and decode JSON stdout."""
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("Node.js unavailable in test environment")
    proc = subprocess.run(
        [node_exe, "--input-type=module", "-e", script],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0, f"Node probe failed: {proc.stderr or proc.stdout}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_html_export_sanitizes_xss_payloads_and_adds_csp() -> None:
    malicious_html = (
        "<p>Clinical Summary</p>"
        '<img src=x onerror="alert(1)">'
        "<svg onload=alert(1)></svg>"
        '<a href="javascript:alert(1)">link</a>'
        "<script>window.pwn=1"
    )
    raw_bytes, out_name, mime = build_exported_document(
        export_format="html",
        filename="report",
        target_lang_code="hi",
        target_lang_name="Hindi",
        markdown_text="",
        html_text=malicious_html,
        doc_category="MEDICAL_OPD",
    )
    assert out_name.endswith(".print.html")
    assert "text/html" in mime
    rendered = raw_bytes.decode("utf-8")
    lowered = rendered.lower()
    assert "content-security-policy" in lowered
    assert "default-src 'none'" in lowered
    assert "Clinical Summary" in rendered
    for bad in ("onerror", "onload", "javascript:", "<script", "<svg", "<img"):
        assert bad not in lowered


def test_spreadsheet_export_neutralizes_formulas_in_xlsx_and_csv() -> None:
    xlsx_bytes, xlsx_name, _ = build_exported_document(
        export_format="xlsx",
        filename="ledger",
        target_lang_code="hi",
        target_lang_name="Hindi",
        markdown_text=(
            "## Table\n"
            "| Field | Value |\n"
            "| --- | --- |\n"
            "| =SUM(1,1) | +1234 |\n"
            "| @HOST | \t=CMD('calc') |\n"
        ),
        fields={
            "patient": "=HYPERLINK(\"http://evil.example\",\"click\")",
            "note": "\r-1+1",
        },
        doc_category="TAX_INVOICE",
    )
    assert xlsx_name.endswith(".xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (
                    f"Unexpected formula cell in {ws.title}: {cell.value!r}"
                )
                if isinstance(cell.value, str) and cell.value:
                    trimmed = cell.value.lstrip(" ")
                    if trimmed.startswith(("=", "+", "-", "@", "\t", "\r")):
                        pytest.fail(f"Unescaped spreadsheet formula trigger: {cell.value!r}")

    csv_bytes, csv_name, _ = build_exported_document(
        export_format="csv",
        filename="ledger",
        target_lang_code="hi",
        target_lang_name="Hindi",
        csv_text="Name,Formula\nAlice,=CMD|'/C calc'!A0\nBob,\t+1+1\n",
        doc_category="TAX_INVOICE",
    )
    assert csv_name.endswith(".csv")
    parsed_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert parsed_rows[1][1].startswith("'")
    assert parsed_rows[2][1].startswith("'")


def test_image_pixel_bomb_rejected_before_rgb_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    # 6001 x 4001 = 24,010,001 pixels > 24M cap, well below Pillow warning limit
    bomb_png = _make_1bit_png(6001, 4001)
    wide_png = _make_1bit_png(10001, 8)

    proc = DocumentAIProcessor()
    for payload, fname in ((bomb_png, "bomb.png"), (wide_png, "wide.png")):
        with pytest.raises(DocumentValidationError) as doc_exc:
            proc.process_document(data=payload, filename=fname, target_lang="hi")
        assert doc_exc.value.status_code == 413

        with pytest.raises(SmartFrameValidationError) as sf_exc:
            analyze_ar_frame(payload, filename=fname, target_lang="hi")
        assert sf_exc.value.status_code == 413

    app = create_app(runtime=_make_stub_runtime(), security_policy=SecurityPolicy())
    with TestClient(app) as client:
        resp_doc = client.post(
            "/v1/documents/process",
            files={"file": ("bomb.png", bomb_png, "image/png")},
            data={"target_lang": "hi"},
        )
        assert resp_doc.status_code == 413

        resp_sf = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("bomb.png", bomb_png, "image/png")},
            data={"target_lang": "hi"},
        )
        assert resp_sf.status_code == 413


def test_extract_client_ip_and_require_origin_across_all_routers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    req_mapped = SimpleNamespace(
        client=SimpleNamespace(host="::ffff:127.0.0.1"),
        headers={"cf-connecting-ip": "203.0.113.9"},
    )
    assert SecurityPolicy.extract_client_ip(req_mapped) == "203.0.113.9"

    req_bad_hdr = SimpleNamespace(
        client=SimpleNamespace(host="::ffff:127.0.0.1"),
        headers={"cf-connecting-ip": "not-an-ip!!<script>"},
    )
    assert SecurityPolicy.extract_client_ip(req_bad_hdr) == "127.0.0.1"

    req_untrusted_peer = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.7"),
        headers={"x-forwarded-for": "127.0.0.1"},
    )
    assert SecurityPolicy.extract_client_ip(req_untrusted_peer) == "198.51.100.7"

    sec = SecurityPolicy(api_key="test-sec-key", require_origin=True)
    app = create_app(runtime=_make_stub_runtime(), security_policy=sec)
    auth_hdr = {"X-API-Key": "test-sec-key"}
    origin_hdr = {"X-API-Key": "test-sec-key", "Origin": "https://vaanisetu.pages.dev"}

    with TestClient(app) as client:
        checks = [
            ("POST", "/v1/documents/export", {"export_format": "md", "markdown": "hello"}),
            ("GET", "/api/v1/agents", None),
            ("GET", "/api/v1/studio/voices", None),
            (
                "POST",
                "/api/v1/smart-frame/agent-mesh",
                {"question": "hello", "target_lang": "hi"},
            ),
            ("GET", "/api/v1/user/speech-preferences", None),
            (
                "POST",
                "/v1/feedback/preference",
                {
                    "src_lang": "hi",
                    "tgt_lang": "ta",
                    "asr_text": "hello",
                    "mt_text": "vanakkam",
                    "rating": "up",
                },
            ),
            ("GET", "/api/v1/rooms/VS-NONEXIST", None),
        ]
        for method, path, body in checks:
            r_no_origin = client.request(method, path, headers=auth_hdr, json=body)
            assert r_no_origin.status_code == 403, f"Expected 403 without Origin on {path}"

            r_with_origin = client.request(method, path, headers=origin_hdr, json=body)
            assert r_with_origin.status_code in (200, 404), (
                f"Expected 200/404 with valid Origin on {path}, got {r_with_origin.status_code}"
            )


def test_bridge_rooms_and_voice_agent_ws_hardening(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    sec = SecurityPolicy(api_key="room-sec-key", require_origin=False)
    app = create_app(runtime=_make_stub_runtime(), security_policy=sec)
    hdr = {"X-API-Key": "room-sec-key"}

    with TestClient(app) as client:
        created = client.post("/api/v1/rooms", headers=hdr, json={"title": "Sec Audit Room"})
        assert created.status_code == 200
        room_code = created.json()["room_code"]

        unauth_status = client.get(f"/api/v1/rooms/{room_code}")
        assert unauth_status.status_code == 401

        auth_status = client.get(f"/api/v1/rooms/{room_code}", headers=hdr)
        assert auth_status.status_code == 200

        agent_resp = client.post(
            "/api/v1/agents",
            headers=hdr,
            json={
                "name": "Audit Agent",
                "domain": "general",
                "default_language": "hi",
                "hometown": "Delhi",
                "voice_persona": "charvi",
                "system_prompt": "Assist callers safely and concisely.",
            },
        )
        assert agent_resp.status_code == 200
        agent_id = agent_resp.json()["agent"]["agent_id"]

        # Bridge room WS per-IP admission cap across rooms (8 sockets max per IP)
        created_2 = client.post("/api/v1/rooms", headers=hdr, json={"title": "Sec Audit Room 2"})
        assert created_2.status_code == 200
        room_code_2 = created_2.json()["room_code"]

        open_room_sockets = []
        try:
            for idx in range(4):
                for rc in (room_code, room_code_2):
                    ws = client.websocket_connect(
                        f"/api/v1/rooms/{rc}/ws?name=User{idx}&lang=hi&api_key=room-sec-key"
                    )
                    ws.__enter__()
                    open_room_sockets.append(ws)
                    ws.receive_json()

            extra_rejected = False
            try:
                with client.websocket_connect(
                    f"/api/v1/rooms/{room_code_2}/ws?name=Overflow&lang=hi&api_key=room-sec-key"
                ) as extra_ws:
                    extra_ws.receive_json()
            except Exception:  # noqa: BLE001
                extra_rejected = True
            assert extra_rejected, "Expected room WS over per-IP cap to close cleanly"
        finally:
            for ws in open_room_sockets:
                ws.__exit__(None, None, None)

        # Voice agent call WS per-IP admission cap + oversized frame rejection (1009)
        from starlette.websockets import WebSocketDisconnect

        def _recv_error_or_1009(ws: object) -> None:
            for _ in range(32):
                try:
                    msg = ws.receive()  # type: ignore[attr-defined]
                except WebSocketDisconnect as exc:
                    assert exc.code == 1009
                    return
                if msg.get("type") == "websocket.close":
                    assert msg.get("code") == 1009
                    return
                raw_t = msg.get("text")
                if isinstance(raw_t, str):
                    ev = json.loads(raw_t)
                    if ev.get("type") == "error":
                        return
            pytest.fail("Expected error event or WS 1009 close for oversized frame")

        open_call_sockets = []
        try:
            for _ in range(MAX_WS_PER_IP_DEFAULT):
                ws = client.websocket_connect(
                    f"/api/v1/agents/{agent_id}/call?api_key=room-sec-key"
                )
                ws.__enter__()
                open_call_sockets.append(ws)
                ready = ws.receive_json()
                assert ready["type"] == "call_ready"

            overflow_rejected = False
            try:
                with client.websocket_connect(
                    f"/api/v1/agents/{agent_id}/call?api_key=room-sec-key"
                ) as extra_call:
                    extra_call.receive_json()
            except Exception:  # noqa: BLE001
                overflow_rejected = True
            assert overflow_rejected, "Expected agent call WS over per-IP cap to close cleanly"
        finally:
            for ws in open_call_sockets:
                try:
                    ws.send_json({"type": "hangup"})
                except Exception:  # noqa: BLE001
                    pass
                ws.__exit__(None, None, None)
            time.sleep(0.05)

        with client.websocket_connect(
            f"/api/v1/agents/{agent_id}/call?api_key=room-sec-key"
        ) as ws:
            ready = ws.receive_json()
            assert ready["type"] == "call_ready"
            ws.send_bytes(b"\x00" * (MAX_WS_BINARY_FRAME_BYTES + 1))
            _recv_error_or_1009(ws)

        with client.websocket_connect(
            f"/api/v1/agents/{agent_id}/call?api_key=room-sec-key"
        ) as ws:
            ready = ws.receive_json()
            assert ready["type"] == "call_ready"
            ws.send_text("A" * (MAX_WS_TEXT_FRAME_BYTES + 1))
            _recv_error_or_1009(ws)

        # CSV export safe Content-Disposition filename
        csv_resp = client.get(
            "/api/v1/campaigns/camp_audit_id/executions.csv",
            headers=hdr,
        )
        assert csv_resp.status_code in (200, 404)


def test_mcp_server_blocks_secret_files_symlinks_and_plaintext_remote_url(tmp_path: Path) -> None:
    mcp_uri = (ROOT_DIR / "packages" / "vaanisetu-mcp" / "src" / "server.mjs").as_uri()
    env_secret = tmp_path / ".env"
    env_secret.write_text("HF_TOKEN=secret\n", encoding="utf-8")
    pem_secret = tmp_path / "private.pem"
    pem_secret.write_text("placeholder-pem-material-for-extension-block-test\n", encoding="utf-8")

    symlink_img = tmp_path / "link.png"
    link_created = False
    try:
        os.symlink(env_secret, symlink_img)
        link_created = True
    except OSError:
        link_created = False

    js_probe = (
        f"import {{ resolveApiUrl, callTool }} from {json.dumps(mcp_uri)};"
        "let plaintextErr = '';"
        "try { resolveApiUrl({ VAANISETU_API_URL: 'http://evil.example.com:8000' }); } "
        "catch (e) { plaintextErr = e.message; }"
        "const loopbackOk = resolveApiUrl({ VAANISETU_API_URL: 'http://127.0.0.1:8000' });"
        "const envP = " + json.dumps(str(env_secret)) + ";"
        "const pemP = " + json.dumps(str(pem_secret)) + ";"
        "const symP = " + json.dumps(str(symlink_img)) + ";"
        "let envBlocked = '';"
        "try { await callTool('vaanisetu_process_document', { file_path: envP }); } "
        "catch (e) { envBlocked = e.message; }"
        "let pemBlocked = '';"
        "try { await callTool('vaanisetu_process_document', { file_path: pemP }); } "
        "catch (e) { pemBlocked = e.message; }"
        "let symlinkBlocked = '';"
        + (
            "try { await callTool('vaanisetu_process_document', { file_path: symP }); } "
            "catch (e) { symlinkBlocked = e.message; }"
            if link_created
            else ""
        )
        + "console.log(JSON.stringify("
        "{ plaintextErr, loopbackOk, envBlocked, pemBlocked, symlinkBlocked }"
        "));"
    )
    data = _node_run(js_probe)
    assert data["plaintextErr"], "Expected remote plaintext http:// backend URL to be rejected"
    assert data["loopbackOk"] == "http://127.0.0.1:8000"
    assert "blocked" in str(data["envBlocked"]).lower()
    assert "blocked" in str(data["pemBlocked"]).lower() or "extension" in str(
        data["pemBlocked"]
    ).lower()
    if link_created:
        assert "symlink" in str(data["symlinkBlocked"]).lower()


def test_cf_worker_and_runtime_config_block_trailing_dot_and_ipv4_mapped_ipv6() -> None:
    worker_uri = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").as_uri()
    runtime_uri = (ROOT_DIR / "web_platform" / "functions" / "runtime-config.json.js").as_uri()

    js_probe = (
        f"import {{ resolveUpstreamBase }} from {json.dumps(worker_uri)};"
        f"import {{ onRequestGet, sanitizeBackendWsUrl }} from {json.dumps(runtime_uri)};"
        "const kvFor = (val) => ("
        "{ VAANISETU_RUNTIME: { get: async (k) => (k === 'active_backend_ws' ? val : null) } }"
        ");"
        "const badUrls = ["
        "  'https://localhost./',"
        "  'https://sub.localhost/',"
        "  'https://metadata.google.internal./',"
        "  'https://[::ffff:169.254.169.254]/',"
        "  'https://[::ffff:127.0.0.1]/',"
        "  'https://[::ffff:7f00:1]/',"
        "];"
        "const workerResults = badUrls.map((u) => resolveUpstreamBase(u, 'gw.workers.dev'));"
        "const sanitizeResults = badUrls.map((u) => sanitizeBackendWsUrl(u));"
        "const pagesResults = [];"
        "const cfgReq = 'https://vaanisetu.pages.dev/runtime-config.json';"
        "for (const u of badUrls) {"
        "  const res = await onRequestGet({ request: new Request(cfgReq), env: kvFor(u) });"
        "  const body = await res.json();"
        "  pagesResults.push(body.backend_ws);"
        "}"
        "console.log(JSON.stringify({ workerResults, sanitizeResults, pagesResults }));"
    )
    data = _node_run(js_probe)
    assert all(val == "" for val in data["workerResults"]), data["workerResults"]
    assert all(val == "" for val in data["sanitizeResults"]), data["sanitizeResults"]
    assert all(val in (None, "") for val in data["pagesResults"]), data["pagesResults"]
