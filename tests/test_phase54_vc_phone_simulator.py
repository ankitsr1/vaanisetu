"""Phase 54 tests: PIN-gated telephony demo-ring security, rate limits, compliance & WS DTMF."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.agents.agent_store import _make_template_bfsi
from backend.agents.compliance import IST_TIMEZONE
from backend.agents.graph_engine import AgentGraphRunner, _format_tool_details
from backend.api import telephony_ws
from backend.api.ws_stream import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.security.ip_stealth import FORBIDDEN_PUBLIC_LEAK_RE

ORIGIN_HDR = {"Origin": "https://vaanisetu.pages.dev"}


@pytest.fixture(autouse=True)
def _isolate_phase54_state_db(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "phase54_state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "phase54_cats.db"))


def _clear_telephony_env(monkeypatch: Any) -> None:
    for var in (
        "VAANISETU_DEMO_CALL_PIN",
        "VAANISETU_DEMO_ALLOWED_NUMBERS",
        "PLIVO_AUTH_ID",
        "PLIVO_AUTH_TOKEN",
        "VAANISETU_PLIVO_AUTH_TOKEN",
        "PLIVO_FROM_NUMBER",
        "EXOTEL_ACCOUNT_SID",
        "EXOTEL_API_KEY",
        "EXOTEL_API_TOKEN",
        "EXOTEL_EXOPHONE",
        "VAANISETU_PUBLIC_TELEPHONY_WSS",
    ):
        monkeypatch.delenv(var, raising=False)


def _configure_valid_plivo_sandbox(monkeypatch: Any) -> None:
    monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "SuperSecretPin2027")
    monkeypatch.setenv("VAANISETU_DEMO_ALLOWED_NUMBERS", "+919876543210")
    monkeypatch.setenv("PLIVO_AUTH_ID", "MAZWZMOWI3NMYTMZI2ZC")
    monkeypatch.setenv("VAANISETU_PLIVO_AUTH_TOKEN", "plivo-sandbox-token-value-123456")
    monkeypatch.setenv("PLIVO_FROM_NUMBER", "+918064342356")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://api.vaanisetu.example.com")


def test_demo_ring_disabled_when_pin_or_allowlist_or_creds_unset(monkeypatch: Any) -> None:
    _clear_telephony_env(monkeypatch)
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        resp_unset = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert resp_unset.status_code == 403
        assert not FORBIDDEN_PUBLIC_LEAK_RE.search(resp_unset.text)

        # Short PIN (< 8 chars) also fails closed
        monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "short")
        monkeypatch.setenv("VAANISETU_DEMO_ALLOWED_NUMBERS", "+919876543210")
        resp_short = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "short"},
        )
        assert resp_short.status_code == 403

        # Valid PIN + allowlist, but missing carrier credentials -> 403
        monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "SuperSecretPin2027")
        resp_no_creds = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert resp_no_creds.status_code == 403


def test_demo_ring_rejects_wrong_pin_and_unlisted_numbers(monkeypatch: Any) -> None:
    _clear_telephony_env(monkeypatch)
    _configure_valid_plivo_sandbox(monkeypatch)
    monkeypatch.setattr(
        telephony_ws,
        "current_ist",
        lambda now=None: datetime(2027, 1, 5, 11, 30, tzinfo=IST_TIMEZONE),
    )

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        bad_pin = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "WrongPin9999"},
        )
        assert bad_pin.status_code == 403

        missing_pin = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers=ORIGIN_HDR,
        )
        assert missing_pin.status_code == 403

        unlisted = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919111122223", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert unlisted.status_code == 403
        assert "allowlist" in unlisted.json()["detail"].lower()

        extra_field = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo", "arbitrary": "x"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert extra_field.status_code == 422


def test_demo_ring_trai_window_rate_limit_and_zero_leak_success(monkeypatch: Any) -> None:
    _clear_telephony_env(monkeypatch)
    _configure_valid_plivo_sandbox(monkeypatch)
    dispatched: list[dict[str, str]] = []

    def fake_dispatch(*, provider: str, creds: dict[str, str], target_e164: str, https_base: str):
        dispatched.append(
            {"provider": provider, "to": target_e164, "https_base": https_base}
        )
        return f"plivo-call-{len(dispatched)}"

    monkeypatch.setattr(telephony_ws, "dispatch_demo_ring_call", fake_dispatch)

    # Outside TRAI 09:00-21:00 IST window -> blocked with 403
    monkeypatch.setattr(
        telephony_ws,
        "current_ist",
        lambda now=None: datetime(2027, 1, 5, 22, 15, tzinfo=IST_TIMEZONE),
    )
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        quiet = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert quiet.status_code == 403

        # Inside TRAI window -> first 3 rings succeed, 4th hits 429 rate cap
        monkeypatch.setattr(
            telephony_ws,
            "current_ist",
            lambda now=None: datetime(2027, 1, 5, 14, 0, tzinfo=IST_TIMEZONE),
        )
        for idx in range(3):
            ok = client.post(
                "/api/v1/telephony/demo-ring",
                json={"phone": "9876543210", "provider": "plivo"},
                headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
            )
            assert ok.status_code == 200, ok.text
            body = ok.json()
            assert body["status"] == "ringing"
            assert body["provider"] == "plivo"
            assert body["recipient_masked"] == "***3210"
            assert "9876543210" not in json.dumps(body)
            assert body["bytes_stored_on_disk"] == 0
            assert not FORBIDDEN_PUBLIC_LEAK_RE.search(json.dumps(body))
            assert body["call_id"] == f"plivo-call-{idx + 1}"

        capped = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "plivo"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert capped.status_code == 429
    assert len(dispatched) == 3


def test_voice_agent_ws_handles_dtmf_0_and_9_cleanly() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client, client.websocket_connect(
        "/api/v1/agents/agent_bfsi_trai/call",
        headers=ORIGIN_HDR,
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "call_ready"
        opening = ws.receive_json()
        assert opening["type"] == "agent_turn"

        ws.send_json({"event": "dtmf", "digit": "0"})
        msg = ws.receive()
        while msg.get("bytes") is not None:
            msg = ws.receive()
        ack0 = json.loads(msg["text"])
        assert ack0["type"] == "dtmf_ack"
        assert ack0["digit"] == "0"
        assert ack0["action"] == "human_transfer"

        ws.send_json({"event": "dtmf", "digit": "9"})
        msg9 = ws.receive()
        while msg9.get("bytes") is not None:
            msg9 = ws.receive()
        ack9 = json.loads(msg9["text"])
        assert ack9["type"] == "dtmf_ack"
        assert ack9["digit"] == "9"
        assert ack9["action"] == "opt_out"


def test_demo_ring_exotel_creds_and_rbi_recovery_window_guard(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _clear_telephony_env(monkeypatch)
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "phase54_state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "phase54_cats.db"))
    monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "SuperSecretPin2027")
    monkeypatch.setenv("VAANISETU_DEMO_ALLOWED_NUMBERS", "+919876543210")
    monkeypatch.setenv("EXOTEL_ACCOUNT_SID", "vaaniexotel1")
    monkeypatch.setenv("EXOTEL_API_KEY", "exokey123")
    monkeypatch.setenv("EXOTEL_API_TOKEN", "exotoken123")
    monkeypatch.setenv("EXOTEL_EXOPHONE", "+918044332211")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://api.vaanisetu.example.com")
    monkeypatch.setattr(
        telephony_ws,
        "current_ist",
        lambda now=None: datetime(2027, 1, 5, 19, 30, tzinfo=IST_TIMEZONE),
    )

    seen: list[str] = []

    def fake_exotel(*, provider: str, creds: dict[str, str], target_e164: str, https_base: str):
        seen.append(f"{provider}:{target_e164}")
        return "exo-call-001"

    monkeypatch.setattr(telephony_ws, "dispatch_demo_ring_call", fake_exotel)

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        # 19:30 IST is inside TRAI 09:00-21:00 -> Exotel succeeds
        ok_exo = client.post(
            "/api/v1/telephony/demo-ring",
            json={"phone": "+919876543210", "provider": "exotel"},
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert ok_exo.status_code == 200
        assert ok_exo.json()["provider"] == "exotel"
        assert ok_exo.json()["call_id"] == "exo-call-001"

        # Agent with rbi_recovery_2027 compliance mode must block at 19:30 IST (> 19:00)
        created = client.post(
            "/api/v1/agents",
            json={
                "agent_id": "agent_rbi_sandbox_test",
                "name": "RBI Recovery Sandbox",
                "domain": "banking",
                "default_language": "hi",
                "system_prompt": "You are an AI assistant. Call is recorded for quality.",
                "guardrails": {
                    "compliance_mode": "rbi_recovery_2027",
                    "grievance_contact": "1800-111-222",
                },
            },
            headers=ORIGIN_HDR,
        )
        assert created.status_code == 200
        blocked_rbi = client.post(
            "/api/v1/telephony/demo-ring",
            json={
                "phone": "+919876543210",
                "provider": "exotel",
                "agent_id": "agent_rbi_sandbox_test",
            },
            headers={**ORIGIN_HDR, "X-Demo-Pin": "SuperSecretPin2027"},
        )
        assert blocked_rbi.status_code == 403
        assert "08:00-19:00" in blocked_rbi.json()["detail"]
    assert seen == ["exotel:+919876543210"]


def test_demo_ring_status_exposes_safe_flags_only(tmp_path: Path, monkeypatch: Any) -> None:
    _clear_telephony_env(monkeypatch)
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "phase54_status.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "phase54_status_cats.db"))
    monkeypatch.setenv("PLIVO_AUTH_ID", "MANZPLIVO12345")
    monkeypatch.setenv("VAANISETU_PLIVO_AUTH_TOKEN", "PlivoSecretAuthToken999")
    monkeypatch.setenv("PLIVO_FROM_NUMBER", "+918064342356")

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        resp = client.get("/api/v1/telephony/demo-ring/status", headers=ORIGIN_HDR)
        assert resp.status_code == 200
        data = resp.json()
        assert data["plivo_configured"] is True
        assert data["pin_configured"] is False
        assert data["allowlist_configured"] is False
        assert data["ready"] is False
        assert data["plivo_from_masked"] == "***2356"
        serialized = json.dumps(data)
        assert "PlivoSecretAuthToken999" not in serialized
        assert "MANZPLIVO12345" not in serialized
        assert "+918064342356" not in serialized
        assert not FORBIDDEN_PUBLIC_LEAK_RE.search(serialized)


def test_agent_ws_ignores_empty_asr_frames_and_emits_user_text(monkeypatch: Any) -> None:
    rt = build_mock_runtime()

    class _BlankAsrResult:
        def __init__(self, text: str, confidence: float, asr_ms: float) -> None:
            self.text = text
            self.confidence = confidence
            self.asr_ms = asr_ms

    def _mock_asr(audio_bytes: bytes, **kwargs: Any) -> Any:
        if b"\x7f" in audio_bytes:
            return _BlankAsrResult("haan ji kal baat karna", 0.94, 18.0)
        return _BlankAsrResult("", 0.0, 9.0)

    monkeypatch.setattr(rt.asr, "transcribe_pcm16", _mock_asr)

    app = create_app(runtime=rt)
    with TestClient(app) as client, client.websocket_connect(
        "/api/v1/agents/agent_bfsi_trai/call",
        headers=ORIGIN_HDR,
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "call_ready"
        opening = ws.receive_json()
        assert opening["type"] == "agent_turn"
        assert opening["node_id"] == "disclosure"

        # Near-silence frame must be ignored without advancing graph
        ws.send_bytes(b"\x01\x00" * 2000)
        ignored_1 = None
        for _ in range(16):
            ev_silence = ws.receive()
            if ev_silence.get("text"):
                parsed = json.loads(ev_silence["text"])
                if parsed.get("type") == "asr_ignored":
                    ignored_1 = parsed
                    break
        assert ignored_1 is not None

        # Loud noise with empty ASR must NOT advance graph or end call
        ws.send_bytes(b"\x00\x20" * 8000)
        ignored_2 = None
        for _ in range(16):
            ev_blank = ws.receive()
            if ev_blank.get("text"):
                parsed = json.loads(ev_blank["text"])
                if parsed.get("type") == "asr_ignored":
                    ignored_2 = parsed
                    break
        assert ignored_2 is not None
        assert ignored_2["reason"] == "no_speech_detected"

        # Real voiced Hinglish turn must emit user_text + short_reply_intent
        ws.send_bytes(b"\x7f\x20" * 8000)
        next_turn = None
        for _ in range(16):
            msg = ws.receive()
            if msg.get("text"):
                parsed = json.loads(msg["text"])
                if parsed.get("type") == "agent_turn":
                    next_turn = parsed
                    break
        assert next_turn is not None
        assert next_turn["user_text"] == "haan ji kal baat karna"
        assert next_turn["short_reply_intent"] == "affirm_confirm"


def test_graph_tool_details_formats_without_snake_case() -> None:
    formatted = _format_tool_details(
        {"tool": "lookup_emi_account", "due_amount_inr": 4250, "due_date": "10th of month"}
    )
    assert "Due amount (INR): 4250" in formatted
    assert "Due date: 10th of month" in formatted
    assert "due_amount_inr=" not in formatted

    runner = AgentGraphRunner(_make_template_bfsi()["graph"])
    runner.step("")
    step2 = runner.step("haan ji")
    assert "due_amount_inr=" not in step2.reply_text
    assert "4250" in step2.reply_text
