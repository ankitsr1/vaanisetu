"""Phase 27 TDD regression tests: end-to-end audit fixes, gateway hardening, perf & security."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend.agents.agent_store import AgentStore
from backend.api.ws_stream import create_app
from backend.pipeline.document_ai import answer_document_question
from backend.pipeline.interfaces import BaseMT, BaseTTS, TTSChunk
from backend.pipeline.local_rtx_profile import build_mock_runtime, floats_to_pcm16_bytes
from backend.pipeline.register_agent import transliterate_indic_to_latin
from backend.security.guard import (
    AdaptiveTokenBucketRateLimiter,
    SecurityPolicy,
    SlidingWindowRateLimiter,
    TokenBucketPolicy,
)
from backend.storage.sqlite_store import VaaniStateStore

ROOT_DIR = Path(__file__).resolve().parents[1]


class _DevaStubMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        if "platform" in text.lower() or "train" in text.lower():
            return "नमस्ते यात्री, ट्रेन प्लेटफॉर्म 2 पर आती है"
        return f"नमस्ते {text} कृपया UPI काउंटर देखें"


class _SlowChunkTTS(BaseTTS):
    sample_rate = 24_000

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: Any = None,
    ):
        _ = (text, tgt_lang, speaker)
        pcm = floats_to_pcm16_bytes(np.full(1200, 0.05, dtype=np.float32))
        for idx in range(6):
            if cancel_event is not None and cancel_event.is_set():
                break
            time.sleep(0.25)
            if cancel_event is not None and cancel_event.is_set():
                break
            yield TTSChunk(pcm16_bytes=pcm, sample_rate=24_000, is_final=idx == 5)


def test_content_studio_tts_preview_blocks_json_key_injection() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        injected_persona = 'p","injected":true,"a":"'
        resp = client.post(
            "/api/v1/studio/tts-preview",
            json={
                "text": "नमस्ते परीक्षण",
                "target_lang": "hi",
                "voice_persona": injected_persona,
                "pace": 1.0,
                "pitch": 0.0,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "injected" not in body
        assert body["persona"] == injected_persona
        assert len(body["audio_wav_b64"]) > 16


def test_content_studio_translate_text_translit_and_codemix() -> None:
    rt = build_mock_runtime()
    rt.mt = _DevaStubMT()
    app = create_app(runtime=rt)
    with TestClient(app) as client:
        tr_resp = client.post(
            "/api/v1/studio/translate-text",
            json={
                "text": "Hello passenger, train arrives at platform 2",
                "src_lang": "en",
                "target_lang": "hi",
                "mode": "translit",
                "domain": "travel",
                "tone": "neutral",
            },
        )
        assert tr_resp.status_code == 200
        tr_body = tr_resp.json()
        expected = transliterate_indic_to_latin("नमस्ते यात्री, ट्रेन प्लेटफॉर्म 2 पर आती है")
        assert tr_body["output_text"] == expected
        assert not tr_body["output_text"].startswith("Hello passenger")

        cm_resp = client.post(
            "/api/v1/studio/translate-text",
            json={
                "text": "Pay upi fee at opd counter",
                "src_lang": "en",
                "target_lang": "hi",
                "mode": "codemix",
                "domain": "banking",
                "tone": "polite",
            },
        )
        assert cm_resp.status_code == 200
        cm_body = cm_resp.json()
        assert "UPI" in cm_body["output_text"]
        assert cm_body["output_text"] != "Pay upi fee at opd counter"


def test_guard_extract_client_ip_blocks_spoofed_xff_and_prunes_rate_limiters() -> None:
    untrusted_scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "headers": [(b"x-forwarded-for", b"1.2.3.4"), (b"cf-connecting-ip", b"5.6.7.8")],
        "client": ("198.51.100.42", 54321),
    }
    assert SecurityPolicy.extract_client_ip(Request(untrusted_scope)) == "198.51.100.42"

    trusted_loopback_scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "headers": [(b"cf-connecting-ip", b"203.0.113.9"), (b"x-forwarded-for", b"1.2.3.4")],
        "client": ("127.0.0.1", 54321),
    }
    assert SecurityPolicy.extract_client_ip(Request(trusted_loopback_scope)) == "203.0.113.9"

    rl = SlidingWindowRateLimiter(max_requests=5, window_seconds=0.05)
    for idx in range(1200):
        assert rl.allow(f"198.51.100.{idx}") is True
    time.sleep(0.06)
    assert rl.allow("203.0.113.1") is True
    assert len(rl._events) <= 256

    policy = TokenBucketPolicy(refill_per_sec=10.0, capacity=5.0)
    tb = AdaptiveTokenBucketRateLimiter(policies={"doc_process": policy})
    for idx in range(1200):
        assert tb.allow(f"bucket_{idx}", route_class="doc_process") is True
    tb._evict_stale_locked(time.monotonic() + 7200.0)
    assert len(tb._buckets) <= 256


def test_document_ai_qa_synonym_matching_for_medicine_dosage() -> None:
    opd_text = (
        "APOLLO CLINIC OPD SLIP\n"
        "Patient: Rajesh Kumar\n"
        "Clinical Diagnosis: Acute Viral Pharyngitis (J02.9)\n"
        "Rx 1: Paracetamol 500mg — Twice daily after food for 3 days\n"
        "Follow-up: Review in 4 days"
    )
    ans = answer_document_question(
        extracted_markdown=opd_text,
        translated_markdown="",
        question="What is the medicine dosage?",
        target_lang="en",
    )
    assert ans["grounded"] is True
    assert "Paracetamol 500mg" in ans["answer_source"]
    assert "Twice daily" in ans["answer_source"]


def test_agent_store_clean_title_utility_domain_and_list_graph() -> None:
    store = AgentStore()
    listed = store.list_agents()
    assert len(listed) >= 4
    for item in listed:
        assert "graph" in item
        assert "entry_node_id" in item["graph"]
        assert len(item["graph"]["nodes"]) >= 2

    built = store.auto_build_agent(
        description="Electricity bill dispute and smart meter billing desk in English",
        language="en",
    )
    assert not built["name"].endswith((" In", " On", " For", " Of", " And", " At", " To"))
    assert built["domain"] == "utility"


def test_voice_agent_ws_streams_nonblocking_and_handles_barge_in() -> None:
    rt = build_mock_runtime()
    rt.tts = _SlowChunkTTS()
    app = create_app(runtime=rt)
    with TestClient(app) as client, client.websocket_connect(
        "/api/v1/agents/agent_hospital_opd/call",
        headers={"Origin": "https://vaanisetu.pages.dev"},
    ) as ws:
        t0 = time.perf_counter()
        ready = json.loads(ws.receive_text())
        assert ready["type"] == "call_ready"
        turn = json.loads(ws.receive_text())
        assert turn["type"] == "agent_turn"
        assert (time.perf_counter() - t0) < 0.75

        t_barge = time.perf_counter()
        ws.send_text(json.dumps({"type": "barge_in"}))
        got_ack = False
        for _ in range(12):
            msg = ws.receive()
            if msg.get("text"):
                ev = json.loads(msg["text"])
                if ev.get("type") == "barge_in_ack":
                    got_ack = True
                    break
        assert got_ack is True
        assert (time.perf_counter() - t_barge) < 0.75


def test_sqlite_store_persistent_connection_reuse_and_close(tmp_path: Path) -> None:
    db_file = tmp_path / "persistent_audit.db"
    store = VaaniStateStore(db_file)
    try:
        conn_a = store._connect()
        conn_b = store._connect()
        assert conn_a is conn_b
        store.put_preference("audit_client_1", {"default_output_lang": "ta"})
        assert store.get_preference("audit_client_1") == {"default_output_lang": "ta"}
    finally:
        store.close()

    reopened = VaaniStateStore(db_file)
    try:
        assert reopened.get_preference("audit_client_1") == {"default_output_lang": "ta"}
    finally:
        reopened.close()


def test_cf_worker_gateway_and_runtime_config_cgnat_and_cors_hardening() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None
    rc_uri = (ROOT_DIR / "web_platform" / "functions" / "runtime-config.json.js").as_uri()
    gw_uri = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").as_uri()
    gw_url = "https://vaanisetu-api.hukum-ki-tikki.workers.dev/health"
    probe_js = (
        f"import {{ sanitizeBackendWsUrl }} from {json.dumps(rc_uri)};"
        f"import gw from {json.dumps(gw_uri)};"
        "const cgnatRc = sanitizeBackendWsUrl('https://100.64.0.1:8000');"
        "const ulaRc = sanitizeBackendWsUrl('https://[fd00::1]:8000');"
        "const origFetch = globalThis.fetch;"
        "globalThis.fetch = async () => { throw new Error('tunnel unreachable'); };"
        f"const req = new Request({json.dumps(gw_url)}, "
        "{ headers: { Origin: 'https://vaanisetu.pages.dev' } });"
        "const env = { VAANISETU_RUNTIME: { get: async () => "
        "'wss://mock-rtx.trycloudflare.com' } };"
        "const r502 = await gw.fetch(req, env);"
        "const body502 = await r502.json();"
        "globalThis.fetch = async () => new Response('{\"status\":\"ok\"}', { status: 200, "
        "headers: { 'Access-Control-Allow-Origin': 'http://localhost:5173', "
        "'Content-Type': 'application/json' } });"
        "const rCors = await gw.fetch(req, env);"
        "const cgnatGw = await gw.fetch(req, "
        "{ VAANISETU_RUNTIME: { get: async () => 'https://100.64.0.1:8000' } });"
        "globalThis.fetch = origFetch;"
        "console.log(JSON.stringify({"
        "cgnatRc, ulaRc,"
        "s502: r502.status, aca502: r502.headers.get('Access-Control-Allow-Origin'), "
        "vary502: r502.headers.get('Vary'), err502: body502.detail,"
        "acaCors: rCors.headers.get('Access-Control-Allow-Origin'), "
        "varyCors: rCors.headers.get('Vary'),"
        "sCgnatGw: cgnatGw.status"
        "}));"
    )
    kwargs: dict[str, Any] = {"capture_output": True, "text": True, "timeout": 15}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    proc = subprocess.run([node_bin, "--input-type=module", "-e", probe_js], **kwargs)  # noqa: S603
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip())
    assert out["cgnatRc"] == ""
    assert out["ulaRc"] == ""
    assert out["s502"] == 502
    assert out["aca502"] == "https://vaanisetu.pages.dev"
    assert "Origin" in (out["vary502"] or "")
    assert out["acaCors"] == "https://vaanisetu.pages.dev"
    assert "Origin" in (out["varyCors"] or "")
    assert out["sCgnatGw"] == 503


def test_crisp_white_document_avoids_false_glare_and_blocking_vlm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import Image, ImageDraw

    from backend.pipeline.document_ai import _should_invoke_vlm
    from backend.pipeline.image_enhancer import enhance_document_image

    im = Image.new("RGB", (680, 260), (249, 250, 252))
    draw = ImageDraw.Draw(im)
    draw.text((24, 30), "VAANISETU OPD RECEIPT #1", fill=(15, 23, 42))
    draw.text((24, 80), "Patient: Asha | Phone: +91-9811000001", fill=(15, 23, 42))
    enhanced, report = enhance_document_image(im)
    assert report.glare_detected is False
    assert report.blur_detected is False
    assert "clahe_glare_fix" not in report.enhancements_applied
    assert report.post_sharpness_score >= 28.0
    assert enhanced.width >= 680

    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    boxes = [{"confidence": 0.96}, {"confidence": 0.94}]
    assert (
        _should_invoke_vlm(
            text="VAANISETU OPD RECEIPT #1 Patient: Asha | Phone: +91-9811000001",
            boxes=boxes,
            quality=report.to_dict(),
            category="MEDICAL_PRESCRIPTION",
        )
        is False
    )


def test_content_studio_pitch_dsp_and_indic_romanization() -> None:
    from backend.api.content_studio import _apply_pace_and_pitch

    sr = 24_000
    t = np.arange(sr, dtype=np.float32) / sr
    tone = (np.sin(2.0 * np.pi * 220.0 * t) * 12000.0).astype("<i2")
    raw_bytes = tone.tobytes()

    assert _apply_pace_and_pitch(raw_bytes, pace=1.0, pitch=0.0) == raw_bytes

    shifted_bytes = _apply_pace_and_pitch(raw_bytes, pace=1.0, pitch=0.25)
    shifted = np.frombuffer(shifted_bytes, dtype="<i2").astype(np.float32)
    assert abs(shifted.size - tone.size) <= 1
    freqs = np.fft.rfftfreq(shifted.size, 1.0 / sr)
    peak_hz = float(freqs[int(np.argmax(np.abs(np.fft.rfft(shifted))))])
    assert 248.0 <= peak_hz <= 275.0

    roman = transliterate_indic_to_latin("सुप्रभात डॉक्टर। प्लेटफॉर्म 2")
    assert all(not ("\u0900" <= ch <= "\u0d7f") for ch in roman), roman
    assert "doktr" in roman and "2" in roman
