"""Tests for Modal L4 deployment, Cloud Run scripts, /warmup endpoint & CSP updates."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.security.guard import SecurityPolicy

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_modal_app_definition_syntax_volume_and_l4_config() -> None:
    modal_path = ROOT_DIR / "deploy" / "modal_app.py"
    src = modal_path.read_text(encoding="utf-8")
    ast.parse(src)

    import deploy.modal_app as modal_app  # noqa: PLC0415

    assert modal_app.APP_NAME == "vaanisetu-s2s"
    assert modal_app.MODEL_VOLUME_NAME == "vaanisetu-model-cache"
    assert modal_app.HF_SECRET_NAME == "vaanisetu-hf-secret"
    assert "/opt/venvs/mt_it2" in src
    assert "transformers==4.46.3" in src
    assert 'gpu="L4"' in src or 'else "L4"' in src
    assert "VAANISETU_MODAL_NO_GPU" in src
    assert modal_app._USE_CPU_ONLY is False
    assert "scaledown_window=120" in src
    assert '@modal.asgi_app(label="vaanisetu-s2s")' in src


def test_cloudrun_l4_scripts_and_dockerfile_port_compatibility() -> None:
    dockerfile = (ROOT_DIR / "deploy" / "Dockerfile.gpu").read_text(encoding="utf-8")
    assert "${PORT:-8080}" in dockerfile

    sh_script = (ROOT_DIR / "deploy" / "deploy_cloudrun_l4.sh").read_text(encoding="utf-8")
    ps_script = (ROOT_DIR / "deploy" / "deploy_cloudrun_l4.ps1").read_text(encoding="utf-8")
    for script in (sh_script, ps_script):
        assert "--gpu 1" in script
        assert "--gpu-type nvidia-l4" in script
        assert "--min-instances 0" in script
        assert "--allow-unauthenticated" in script
        assert "deploy/Dockerfile.gpu" in script


def test_warmup_endpoint_token_query_param_and_serverless_csp() -> None:
    stub_runtime = PipelineRuntime(
        vad_factory=lambda: SimpleNamespace(),  # type: ignore[arg-type, return-value]
        asr=SimpleNamespace(reset_session=lambda: None),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(),  # type: ignore[arg-type]
        mt=SimpleNamespace(),  # type: ignore[arg-type]
        tts=SimpleNamespace(),  # type: ignore[arg-type]
    )
    app = create_app(runtime=stub_runtime, security_policy=SecurityPolicy(api_key="top-secret"))
    client = TestClient(app)

    denied_resp = client.get("/warmup")
    assert denied_resp.status_code == 403

    warm_resp = client.get("/warmup", headers={"Origin": "https://vaanisetu.pages.dev"})
    assert warm_resp.status_code == 200
    warm_data = warm_resp.json()
    assert warm_data["status"] == "ready"
    assert warm_data["models_loaded"] is True
    assert warm_data["runtime_ready"] is True
    assert warm_data["version"] == "1.0.0"

    key_bypass_resp = client.get("/warmup", headers={"X-API-Key": "top-secret"})
    assert key_bypass_resp.status_code == 200

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["version"] == "1.0.0"

    policy = SecurityPolicy(api_key="top-secret")
    fake_ws = SimpleNamespace(
        headers={"origin": "https://vaanisetu.pages.dev"},
        query_params={"token": "top-secret"},
    )
    ok, _ = policy.validate_ws_handshake(fake_ws)
    assert ok is True

    headers_txt = (ROOT_DIR / "app_mobile_web" / "web" / "_headers").read_text(encoding="utf-8")
    for origin in (
        "https://*.modal.run",
        "wss://*.modal.run",
        "https://*.a.run.app",
        "wss://*.a.run.app",
    ):
        assert origin in headers_txt
