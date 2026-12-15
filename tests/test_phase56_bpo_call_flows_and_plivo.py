"""Phase 56 regression tests: BPO multi-turn flows, .env PIN hot-reload & Plivo wire fixes."""

from __future__ import annotations

import hmac as _hmac
import json
import time
from base64 import b64encode
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.agents.agent_store import AgentStore
from backend.agents.live_call_orchestrator import (
    CallSessionState,
    get_domain_kb_for_agent,
    resolve_customer_query,
)
from backend.agents.telephony import CampaignManager
from backend.api import telephony_ws
from backend.api.ws_stream import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime

ORIGIN_HDR = {"Origin": "https://vaanisetu.pages.dev"}


def test_stateful_bpo_hospital_opd_booking_in_hindi_never_drops() -> None:
    kb = get_domain_kb_for_agent("agent_hospital_opd")
    state = CallSessionState(agent_id="agent_hospital_opd")

    # Turn 1: Patient responds in Devanagari to "which doctor?" -> slot offered, NO auto-transfer
    d1 = resolve_customer_query("डॉक्टर वर्मा से", kb, "hi", session_state=state)
    assert d1.action == "answer"
    assert d1.source == "bpo_slot_offer"
    assert "वर्मा" in d1.reply_text
    assert "10:30" in d1.reply_text

    # Turn 2: Patient confirms -> slot locked + Token OPD-42 issued
    d2 = resolve_customer_query("हाँ जी, बुक कर दो", kb, "hi", session_state=state)
    assert d2.action == "answer"
    assert d2.source == "bpo_slot_confirmed"
    assert "OPD-42" in d2.reply_text

    # Turn 3: Patient says thank you -> graceful BPO closing
    d3 = resolve_customer_query("धन्यवाद", kb, "hi", session_state=state)
    assert d3.action == "answer"
    assert d3.confidence >= 0.95


def test_stateful_bpo_bfsi_ptp_and_ecommerce_reschedule() -> None:
    bfsi_kb = get_domain_kb_for_agent("agent_bfsi_trai")
    bfsi_state = CallSessionState(agent_id="agent_bfsi_trai")
    ptp = resolve_customer_query(
        "10 तारीख को UPI से भर दूँगा", bfsi_kb, "hi", session_state=bfsi_state
    )
    assert ptp.action == "answer"
    assert ptp.source == "bpo_ptp_logged"
    assert "4,250" in ptp.reply_text

    ecom_kb = get_domain_kb_for_agent("agent_logistics_pod")
    ecom_state = CallSessionState(agent_id="agent_logistics_pod")
    resched = resolve_customer_query(
        "कल सुबह 10 AM स्लॉट कर दो", ecom_kb, "hi", session_state=ecom_state
    )
    assert resched.action == "answer"
    assert resched.source == "bpo_slot_confirmed"
    assert "1,490" in resched.reply_text


def test_voice_agent_ws_handles_hindi_opd_booking_without_false_confirm_intent(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(tmp_path / "p56_ws.db"))
    monkeypatch.setenv("VAANISETU_CATEGORIES_DB_PATH", str(tmp_path / "p56_cats.db"))
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/agents/agent_hospital_opd/call") as ws:
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "call_ready"
            _opening = json.loads(ws.receive_text())
            _pcm0 = ws.receive_bytes()

            ws.send_text(json.dumps({"type": "user_text", "text": "डॉक्टर वर्मा से"}))
            t1 = json.loads(ws.receive_text())
            _pcm1 = ws.receive_bytes()
            assert t1["action"] == "answer"
            assert t1["should_end"] is False
            assert t1["short_reply_intent"] == "query"
            assert "वर्मा" in t1["text"]

            ws.send_text(json.dumps({"type": "user_text", "text": "हाँ जी कर दो"}))
            t2 = json.loads(ws.receive_text())
            _pcm2 = ws.receive_bytes()
            assert t2["action"] == "answer"
            assert "OPD-42" in t2["text"]


def test_dotenv_hot_reload_pin_and_plivo_v3_and_top_level_dtmf(
    tmp_path: Path, monkeypatch: Any
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "VAANISETU_DEMO_CALL_PIN=initialPin99",
                "VAANISETU_DEMO_ALLOWED_NUMBERS=+919899346183",
                "VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER=+919899346183",
                "VAANISETU_PLIVO_AUTH_TOKEN=plivo-v3-secret-token",
                "PLIVO_AUTH_ID=MA1234567890ABCDEF",
                "PLIVO_FROM_NUMBER=+918064342356",
                "VAANISETU_TELEPHONY_CARRIER_RECORDING=1",
                "VAANISETU_PUBLIC_TELEPHONY_WSS=wss://voice.example.org",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VAANISETU_ALLOW_DOTENV_RELOAD", "1")
    monkeypatch.setenv("VAANISETU_DOTENV_PATH", str(env_file))
    monkeypatch.setenv("VAANISETU_DEMO_CALL_PIN", "staleProcessPin1")

    app = FastAPI()
    app.include_router(
        telephony_ws.create_telephony_ws_router(
            runtime_getter=build_mock_runtime,
            agents=AgentStore(),
            campaigns=CampaignManager(),
        ),
        prefix="/api/v1",
    )
    client = TestClient(app)

    # 1. Old stale env PIN rejected, initial .env PIN accepted
    r_stale = client.get(
        "/api/v1/telephony/calls/recent",
        headers={"X-Demo-Pin": "staleProcessPin1", **ORIGIN_HDR},
    )
    assert r_stale.status_code == 403
    r_init = client.get(
        "/api/v1/telephony/calls/recent",
        headers={"X-Demo-Pin": "initialPin99", **ORIGIN_HDR},
    )
    assert r_init.status_code == 200

    # 2. Updating .env PIN on disk updates validation immediately without restarting server
    env_file.write_text(
        env_file.read_text(encoding="utf-8").replace("initialPin99", "updatedPin2027"),
        encoding="utf-8",
    )
    assert (
        client.get(
            "/api/v1/telephony/calls/recent",
            headers={"X-Demo-Pin": "updatedPin2027", **ORIGIN_HDR},
        ).status_code
        == 200
    )

    # 3. Plivo POST without query params validates V3 signature cleanly (no dangling '?')
    nonce_post = str(int(time.time()))
    tx_path = "/api/v1/telephony/plivo/transfer-xml"
    form = {"CallUUID": "call-p56-1", "CallStatus": "in-progress"}
    canon = f"https://voice.example.org{tx_path}.CallStatusin-progressCallUUIDcall-p56-1.{nonce_post}"
    sig = b64encode(_hmac.digest(b"plivo-v3-secret-token", canon.encode(), "sha256")).decode()
    r_tx = client.post(
        tx_path,
        data=form,
        headers={"X-Plivo-Signature-V3": sig, "X-Plivo-Signature-V3-Nonce": nonce_post},
    )
    assert r_tx.status_code == 200
    dial = ElementTree.fromstring(r_tx.content).find("Dial")
    assert dial is not None
    num = dial.find("Number")
    assert num is not None and num.text == "+919899346183"

    # 4. Plivo answer + wss signature + top-level {"event":"dtmf","digit":"0"} + Dial on /after
    ans_path = "/api/v1/telephony/plivo/answer?codec=pcm8"
    ans_nonce = f"{int(time.time())}1"
    ans_form = {"CallUUID": "call-p56-ws-1", "Direction": "inbound", "From": "+919899346183"}
    ans_canon = (
        f"https://voice.example.org{ans_path}."
        f"CallUUIDcall-p56-ws-1DirectioninboundFrom+919899346183.{ans_nonce}"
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
    root_xml = ElementTree.fromstring(r_ans.content)
    stream_el = root_xml.find("Stream")
    redirect_el = root_xml.find("Redirect")
    assert stream_el is not None and redirect_el is not None
    ws_target = stream_el.text or ""
    ws_path_q = ws_target.removeprefix("wss://voice.example.org")
    ws_nonce = f"{int(time.time())}2"
    ws_canon = f"https://voice.example.org{ws_path_q}.{ws_nonce}"
    ws_sig = b64encode(
        _hmac.digest(b"plivo-v3-secret-token", ws_canon.encode(), "sha256")
    ).decode()

    with client.websocket_connect(
        ws_path_q,
        headers={"X-Plivo-Signature-V3": ws_sig, "X-Plivo-Signature-V3-Nonce": ws_nonce},
    ) as pws:
        pws.send_json(
            {
                "event": "start",
                "start": {
                    "streamId": "plivo-stream-1",
                    "mediaFormat": {"encoding": "audio/x-l16;rate=8000", "sampleRate": 8000},
                },
            }
        )
        msg = pws.receive_json()
        while msg["event"] == "playAudio":
            msg = pws.receive_json()
        assert msg["event"] == "checkpoint"
        pws.send_json({"event": "clearedAudio"})
        # Plivo top-level digit format:
        pws.send_json({"event": "dtmf", "digit": "0", "streamId": "plivo-stream-1"})
        assert pws.receive_json() == {"event": "clearAudio", "streamId": "plivo-stream-1"}

    # Redirect /after verifies transfer recorded against VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER
    after_path_q = (redirect_el.text or "").removeprefix("https://voice.example.org")
    after_nonce = f"{int(time.time())}3"
    after_canon = f"https://voice.example.org{after_path_q}.{after_nonce}"
    after_sig = b64encode(
        _hmac.digest(b"plivo-v3-secret-token", after_canon.encode(), "sha256")
    ).decode()
    r_after = client.post(
        after_path_q,
        headers={"X-Plivo-Signature-V3": after_sig, "X-Plivo-Signature-V3-Nonce": after_nonce},
    )
    assert r_after.status_code == 200
    dial_after = ElementTree.fromstring(r_after.content).find("Dial")
    assert dial_after is not None
    assert dial_after.find("Number").text == "+919899346183"  # type: ignore[union-attr]
