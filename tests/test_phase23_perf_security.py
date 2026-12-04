"""Phase 23 tests: O(1) hot paths, deep ASGI/WS/SSRF cybersecurity & Gate 18."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.agents.agent_store import AgentStore
from backend.api.ws_stream import create_app
from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.register_agent import (
    _PHONETIC_MAP,
    _PHONETIC_PATTERN,
    normalize_indian_asr_text,
)
from backend.security.guard import SecurityPolicy, SessionAdmissionGuard
from harness.vaanisetu_eval_harness import VaaniSetuEvalHarness


def test_o1_hot_path_normalizer_hometown_and_agent_store() -> None:
    assert hasattr(_PHONETIC_PATTERN, "sub") and _PHONETIC_MAP["knpo"] == "Kanpur"
    assert normalize_indian_asr_text("knpo to chenai via irctc upi adhar", detected_lang="en") == (
        "Kanpur to Chennai via IRCTC UPI Aadhaar"
    )

    resolver = HometownResolver()
    pin_match = resolver.resolve("208001")
    assert pin_match.language.code == "hi"
    city_match = resolver.resolve("Madurai")
    assert city_match.language.code == "ta"
    assert "madurai" in resolver._exact_hometown_index

    store = AgentStore()
    first = store.auto_build_agent(description="Kanpur railway inquiry", language="hi")
    second = store.auto_build_agent(description="Kanpur railway inquiry", language="hi")
    assert first["agent_id"] == second["agent_id"]
    assert first["agent_id"] in store._by_fingerprint.values()


def test_deep_security_body_cap_timing_safe_and_ws_ip_limit() -> None:
    policy = SecurityPolicy(api_key="super-secret-phase23")
    assert policy.is_api_key_valid("super-secret-phase23") is True
    assert policy.is_api_key_valid("wrong-secret") is False
    assert policy.is_api_key_valid(None) is False

    guard = SessionAdmissionGuard(max_sessions=16, max_per_ip=4)
    for _ in range(4):
        assert guard.try_acquire("10.20.30.40") is True
    assert guard.try_acquire("10.20.30.40") is False
    assert guard.try_acquire("10.20.30.41") is True
    guard.release("10.20.30.40")
    assert guard.try_acquire("10.20.30.40") is True

    app = create_app(runtime=build_mock_runtime())

    @app.get("/_test_boom")
    async def _boom() -> dict[str, str]:
        raise RuntimeError(r"C:\secret\internal\path.py leaked details")

    with TestClient(app, raise_server_exceptions=False) as client:
        oversized = b'{"payload":"' + (b"x" * 1_100_000) + b'"}'
        res_413 = client.post(
            "/api/v1/agents/auto-build",
            content=oversized,
            headers={"Content-Type": "application/json"},
        )
        assert res_413.status_code == 413

        res_500 = client.get("/_test_boom")
        assert res_500.status_code == 500
        body = res_500.json()
        assert body == {"detail": "Internal server error"}
        assert "path.py" not in json.dumps(body)


def test_ws_control_frame_size_cap_closes_1009() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        with client.websocket_connect("/v1/s2s/stream?target_lang=ta") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            ws.send_text(json.dumps({"type": "config", "pad": "a" * 70_000}))
            err = ws.receive_json()
            assert err["type"] == "error"
            assert "64 KiB" in err["detail"]


def test_gate_18_perf_o1_and_deep_security_passes() -> None:
    harness = VaaniSetuEvalHarness(mode="local", skip_tests=True)
    res = harness.gate_18_perf_o1_and_deep_security()
    assert res.passed is True
    assert res.details["body_413_ok"] is True
    assert res.details["mcp_url_fixed_ok"] is True
    assert res.details["no_literal_backticks_ok"] is True
