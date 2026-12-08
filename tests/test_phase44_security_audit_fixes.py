"""Phase 44 cybersecurity audit regression tests (strict TDD verification)."""

from __future__ import annotations

import io
import json
import os
import shutil
import socket
import struct
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend.agents.agent_store import AgentStore
from backend.agents.telephony import CampaignManager
from backend.api import bridge_rooms as bridge_rooms_mod
from backend.api import smart_frame as smart_frame_api
from backend.api import voice_agents as voice_agents_api
from backend.api.bridge_rooms import BridgeRoomRegistry, RoomParticipant, create_bridge_rooms_router
from backend.api.smart_frame import create_smart_frame_router
from backend.api.voice_agents import create_voice_agents_router
from backend.api.ws_stream import create_app
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway, ModelRegistry
from backend.pipeline.audio_ingest import (
    AudioIngestError,
    _resample_float_mono,
    decode_audio_bytes_to_pcm16,
)
from backend.pipeline.document_ai import DocumentValidationError, _validate_ooxml_zip
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.security.guard import SecurityPolicy, is_safe_outbound_http_url
from backend.security.ip_stealth import (
    FORBIDDEN_PUBLIC_LEAK_RE,
    is_internal_diag_authorized,
    sanitize_public_text,
)
from backend.storage.sqlite_store import VaaniStateStore

ROOT_DIR = Path(__file__).resolve().parents[1]
ORIGIN_HEADER = {"Origin": "https://vaanisetu.pages.dev"}


def _node_run(script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js unavailable in test environment")
    kw: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "stdin": subprocess.DEVNULL,
        "timeout": 20,
        "check": False,
    }
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    proc = subprocess.run([node_bin, "--input-type=module", "-e", script], **kw)  # noqa: S603
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _build_malformed_wav_header(
    *,
    channels: int = 2,
    sample_rate: int = 48_000,
    bits_per_sample: int = 16,
    declared_data_bytes: int = 4_000_000_000,
    actual_payload: bytes = b"\x00" * 16,
) -> bytes:
    block_align = max(1, channels) * (bits_per_sample // 8)
    byte_rate = max(1, sample_rate) * block_align
    riff_chunk_size = 36 + len(actual_payload)
    hdr = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        min(0xFFFFFFFF, riff_chunk_size),
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        declared_data_bytes & 0xFFFFFFFF,
    )
    return hdr + actual_payload


def test_audio_ingest_rejects_spoofed_wav_header_and_resampling_oom() -> None:
    # Spoofed 4 GB WAV data chunk inside a 60-byte payload must fail fast (no readframes OOM)
    giant_wav = _build_malformed_wav_header(declared_data_bytes=2_000_000_000)
    with pytest.raises(AudioIngestError):
        decode_audio_bytes_to_pcm16(giant_wav, content_type="audio/wav", filename="bomb.wav")

    # Extreme low sample rate claiming 300 seconds of audio must fail duration check pre-decode
    long_low_rate_wav = _build_malformed_wav_header(
        channels=1,
        sample_rate=10,
        bits_per_sample=16,
        declared_data_bytes=6_000,
        actual_payload=b"\x00" * 6_000,
    )
    with pytest.raises(AudioIngestError):
        decode_audio_bytes_to_pcm16(
            long_low_rate_wav, content_type="audio/wav", filename="slow.wav"
        )

    # 3. Direct resampler amplification bomb check (1 Hz -> 16 kHz over 300k samples = 4.8B samples)
    with pytest.raises(AudioIngestError):
        _resample_float_mono(np.zeros(400_000, dtype=np.float32), src_rate=16, dst_rate=16_000)

    # 4. Excess channel count check
    too_many_channels = _build_malformed_wav_header(
        channels=128,
        sample_rate=16_000,
        bits_per_sample=16,
        declared_data_bytes=256,
        actual_payload=b"\x00" * 256,
    )
    with pytest.raises(AudioIngestError):
        decode_audio_bytes_to_pcm16(too_many_channels, content_type="audio/wav", filename="ch.wav")


def test_ooxml_zip_blocks_spoofed_file_size_bomb_and_path_traversal() -> None:
    # Craft valid DOCX shell whose word/document.xml decompresses to 22 MB of zeros,
    # then tamper both 32-bit uncompressed size fields in ZIP headers down to 1024 bytes.
    bomb_size = 22 * 1024 * 1024
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", b"0" * bomb_size)
    raw = bytearray(buf.getvalue())
    needle = struct.pack("<I", bomb_size)
    fake = struct.pack("<I", 1024)
    assert needle in raw
    spoofed_zip = bytes(raw).replace(needle, fake)

    with pytest.raises(DocumentValidationError) as exc_info:
        _validate_ooxml_zip(spoofed_zip, "word/document.xml")
    assert exc_info.value.status_code in {413, 415}

    with pytest.raises(DocumentValidationError) as over_exc:
        _validate_ooxml_zip(buf.getvalue(), "word/document.xml")
    assert over_exc.value.status_code == 413

    # Craft ZIP containing path traversal entry alongside valid required members
    trav_buf = io.BytesIO()
    with zipfile.ZipFile(trav_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("../escape.xml", "<x/>")
    with pytest.raises(DocumentValidationError):
        _validate_ooxml_zip(trav_buf.getvalue(), "word/document.xml")


def test_ssrf_guard_blocks_nat64_sitelocal_multicast_ipv4compat_and_dns_rebinding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked_urls = (
        "https://198.18.0.1:8000/v1/chat",
        "https://192.0.0.1:8000/v1/chat",
        "https://224.0.0.1:8000/v1/chat",
        "https://[64:ff9b::169.254.169.254]/latest/meta-data",
        "https://[64:ff9b:1::1]/v1/chat",
        "https://[fec0::1]/v1/chat",
        "https://[ff02::1]/v1/chat",
        "https://[::169.254.169.254]/latest/meta-data",
        "https://[::7f00:1]/v1/chat",
    )
    for url in blocked_urls:
        assert is_safe_outbound_http_url(url) is False, f"Expected SSRF block for {url}"

    # Loopback remains explicitly allowed
    assert is_safe_outbound_http_url("http://127.0.0.1:11434") is True
    assert is_safe_outbound_http_url("http://localhost:8000/api") is True
    assert is_safe_outbound_http_url("https://[::1]:8000/api") is True

    # DNS rebinding resolution to metadata / RFC1918 IP must be blocked
    def _rebind_getaddrinfo(
        host: str, port: object, *args: object, **kwargs: object
    ) -> list[tuple[Any, ...]]:
        _ = (port, args, kwargs)
        if host == "rebind.attacker.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", _rebind_getaddrinfo)
    assert is_safe_outbound_http_url("https://rebind.attacker.example/v1/chat") is False
    assert is_safe_outbound_http_url("https://api.vaanisetu.example.com/v1/chat") is True

    # Origin allowlist must not permit multi-level Pages subdomains
    policy = SecurityPolicy()
    assert policy.is_origin_allowed("https://evil.sub.vaanisetu.pages.dev") is False
    assert policy.is_origin_allowed("https://preview-44.vaanisetu.pages.dev") is True


def _fake_local_request(headers: dict[str, str]) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 54321),
    }
    return Request(scope)


def test_ip_stealth_blocks_alternate_proxy_headers_scrubs_paths_and_sanitizes_sse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Proxy-forwarded loopback requests must be rejected without the internal token
    for hdr_name, hdr_val in (
        ("x-real-ip", "8.8.8.8"),
        ("forwarded", "for=1.2.3.4"),
        ("true-client-ip", "8.8.4.4"),
        ("via", "1.1 cloudflare"),
    ):
        req = _fake_local_request({hdr_name: hdr_val})
        assert is_internal_diag_authorized(req) is False, f"Failed to block {hdr_name}"

    scrubbed = sanitize_public_text(
        r"Error in D:\Projects\Speechtospeech\backend\secret_cfg.py and /home/deploy/.env fault"
    )
    assert "D:\\Projects" not in scrubbed
    assert "Speechtospeech" not in scrubbed
    assert "/home/deploy" not in scrubbed

    app = create_app(runtime=build_mock_runtime(), security_policy=SecurityPolicy(api_key=""))
    with TestClient(app) as client:
        demo = client.get("/demo")
        assert demo.status_code == 200
        assert demo.headers.get("x-content-type-options") == "nosniff"
        assert demo.headers.get("x-frame-options") == "DENY"
        assert demo.headers.get("referrer-policy") == "no-referrer"
        assert "default-src" in (demo.headers.get("content-security-policy") or "")

    # Smart Frame SSE stream must never leak internal tracebacks or filesystem paths on 500
    def _boom(*_args: object, **_kwargs: object) -> dict[str, Any]:
        raise RuntimeError(r"C:\secret\weights.bin CUDA fault inside whisper-large-v3")

    monkeypatch.setattr(smart_frame_api, "analyze_ar_frame", _boom)

    sf_app = FastAPI()
    rt_obj = SimpleNamespace(mt=None, tts=None)
    sf_app.include_router(
        create_smart_frame_router(
            runtime_getter=lambda: rt_obj,
            gateway=InferenceGateway(runtime_getter=lambda: rt_obj, registry=ModelRegistry()),
            resolver=HometownResolver(),
            security_policy=SecurityPolicy(require_origin=False),
            tone_adapter=RegisterToneAdapter(),
        )
    )
    with TestClient(sf_app) as sf_client:
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc``\xf8\x0f"
            b"\x00\x01\x04\x01\x00\x18\xdd\x8d\xb1\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        sse_resp = sf_client.post(
            "/api/v1/smart-frame/analyze-frame-stream",
            files={"file": ("frame.png", png_1x1, "image/png")},
        )
        assert r"C:\secret" not in sse_resp.text
        assert "weights.bin" not in sse_resp.text
        assert not FORBIDDEN_PUBLIC_LEAK_RE.search(sse_resp.text)


def test_ws_hardening_pose_nan_room_eviction_and_transcript_cap() -> None:
    # 1. Occupied bridge rooms must NOT be evicted on overflow (must raise / return 429)
    reg = BridgeRoomRegistry(max_rooms=2, ttl_sec=60.0, max_seats=8)
    r1 = reg.create_room(title="Occupied One")
    r2 = reg.create_room(title="Occupied Two")
    dummy_ws: Any = SimpleNamespace()
    r1.participants["p1"] = RoomParticipant(
        participant_id="p1",
        name="Host1",
        lang_code="hi",
        lang_name="Hindi",
        native_name="Hindi",
        flores_code="hin_Deva",
        speaker="auto",
        ws=dummy_ws,
    )
    r2.participants["p2"] = RoomParticipant(
        participant_id="p2",
        name="Host2",
        lang_code="ta",
        lang_name="Tamil",
        native_name="Tamil",
        flores_code="tam_Taml",
        speaker="auto",
        ws=dummy_ws,
    )
    with pytest.raises(RuntimeError):
        reg.create_room(title="Blocked Overflow")
    assert reg.get_room(r1.room_code) is not None
    assert reg.get_room(r2.room_code) is not None

    # HTTP endpoint maps registry saturation to HTTP 429
    rooms_app = FastAPI()
    rooms_app.include_router(
        create_bridge_rooms_router(
            runtime_getter=build_mock_runtime,
            gateway=InferenceGateway(runtime_getter=build_mock_runtime, registry=ModelRegistry()),
            resolver=HometownResolver(),
            security_policy=SecurityPolicy(require_origin=False),
            registry=reg,
        )
    )
    with TestClient(rooms_app) as r_client:
        overflow_resp = r_client.post(
            "/api/v1/rooms",
            json={"host_name": "Host3", "host_lang": "en", "title": "Three"},
        )
        assert overflow_resp.status_code == 429

    assert hasattr(bridge_rooms_mod, "MAX_ROOM_TURN_CHARS")

    # 2. /smart-frame/hud must survive malformed / NaN pose_6dof without dropping WS connection
    app = create_app(runtime=build_mock_runtime(), security_policy=SecurityPolicy(api_key=""))
    with TestClient(app) as client, client.websocket_connect(
        "/api/v1/smart-frame/hud?target_lang=ta&scenario=industrial",
        headers=ORIGIN_HEADER,
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "hud_ready"
        ws.send_json({"type": "pose_6dof", "yaw": "not-a-number", "pitch": "NaN", "roll": None})
        resp = ws.receive_json()
        assert resp["type"] == "error"
        ws.send_json({"type": "pose_6dof", "yaw": 1.0, "pitch": 0.5, "roll": 0.0})
        ack = ws.receive_json()
        assert ack["type"] == "hud_pose_ack"

    # 3. Voice agent WS enforces transcript turn cap & bounded turn length
    assert getattr(voice_agents_api, "MAX_CALL_TRANSCRIPT_TURNS", 9999) <= 200


def _recv_next_json(ws: Any) -> dict[str, Any]:
    for _ in range(32):
        msg = ws.receive()
        if msg.get("text"):
            return json.loads(msg["text"])
    raise AssertionError("Timed out waiting for JSON frame from WebSocket")


def test_voice_agent_ws_bounds_user_text_and_transcript_log(tmp_path: Path) -> None:
    state_store = VaaniStateStore(tmp_path / "agents.db")
    store = AgentStore(state_store=state_store)
    try:
        campaign_mgr = CampaignManager(state_store=state_store)
        rt = build_mock_runtime()
        va_app = FastAPI()
        va_app.include_router(
            create_voice_agents_router(
                gateway=InferenceGateway(runtime_getter=lambda: rt, registry=ModelRegistry()),
                resolver=HometownResolver(),
                security_policy=SecurityPolicy(require_origin=False),
                store=store,
                campaign_manager=campaign_mgr,
            )
        )
        with TestClient(va_app) as client, client.websocket_connect(
            "/api/v1/agents/agent_hospital_opd/call"
        ) as ws:
            ready = _recv_next_json(ws)
            assert ready["type"] == "call_ready"
            greeting = _recv_next_json(ws)
            assert greeting["type"] == "agent_turn"
            huge_msg = "नमस्ते " + ("A" * 2400)
            ws.send_json({"type": "user_text", "text": huge_msg})
            reply = _recv_next_json(ws)
            assert reply["type"] == "agent_turn"
            for idx in range(105):
                ws.send_json({"type": "user_text", "text": f"turn {idx}"})
                turn_pkt = _recv_next_json(ws)
                assert turn_pkt["type"] == "agent_turn"
            ws.send_json({"type": "hangup"})

        insights = store.get_insights("agent_hospital_opd")
        latest_exec = insights["executions"][0]
        transcript = latest_exec["transcript"]
        assert len(transcript) <= 200
        assert all(len(str(item.get("text", ""))) <= 1500 for item in transcript)
    finally:
        state_store.close()


def test_edge_ssrf_ipv4_compat_nat64_and_app_mobile_web_hardening() -> None:
    worker_uri = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").as_uri()
    web_rc_uri = (ROOT_DIR / "web_platform" / "functions" / "runtime-config.json.js").as_uri()
    mob_rc_uri = (ROOT_DIR / "app_mobile_web" / "functions" / "runtime-config.json.js").as_uri()

    js_probe = (
        f"import {{ resolveUpstreamBase }} from {json.dumps(worker_uri)};"
        f"import {{ sanitizeBackendWsUrl as webSanitize }} from {json.dumps(web_rc_uri)};"
        f"import {{ onRequestGet as mobOnGet }} from {json.dumps(mob_rc_uri)};"
        "const badUrls = ["
        "  'https://198.18.0.1/',"
        "  'https://192.0.0.1/',"
        "  'https://224.0.0.1/',"
        "  'https://[::169.254.169.254]/',"
        "  'https://[::7f00:1]/',"
        "  'https://[64:ff9b::169.254.169.254]/',"
        "  'https://[64:ff9b:1::1]/',"
        "  'https://[fec0::1]/',"
        "  'https://[ff02::1]/',"
        "  'https://[::ffff:127.0.0.1]/',"
        "  'http://169.254.169.254/',"
        "  'wss://localhost/',"
        "];"
        "const gw = badUrls.map((u) => resolveUpstreamBase(u, 'gw.workers.dev'));"
        "const webRc = badUrls.map((u) => webSanitize(u));"
        "const mobRc = [];"
        "for (const u of badUrls) {"
        "  const env = { VAANISETU_RUNTIME: { get: async () => u } };"
        "  const req = new Request('https://vaanisetu.pages.dev/runtime-config.json');"
        "  const res = await mobOnGet({ request: req, env });"
        "  const data = await res.json();"
        "  mobRc.push(data.backend_ws_url || '');"
        "}"
        "const goodEnv = {"
        "  VAANISETU_RUNTIME: { get: async () => 'wss://demo-host.trycloudflare.com/' }"
        "};"
        "const goodReq = new Request('https://vaanisetu.pages.dev/runtime-config.json');"
        "const goodRes = await mobOnGet({ request: goodReq, env: goodEnv });"
        "const goodJson = await goodRes.json();"
        "const mobRefPol = goodRes.headers.get('Referrer-Policy');"
        "console.log(JSON.stringify("
        "  { gw, webRc, mobRc, goodWs: goodJson.backend_ws_url, mobRefPol }"
        "));"
    )
    data = _node_run(js_probe)
    assert all(v == "" for v in data["gw"]), data["gw"]
    assert all(v == "" for v in data["webRc"]), data["webRc"]
    assert all(v == "" for v in data["mobRc"]), data["mobRc"]
    assert data["goodWs"] == "wss://demo-host.trycloudflare.com"
    assert data["mobRefPol"] == "no-referrer"


def test_mcp_parent_symlink_traversal_client_id_and_multipart_filename(tmp_path: Path) -> None:
    mcp_uri = (ROOT_DIR / "packages" / "vaanisetu-mcp" / "src" / "server.mjs").as_uri()
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    secret_png = outside / "secret.png"
    secret_png.write_bytes(b"\x89PNG\r\n\x1a\n")
    link_dir = tmp_path / "escape_dir"
    link_created = False
    try:
        os.symlink(outside, link_dir, target_is_directory=True)
        link_created = True
    except OSError:
        link_created = False

    js_probe = (
        f"import {{ callTool }} from {json.dumps(mcp_uri)};"
        "let symlinkErr = '';"
        + (
            "try { await callTool('vaanisetu_process_document', { file_path: "
            + json.dumps(str(link_dir / "secret.png"))
            + " }, { VAANISETU_API_URL: 'https://gw.example.com' }); } "
            "catch (e) { symlinkErr = e.message; }"
            if link_created
            else ""
        )
        + "let capturedClientHdr = '';"
        "let capturedDisposition = '';"
        "const origFetch = globalThis.fetch;"
        "globalThis.fetch = async (_url, init) => {"
        "  capturedClientHdr = init?.headers?.['X-VaaniSetu-Client-Id'] || '';"
        "  if (init?.body && typeof init.body.get === 'function') {"
        "    const f = init.body.get('file');"
        "    capturedDisposition = f?.name || '';"
        "  }"
        "  return new Response('{\"status\":\"ok\"}', { status: 200 });"
        "};"
        "await callTool('vaanisetu_process_document', {"
        "  file_b64: 'iVBORw0KGgoAAAANSUhEUg==',"
        "  filename: 'weird\"name\\r\\n;drop.png'"
        "}, {"
        "  VAANISETU_API_URL: 'https://gw.example.com',"
        "  VAANISETU_CLIENT_ID: 'bad\\r\\nInject: 1'"
        "});"
        "let badArgClientErr = '';"
        "try {"
        "  await callTool("
        "    'vaanisetu_speech_preferences',"
        "    { action: 'get', client_id: 'bad\\r\\nX-Evil: 1' },"
        "    { VAANISETU_API_URL: 'https://gw.example.com' }"
        "  );"
        "} catch (e) { badArgClientErr = e.message; }"
        "globalThis.fetch = origFetch;"
        "console.log(JSON.stringify({"
        "  symlinkErr, capturedClientHdr, capturedDisposition, badArgClientErr"
        "}));"
    )
    data = _node_run(js_probe)
    if link_created:
        err_lo = str(data["symlinkErr"]).lower()
        assert "symlink" in err_lo or "blocked" in err_lo
    assert "\r" not in str(data["capturedClientHdr"])
    assert "\n" not in str(data["capturedClientHdr"])
    assert '"' not in str(data["capturedDisposition"])
    assert ";" not in str(data["capturedDisposition"])
    assert "invalid client_id" in str(data["badArgClientErr"]).lower()
