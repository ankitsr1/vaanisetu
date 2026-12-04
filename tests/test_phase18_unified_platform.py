"""Phase 18 tests: Own-Model InferenceGateway, Content Studio, Voice Agents & TRAI."""

from __future__ import annotations

import io
import json
import struct
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.agents.compliance import (
    check_trai_calling_window,
    is_dnd_number,
    parse_campaign_csv,
    sanitize_csv_cell,
    validate_agent_publish,
)
from backend.agents.graph_engine import AgentGraphRunner, validate_agent_graph
from backend.agents.telephony import list_telephony_providers
from backend.api.ws_stream import create_app
from backend.core.model_gateway import ModelRegistry
from backend.pipeline.clause_chunker import split_streaming_clauses
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.register_agent import RegisterToneAdapter
from scripts.generate_code_graph import analyze_codebase

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = Path(__file__).resolve().parents[1]


def test_codebase_dependency_graph_is_acyclic() -> None:
    graph = analyze_codebase(ROOT_DIR)
    assert graph["python"]["cycle_count"] == 0
    assert graph["dart"]["cycle_count"] == 0
    assert graph["python"]["module_count"] >= 60
    assert graph["clean"] is True


def test_own_model_registry_has_zero_third_party_proxies() -> None:
    registry = ModelRegistry()
    snap = registry.snapshot()
    assert snap["sovereign_own_models"] is True
    assert snap["third_party_ai_proxies"] == 0
    assert snap["model_count"] >= 6
    registry.record_call("tts_mithi_v1", 120.5)
    snap_after = registry.snapshot()
    mithi = next(m for m in snap_after["models"] if m["model_id"] == "tts_mithi_v1")
    assert mithi["telemetry"]["calls"] == 1


def test_clause_streaming_splits_unpunctuated_first_clause_fast() -> None:
    sample = "ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை பொருள்"
    clauses = split_streaming_clauses(sample, first_max_chars=26, next_max_chars=60)
    assert len(clauses) >= 2
    assert len(clauses[0]) <= 32


def test_five_asr_modes_and_transliteration() -> None:
    adapter = RegisterToneAdapter()
    assert adapter.apply_asr_mode("नमस्ते भारत", mode="translit") == "nmste bhart"
    assert adapter.apply_asr_mode("  aaj   opd  hai  ", mode="verbatim") == "aaj opd hai"
    assert "UPI" in adapter.apply_asr_mode("my upi is ready", mode="codemix", domain="banking")


def test_speech_preferences_roundtrip_and_cors_put() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        opt = client.options(
            "/api/v1/user/speech-preferences",
            headers={
                "Origin": "https://vaanisetu.pages.dev",
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "Content-Type, X-VaaniSetu-Client-Id",
            },
        )
        assert opt.status_code == 200
        assert "PUT" in opt.headers.get("access-control-allow-methods", "")

        put_resp = client.put(
            "/api/v1/user/speech-preferences",
            headers={"X-VaaniSetu-Client-Id": "mobile_user_1"},
            json={
                "default_output_lang": "ta",
                "asr_mode": "codemix",
                "voice_persona": "satvik",
                "pitch": 0.1,
                "pace": 0.95,
                "visuals_3d_mode": "lite",
            },
        )
        assert put_resp.status_code == 200
        get_resp = client.get(
            "/api/v1/user/speech-preferences",
            headers={"X-VaaniSetu-Client-Id": "mobile_user_1"},
        )
        assert get_resp.status_code == 200
        prefs = get_resp.json()
        assert prefs["default_output_lang"] == "ta"
        assert prefs["asr_mode"] == "codemix"
        assert prefs["voice_persona"] == "satvik"
        assert prefs["visuals_3d_mode"] == "lite"


def _sample_wav_bytes(duration_sec: float = 0.5) -> bytes:
    sr = 16000
    n = int(sr * duration_sec)
    samples = [900 if (i % 32) < 16 else -900 for i in range(n)]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack("<" + "h" * n, *samples))
    return buf.getvalue()


def test_content_studio_endpoints_are_ram_only() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        voices = client.get("/api/v1/studio/voices")
        assert voices.status_code == 200
        assert voices.json()["bytes_stored_on_disk"] == 0

        tts = client.post(
            "/api/v1/studio/tts-preview",
            json={
                "text": "Namaste India",
                "target_lang": "hi",
                "voice_persona": "charvi",
                "response_format": "wav",
            },
        )
        assert tts.status_code == 200
        assert tts.content[:4] == b"RIFF"
        assert tts.headers.get("x-vaanisetu-disk-audio") == "0"

        clone = client.post(
            "/api/v1/studio/voice-clone-profile",
            files={"file": ("ref.wav", _sample_wav_bytes(0.5), "audio/wav")},
            data={
                "profile_name": "Founder Preview",
                "target_lang": "hi",
                "dpdp_consent_confirmed": "true",
            },
        )
        assert clone.status_code == 200
        assert clone.json()["bytes_stored_on_disk"] == 0


def test_trai_window_dnd_and_csv_formula_injection_defense() -> None:
    ok_day, _ = check_trai_calling_window(datetime(2026, 12, 4, 14, 15, tzinfo=IST))
    ok_night, _ = check_trai_calling_window(datetime(2026, 12, 4, 22, 15, tzinfo=IST))
    assert ok_day is True
    assert ok_night is False

    blocked, _ = is_dnd_number("+919999999999")
    clean, _ = is_dnd_number("+919811223344")
    assert blocked is True
    assert clean is False

    assert sanitize_csv_cell("=HYPERLINK()") == "'=HYPERLINK()"
    assert sanitize_csv_cell("+cmd()") == "'+cmd()"
    rows = parse_campaign_csv("phone,name,hometown\n+919811223344,Asha,Lucknow\n")
    assert len(rows) == 1
    assert rows[0]["hometown"] == "Lucknow"


def test_agent_graph_validation_and_step_execution() -> None:
    bad_graph = {
        "entry_node_id": "start",
        "nodes": [
            {"node_id": "start", "kind": "prompt", "transitions": []},
            {"node_id": "orphan", "kind": "end", "transitions": []},
        ],
    }
    ok, errs = validate_agent_graph(bad_graph)
    assert ok is False
    assert any("Unreachable" in e for e in errs)

    valid_graph = {
        "entry_node_id": "disc",
        "nodes": [
            {
                "node_id": "disc",
                "kind": "disclosure",
                "disclosure_text": "AI assistant call recorded.",
                "transitions": [{"target_node_id": "slot", "condition": "always"}],
            },
            {
                "node_id": "slot",
                "kind": "tool",
                "tool_name": "lookup_opd_slot",
                "prompt_template": "Checking OPD",
                "transitions": [{"target_node_id": "end", "condition": "always"}],
            },
            {"node_id": "end", "kind": "end", "prompt_template": "Done.", "transitions": []},
        ],
    }
    runner = AgentGraphRunner(valid_graph)
    s1 = runner.step("")
    assert s1.node_id == "disc"
    s2 = runner.step("Need Cardiology slot")
    assert s2.tool_result is not None
    assert s2.tool_result["department"] == "Cardiology"
    s3 = runner.step("Ok")
    assert s3.should_end is True


def test_agent_publish_blocks_missing_disclosure_and_forbidden_phrases() -> None:
    bad_agent = {
        "system_prompt": "We give guaranteed return on every plan!",
        "guardrails": {"must_not_say": ["guaranteed return"], "require_recording_disclosure": True},
        "graph": {
            "entry_node_id": "n1",
            "nodes": [{"node_id": "n1", "kind": "end", "prompt_template": "Hi", "transitions": []}],
        },
    }
    res = validate_agent_publish(bad_agent)
    assert res["valid"] is False
    assert len(res["errors"]) >= 2


def test_voice_agent_studio_api_campaigns_and_ws_waterfall() -> None:
    assert len(list_telephony_providers()) >= 5
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        with client.websocket_connect("/v1/s2s/stream?target_lang=ta&asr_mode=translit") as ws:
            ready = json.loads(ws.receive_text())
            assert ready["asr_mode"] == "translit"
            ws.send_text(json.dumps({"type": "config", "asr_mode": "codemix", "tone": "polite"}))
            ack = json.loads(ws.receive_text())
            assert ack["asr_mode"] == "codemix"

        ab = client.post("/api/v1/agents/agent_bfsi_trai/ab-verify", json={})
        assert ab.status_code == 200
        assert ab.json()["scenarios_tested"] >= 3

        csv_body = (
            "phone,name,hometown\n"
            "+919876543210,=FormulaName,Indore\n"
            "+919999999999,DND User,Delhi\n"
        )
        c_resp = client.post(
            "/api/v1/campaigns",
            json={
                "name": "EMI Check",
                "agent_id": "agent_bfsi_trai",
                "provider": "exotel",
                "csv_content": csv_body,
            },
        )
        assert c_resp.status_code == 200
        cid = c_resp.json()["campaign"]["campaign_id"]

        start_day = client.post(
            f"/api/v1/campaigns/{cid}/start",
            json={"now_ist_iso": "2026-12-04T15:00:00+05:30"},
        )
        assert start_day.status_code == 200
        csv_export = client.get(f"/api/v1/campaigns/{cid}/executions.csv")
        assert csv_export.status_code == 200
        assert "'=FormulaName" in csv_export.text
