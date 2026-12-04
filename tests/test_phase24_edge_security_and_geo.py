"""Phase 24 tests: Cloudflare Edge SSRF hardening, Pydantic depth/forbid, modularity & Gate 19."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.ws_session import S2SSessionHandler as SessionHandlerFromSession
from backend.api.ws_stream import S2SSessionHandler as SessionHandlerFromStream
from backend.api.ws_stream import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.security.guard import assert_max_json_depth
from harness.vaanisetu_eval_harness import VaaniSetuEvalHarness

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_assert_max_json_depth_blocks_deep_nesting() -> None:
    ok_payload: dict[str, object] = {"level": 1}
    for _ in range(7):
        ok_payload = {"child": ok_payload}
    assert assert_max_json_depth(ok_payload, max_depth=8) == ok_payload

    too_deep: dict[str, object] = {"leaf": True}
    for _ in range(10):
        too_deep = {"child": too_deep}
    with pytest.raises(ValueError, match="maximum depth"):
        assert_max_json_depth(too_deep, max_depth=8)


def test_pydantic_forbids_unknown_fields_and_excess_depth() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/agents/auto-build",
            json={"description": "OPD receptionist helper", "unknown_inject": "x"},
        )
        assert r1.status_code == 422

        deep_graph: dict[str, object] = {"node": 1}
        for _ in range(10):
            deep_graph = {"next": deep_graph}
        r2 = client.post(
            "/api/v1/agents",
            json={
                "name": "OPD Assistant",
                "system_prompt": "Assist callers politely.",
                "graph": deep_graph,
            },
        )
        assert r2.status_code == 422

        r3 = client.post(
            "/v1/documents/export",
            json={"export_format": "md", "rogue": "drop_table"},
        )
        assert r3.status_code == 422

        r4 = client.post(
            "/v1/edge/route",
            json={
                "total_ram_gb": 8,
                "free_ram_gb": 4,
                "free_storage_gb": 10,
                "rogue_prop": True,
            },
        )
        assert r4.status_code == 422


def test_ws_stream_modularized_without_breaking_reexports() -> None:
    assert SessionHandlerFromSession is SessionHandlerFromStream
    ws_stream_lines = len(
        (ROOT_DIR / "backend" / "api" / "ws_stream.py").read_text(encoding="utf-8").splitlines()
    )
    assert ws_stream_lines < 420


def test_cloudflare_edge_worker_ssrf_sanitization_with_node() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js required to verify Cloudflare runtime-config worker"

    worker_uri = (ROOT_DIR / "web_platform" / "functions" / "runtime-config.json.js").as_uri()
    js_probe = (
        f"import {{ sanitizeBackendWsUrl, onRequestOptions }} from {json.dumps(worker_uri)};"
        "const cases = {"
        "validWss: sanitizeBackendWsUrl('wss://demo-host.trycloudflare.com/'),"
        "validHttps: sanitizeBackendWsUrl('https://api.vaanisetu.example.com'),"
        "metadataIp: sanitizeBackendWsUrl('https://169.254.169.254'),"
        "rfc1918: sanitizeBackendWsUrl('https://10.0.0.1:8000'),"
        "localhost: sanitizeBackendWsUrl('https://localhost:8000'),"
        "creds: sanitizeBackendWsUrl('https://user:pass@evil.example.com'),"
        "jsScheme: sanitizeBackendWsUrl('javascript:alert(1)'),"
        "pathSmuggle: sanitizeBackendWsUrl('wss://demo.trycloudflare.com/admin?x=1')"
        "};"
        "const opt = await onRequestOptions();"
        "console.log(JSON.stringify({ cases, cache: opt.headers.get('Cache-Control'), "
        "ref: opt.headers.get('Referrer-Policy') }));"
    )
    kwargs: dict[str, object] = {
        "capture_output": True,
        "text": True,
        "timeout": 15,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    proc = subprocess.run([node_bin, "--input-type=module", "-e", js_probe], **kwargs)  # noqa: S603
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip())
    cases = payload["cases"]
    assert cases["validWss"] == "wss://demo-host.trycloudflare.com"
    assert cases["validHttps"] == "wss://api.vaanisetu.example.com"
    assert cases["metadataIp"] == ""
    assert cases["rfc1918"] == ""
    assert cases["localhost"] == ""
    assert cases["creds"] == ""
    assert cases["jsScheme"] == ""
    assert cases["pathSmuggle"] == ""
    assert payload["cache"] == "no-store, max-age=0"
    assert payload["ref"] == "no-referrer"


def test_geo_llms_txt_deploy_script_and_gate_19(tmp_path: Path) -> None:
    llms_txt = (ROOT_DIR / "web_platform" / "public" / "llms.txt").read_text(encoding="utf-8")
    assert "Quantum Mind Network" in llms_txt
    assert "Smart AI Frame" in llms_txt

    harness = VaaniSetuEvalHarness(
        mode="local", check_links=False, skip_tests=True, output_dir=tmp_path
    )
    res = harness.gate_19_flagship_luxury_edge_security_and_geo()
    assert res.passed is True, res.details
