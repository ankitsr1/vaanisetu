"""Tests for Phase 5 security guards, tone adapter, RL preference feedback & asset parity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.api.feedback import FeedbackStore
from backend.api.pack_catalog import PackCatalog
from backend.api.ws_stream import PipelineRuntime, create_app
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
)
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from backend.security.guard import (
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
    assert_https_url,
)


class _DummyASR(BaseASR):
    def transcribe_pcm16(
        self, pcm16_bytes, *, sample_rate=16000, voiced_duration_sec=None, lang=None
    ):
        _ = pcm16_bytes, sample_rate, voiced_duration_sec
        return ASRResult(text="check upi otp at opd", lang=lang or "en", confidence=0.98)

    def reset_session(self) -> None:
        pass


class _DummyPunct(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        _ = lang
        return text


class _DummyMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = src_flores, tgt_flores
        return f"MT:{text}"


class _DummyTTS(BaseTTS):
    sample_rate = 24_000

    def synthesize_stream(self, text, *, tgt_lang, speaker="auto", cancel_event=None):
        _ = text, tgt_lang, speaker, cancel_event
        return iter(())


def _make_runtime() -> PipelineRuntime:
    return PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
        asr=_DummyASR(),
        punctuator=_DummyPunct(),
        mt=_DummyMT(),
        tts=_DummyTTS(),
    )


def test_security_policy_origin_api_key_frame_size_and_https_url() -> None:
    policy = SecurityPolicy(api_key="secret-phase5-key", require_origin=True)
    assert policy.is_origin_allowed("https://vaanisetu.pages.dev") is True
    assert policy.is_origin_allowed("https://0566f21b.vaanisetu.pages.dev") is True
    assert policy.is_origin_allowed("https://bhashasetu-s2s.pages.dev") is True
    assert policy.is_origin_allowed("https://5ac77a5d.bhashasetu-s2s.pages.dev") is True
    assert policy.is_origin_allowed("http://localhost:8080") is True
    assert policy.is_origin_allowed("https://evil-phish.example.com") is False
    assert policy.is_origin_allowed(None) is False

    assert_https_url("https://huggingface.co/ankitsrhbtu/bhashasetu-edge-packs/resolve/main/a.tar")
    with pytest.raises(ValueError, match="HTTPS"):
        assert_https_url("http://insecure.example.com/a.tar")

    app = create_app(
        runtime=_make_runtime(),
        security_policy=policy,
        session_guard=SessionAdmissionGuard(max_sessions=1),
    )
    client = TestClient(app)

    # Reject bad origin on WebSocket handshake
    with pytest.raises(WebSocketDisconnect) as exc_origin:
        with client.websocket_connect(
            "/v1/s2s/stream?target_lang=hi&api_key=secret-phase5-key",
            headers={"origin": "https://evil-phish.example.com"},
        ):
            pass
    assert exc_origin.value.code == 1008

    # Reject wrong API key
    with pytest.raises(WebSocketDisconnect) as exc_key:
        with client.websocket_connect(
            "/v1/s2s/stream?target_lang=hi&api_key=wrong-key",
            headers={"origin": "https://bhashasetu-s2s.pages.dev"},
        ):
            pass
    assert exc_key.value.code == 1008

    # Reject oversized binary frame (> 64 KiB)
    policy_relaxed = SecurityPolicy(api_key="", require_origin=False, max_binary_frame_bytes=128)
    app_cap = create_app(runtime=_make_runtime(), security_policy=policy_relaxed)
    cap_client = TestClient(app_cap)
    with cap_client.websocket_connect("/v1/s2s/stream?target_lang=hi") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_bytes(b"\x00" * 512)
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "exceeds 128 byte safety limit" in err["detail"]


def test_rate_limiter_and_concurrent_session_guard() -> None:
    rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
    assert rl.allow("10.0.0.1") is True
    assert rl.allow("10.0.0.1") is True
    assert rl.allow("10.0.0.1") is False

    guard = SessionAdmissionGuard(max_sessions=1)
    assert guard.try_acquire() is True
    assert guard.try_acquire() is False
    guard.release()
    assert guard.try_acquire() is True


def test_register_tone_adapter_glossary_and_ws_config_switch() -> None:
    adapter = RegisterToneAdapter()
    assert adapter.prepare_for_mt("scan qr for upi otp", tone="polite") == "scan QR for UPI OTP"
    assert adapter.prepare_for_mt("scan qr", tone="neutral") == "scan qr"
    assert adapter.post_process_mt("तुम यहाँ आओ", tgt_lang="hi", tone="polite") == "आप यहाँ आओ।"
    assert (
        adapter.post_process_mt("where is platform two?", tgt_lang="en", tone="polite")
        == "Could you please where is platform two?"
    )

    app = create_app(runtime=_make_runtime())
    client = TestClient(app)
    with client.websocket_connect("/v1/s2s/stream?target_lang=hi") as ws:
        _ = ws.receive_json()
        ws.send_json({"type": "config", "target_lang": "ta", "tone": "polite"})
        ack = ws.receive_json()
        assert ack["type"] == "config_ack"
        assert ack["tone"] == "polite"


def test_feedback_preference_endpoint_blocks_pii_and_audio_and_rotates(tmp_path: Path) -> None:
    log_path = tmp_path / "feedback" / "preferences.jsonl"
    store = FeedbackStore(log_path=log_path, max_bytes=220)
    app = create_app(runtime=_make_runtime(), feedback_store=store)
    client = TestClient(app)

    good = client.post(
        "/v1/feedback/preference",
        json={
            "src_lang": "hi",
            "tgt_lang": "ta",
            "asr_text": "रेलवे स्टेशन किधर है",
            "mt_text": "ரயில் நிலையம் எங்கே உள்ளது",
            "rating": "up",
            "engine_tier": "MIDRANGE_EDGE",
            "tone": "polite",
        },
    )
    assert good.status_code == 200
    assert good.json()["zero_audio_stored"] is True
    assert good.json()["zero_pii"] is True

    # Trigger rotation on second write
    second = client.post(
        "/v1/feedback/preference",
        json={
            "src_lang": "te",
            "tgt_lang": "hi",
            "asr_text": "నమస్కారం",
            "mt_text": "नमस्ते",
            "rating": "down",
            "corrected_mt_text": "नमस्कार जी",
        },
    )
    assert second.status_code == 200
    assert len(list((tmp_path / "feedback").glob("preferences*.jsonl"))) >= 2

    # Reject extra audio/binary fields (ConfigDict extra="forbid")
    bad_extra = client.post(
        "/v1/feedback/preference",
        json={
            "src_lang": "hi",
            "tgt_lang": "ta",
            "asr_text": "hello",
            "mt_text": "hi",
            "rating": "up",
            "audio_bytes": "RIFF....",
        },
    )
    assert bad_extra.status_code == 422

    # Reject embedded email / Indian mobile PII or data:audio URI
    bad_email = client.post(
        "/v1/feedback/preference",
        json={
            "src_lang": "hi",
            "tgt_lang": "ta",
            "asr_text": "mail me at test@example.com",
            "mt_text": "hi",
            "rating": "up",
        },
    )
    assert bad_email.status_code == 422

    bad_audio_uri = client.post(
        "/v1/feedback/preference",
        json={
            "src_lang": "hi",
            "tgt_lang": "ta",
            "asr_text": "data:audio/wav;base64,AAA",
            "mt_text": "hi",
            "rating": "down",
        },
    )
    assert bad_audio_uri.status_code == 422


def test_pack_catalog_and_flutter_manifest_sync_and_https_validation() -> None:
    root = Path(__file__).resolve().parents[1]
    bench_manifest = root / "benchmarks" / "phase3_pack_manifest.json"
    asset_manifest = root / "app_mobile_web" / "assets" / "phase3_pack_manifest.json"
    assert asset_manifest.is_file()
    assert json.loads(asset_manifest.read_text(encoding="utf-8")) == json.loads(
        bench_manifest.read_text(encoding="utf-8")
    )

    packs = PackCatalog().list_packs()
    assert len(packs) == 17
    assert all(p["download_url"].startswith("https://") for p in packs)
