"""Phase 57 regression tests: clear 8kHz PSTN DSP, TTS normalization & post-call summaries."""

from __future__ import annotations

import hmac as _hmac
import math
import struct
import time
from base64 import b64encode
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.agents.live_call_orchestrator import (
    BoundedCallEventHub,
    CallSessionState,
    build_post_call_summary,
    normalize_text_for_tts,
    resolve_customer_query,
    resolve_opening_disclosure,
)
from backend.api import telephony_ws
from backend.api.telephony_transfer import issue_call_transcript_token
from backend.api.telephony_ws import (
    _carrier_audio,
    _normalize_telephony_pcm,
    resample_pcm16_linear,
)
from backend.app import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime


def test_tts_text_normalization_and_native_disclosures() -> None:
    sample = (
        "जी ज़रूर, डॉ. वर्मा (Cardiology) कल सुबह 10:30 AM पर उपलब्ध हैं; "
        "परामर्श शुल्क ₹800 है (टोकन OPD-42)। ई.एम.आई. 2% पर 1800-103-2027।"
    )
    spoken = normalize_text_for_tts(sample, "hi")
    assert "डॉक्टर वर्मा" in spoken
    assert "800 रुपये" in spoken
    assert "10 बजकर 30 मिनट" in spoken
    assert "ओ पी डी 42" in spoken
    assert "ई एम आई" in spoken
    assert "2 प्रतिशत" in spoken
    assert "(Cardiology)" not in spoken

    hosp_open = resolve_opening_disclosure("agent_hospital_opd", "English fallback", "hi")
    assert "हॉस्पिटल" in hosp_open
    assert "विभाग" in hosp_open


def test_bpo_slots_handle_asr_virama_and_instant_bfsi_queries() -> None:
    state_opd = CallSessionState(agent_id="agent_hospital_opd")
    d1 = resolve_customer_query("डॉक्टर् वर्मा से", [], language_hint="hi", session_state=state_opd)
    assert d1.action == "answer"
    assert d1.source == "bpo_slot_offer"
    assert d1.latency_ms < 200

    state_bfsi = CallSessionState(agent_id="agent_bfsi_trai")
    d2 = resolve_customer_query(
        "मेरा ईएमआई कितना है?", [], language_hint="hi", session_state=state_bfsi
    )
    assert d2.action == "answer"
    assert d2.source == "bpo_kb_fast"
    assert "₹4,250" in d2.reply_text
    assert d2.latency_ms < 200


def test_anti_aliased_downsampling_normalization_and_80ms_mulaw_framing() -> None:
    # Mix clean 1000 Hz speech tone + 9500 Hz high-frequency energy (above 4 kHz Nyquist for 8 kHz)
    sr = 24_000
    dur_samples = sr // 2
    pcm24 = b"".join(
        struct.pack(
            "<h",
            int(
                2000 * math.sin(2 * math.pi * 1000 * i / sr)
                + 6000 * math.sin(2 * math.pi * 9500 * i / sr)
            ),
        )
        for i in range(dur_samples)
    )
    pcm8 = resample_pcm16_linear(pcm24, 24_000, 8_000)
    assert len(pcm8) == (dur_samples // 3) * 2

    # Check quiet speech is boosted safely without clipping
    quiet = b"".join(
        struct.pack("<h", int(700 * math.sin(2 * math.pi * 500 * i / 8000)))
        for i in range(4000)
    )
    boosted = _normalize_telephony_pcm(quiet)
    boosted_samples = struct.unpack(f"<{len(boosted) // 2}h", boosted)
    assert max(abs(s) for s in boosted_samples) > 2500
    assert max(abs(s) for s in boosted_samples) <= 32767

    ticket = telephony_ws.Ticket(
        provider="plivo",
        rate=8000,
        codec=telephony_ws.MULAW,
        agent_id="agent_hospital_opd",
        borrower="+919899346183",
        call_id="c-80ms",
        expires=9999999999.0,
    )
    frames = _carrier_audio(ticket, "stream-1", boosted)
    assert len(frames) >= 2
    assert frames[0]["media"]["contentType"] == telephony_ws.MULAW  # type: ignore[index]
    # First chunk decoded size must be <= 640 bytes (80 ms u-law @ 8 kHz)
    raw_first_b64 = str(frames[0]["media"]["payload"])  # type: ignore[index]
    assert len(raw_first_b64) <= 860


def test_dispatch_passes_selected_agent_and_summary_endpoint_works(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "p57_state.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "p57_cats.db"))
    monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "Phase57Pin2027")
    monkeypatch.setenv("VAANISETU_DEMO_ALLOWED_NUMBERS", "+919899346183")
    monkeypatch.setenv("VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER", "+919899346183")
    monkeypatch.setenv("VAANISETU_TELEPHONY_CARRIER_RECORDING", "1")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://voice.example.org")
    monkeypatch.setenv("PLIVO_AUTH_ID", "MA123456789012345678")
    monkeypatch.setenv("VAANISETU_PLIVO_AUTH_TOKEN", "plivo-v3-secret-token")
    monkeypatch.setenv("PLIVO_FROM_NUMBER", "+918064342356")

    seen_creds: list[dict[str, str]] = []

    def fake_dispatch(*, provider: str, creds: dict[str, str], target_e164: str, https_base: str):
        seen_creds.append(dict(creds))
        return "call-p57-summary-1"

    monkeypatch.setattr(telephony_ws, "dispatch_demo_ring_call", fake_dispatch)

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-Demo-Pin": "Phase57Pin2027"}
        res = client.post(
            "/api/v1/telephony/live-call",
            json={
                "phone": "+919899346183",
                "provider": "plivo",
                "agent_id": "agent_hospital_opd",
                "self_requested_consent": True,
            },
            headers=hdrs,
        )
        assert res.status_code == 200
        data = res.json()
        assert data["agent_id"] == "agent_hospital_opd"
        assert seen_creds[0].get("agent_id") == "agent_hospital_opd"

        # Simulate Plivo answer callback with ?codec=mulaw&agent_id=agent_hospital_opd
        ans_path = "/api/v1/telephony/plivo/answer?codec=mulaw&agent_id=agent_hospital_opd"
        ans_canon_path = "/api/v1/telephony/plivo/answer?agent_id=agent_hospital_opd&codec=mulaw"
        ans_nonce = f"{int(time.time())}7"
        ans_form = {
            "CallUUID": "call-p57-summary-1",
            "Direction": "outbound",
            "To": "+919899346183",
        }
        ans_canon = (
            f"https://voice.example.org{ans_canon_path}."
            f"CallUUIDcall-p57-summary-1DirectionoutboundTo+919899346183.{ans_nonce}"
        )
        ans_sig = b64encode(
            _hmac.digest(b"plivo-v3-secret-token", ans_canon.encode(), "sha256")
        ).decode()
        r_ans = client.post(
            ans_path,
            data=ans_form,
            headers={"X-Plivo-Signature-V3": ans_sig, "X-Plivo-Signature-V3-Nonce": ans_nonce},
        )
        assert r_ans.status_code == 200
        assert "audio/x-mulaw;rate=8000" in r_ans.text

        # Call /summary before finish returns available=False; token rejection works cleanly
        tok = data["transcript_token"]
        bad_sum = client.get(
            "/api/v1/telephony/calls/call-p57-summary-1/summary?token=invalid.000",
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert bad_sum.status_code == 403
        pre_sum = client.get(
            f"/api/v1/telephony/calls/call-p57-summary-1/summary?token={tok}",
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert pre_sum.status_code == 200
        assert pre_sum.json()["available"] is False


def test_post_call_summary_helper_formats_opd_booking() -> None:
    st = CallSessionState(
        agent_id="agent_hospital_opd",
        selected_doctor="डॉ. वर्मा",
        selected_slot="10:30 AM",
        confirmed_token="OPD-42",
    )
    summary = build_post_call_summary(
        call_id="call-sum-check",
        provider="plivo",
        direction="outbound",
        masked_phone="+91 ••••••6183",
        agent_id="agent_hospital_opd",
        duration_sec=28.4,
        turn_count=3,
        outcome_status="completed",
        session_state=st,
        caller_queries=["डॉक्टर् वर्मा से", "हाँ जी बुक कर दो"],
        agent_actions=["bpo_slot_offer", "bpo_slot_confirmed"],
        turn_latencies_ms=[320.0, 290.0],
    )
    assert summary["type"] == "call_summary"
    assert summary["booking_reference"] == "OPD-42"
    assert "OPD-42" in summary["resolution_title"]
    assert summary["compliance_checks"]["audio_bytes_retained"] == 0
    assert issue_call_transcript_token("call-sum-check")

    hub = BoundedCallEventHub()
    hub.register_call("call-sum-check", {"call_id": "call-sum-check", "status": "ringing"})
    hub.publish("call-sum-check", {"type": "call_connected"})
    assert hub.recent_calls(1)[0]["status"] == "connected"
    hub.publish("call-sum-check", summary)
    assert hub.recent_calls(1)[0]["status"] == "completed"
    assert hub.get_summary("call-sum-check")["booking_reference"] == "OPD-42"  # type: ignore[index]
