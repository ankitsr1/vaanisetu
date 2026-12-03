"""Tests for Cloud Run L4 GCS read-only mount, idle WS auto-disconnect, and seeder."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.app import resolve_models_dir_path
from backend.security.guard import SecurityPolicy
from scripts.mt_worker import IndicTrans2Engine
from scripts.seed_gcs_models import SEED_MODEL_SPECS, plan_gcs_seed, should_ignore_repo_file

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_ws_idle_timeout_sends_graceful_notice_and_closes() -> None:
    stub_runtime = PipelineRuntime(
        vad_factory=lambda: SimpleNamespace(process_frame=lambda _: [], reset=lambda: None),  # type: ignore[arg-type, return-value]
        asr=SimpleNamespace(reset_session=lambda: None),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(),  # type: ignore[arg-type]
        mt=SimpleNamespace(),  # type: ignore[arg-type]
        tts=SimpleNamespace(),  # type: ignore[arg-type]
    )
    app = create_app(
        runtime=stub_runtime,
        security_policy=SecurityPolicy(ws_idle_timeout_sec=0.12),
    )
    client = TestClient(app)

    with client.websocket_connect("/v1/s2s/stream?target_lang=ta") as ws:
        ready_msg = ws.receive_json()
        assert ready_msg["type"] == "ready"
        idle_msg = ws.receive_json()
        assert idle_msg["type"] == "idle_timeout"
        assert "reconnect" in idle_msg["message"].lower()


def test_readonly_models_dir_resolution_and_zero_write_attempt(tmp_path: Path, monkeypatch) -> None:
    nested = tmp_path / "models" / "indic-transcribe-core"
    nested.mkdir(parents=True)
    resolved = resolve_models_dir_path(str(tmp_path), tmp_path)
    assert resolved == tmp_path / "models"

    ro_root = tmp_path / "ro_cache"
    ro_root.mkdir()
    monkeypatch.setattr(os, "access", lambda _path, _mode: False)
    engine = IndicTrans2Engine(device="cpu", models_dir=ro_root)
    # When ro_root is read-only and weights aren't present inside ro_root, returns model_id
    # (HF cache) instead of calling snapshot_download(..., local_dir=ro_root).
    assert (
        engine._resolve_model_source("ai4bharat/indictrans2-indic-indic-1B", None)
        == "ai4bharat/indictrans2-indic-indic-1B"
    )


def test_gcs_seeder_plan_skips_duplicate_bin_and_nemo() -> None:
    assert should_ignore_repo_file("nemo/indic_transcribe_core.nemo", ("nemo/*", "*.png")) is True
    assert should_ignore_repo_file("pytorch_model.bin", ("pytorch_model.bin", "*.png")) is True
    assert should_ignore_repo_file("model.safetensors", ("pytorch_model.bin", "*.png")) is False

    class _FakeHf:
        def repo_info(self, repo_id: str, **_kwargs):
            return SimpleNamespace(
                siblings=[
                    SimpleNamespace(rfilename="config.json", size=100),
                    SimpleNamespace(rfilename="model.safetensors", size=2000),
                    SimpleNamespace(rfilename="pytorch_model.bin", size=2000),
                    SimpleNamespace(rfilename="nemo/huge.nemo", size=9000),
                    SimpleNamespace(rfilename="indic_transcribe.py", size=300),
                    SimpleNamespace(rfilename="inference.py", size=400),
                ]
            )

    plan = plan_gcs_seed(bucket_name="vaani-bucket", prefix="models", api=_FakeHf())
    assert len(plan) > 0
    assert all(not item["filename"].endswith(".bin") for item in plan)
    assert all(not item["filename"].startswith("nemo/") for item in plan)
    assert len(SEED_MODEL_SPECS) == 5


def test_cloudrun_l4_configs_have_32gi_gcs_readonly_and_secret_manager() -> None:
    dockerfile = (ROOT_DIR / "deploy" / "Dockerfile.gpu").read_text(encoding="utf-8")
    assert "HF_HOME=/tmp/hf_cache" in dockerfile
    assert "VAANISETU_MODELS_DIR=/cache/models" in dockerfile
    assert "WS_IDLE_TIMEOUT_SEC=90" in dockerfile
    assert "--timeout-keep-alive 75" in dockerfile

    ps_script = (ROOT_DIR / "deploy" / "deploy_cloudrun_l4.ps1").read_text(encoding="utf-8")
    sh_script = (ROOT_DIR / "deploy" / "deploy_cloudrun_l4.sh").read_text(encoding="utf-8")
    for txt in (ps_script, sh_script):
        assert "--gpu-type nvidia-l4" in txt
        assert "--no-gpu-zonal-redundancy" in txt
        assert "--memory 32Gi" in txt
        assert "--cpu 8" in txt
        assert "--cpu-boost" in txt
        assert "--min-instances 0" in txt
        assert "--max-instances" in txt
        assert "--timeout 3600" in txt
        assert "--session-affinity" in txt
        assert "readonly=true" in txt
        assert "HF_TOKEN=vaanisetu-hf-token:latest" in txt
        assert "WS_IDLE_TIMEOUT_SEC=90" in txt

    job_ps = (ROOT_DIR / "deploy" / "seed_gcs_job.ps1").read_text(encoding="utf-8")
    assert "scripts.seed_gcs_models" in job_ps


def test_cloudrun_deploy_scripts_enforce_machine_type_timeout_and_max_instances_one() -> None:
    root_dir = Path(__file__).resolve().parents[1]
    ps_txt = (root_dir / "deploy" / "deploy_cloudrun_l4.ps1").read_text(encoding="utf-8")
    sh_txt = (root_dir / "deploy" / "deploy_cloudrun_l4.sh").read_text(encoding="utf-8")
    seed_ps = (root_dir / "deploy" / "seed_gcs_job.ps1").read_text(encoding="utf-8")

    for script_txt in (ps_txt, sh_txt):
        assert "--machine-type=e2-highcpu-8" in script_txt
        assert "--timeout=1800s" in script_txt
        assert "asia-southeast1" in script_txt
        assert "VAANISETU_GPU_CONCURRENCY=1" in script_txt
        assert "WS_MAX_SESSION_SEC=300" in script_txt
        assert "10" in script_txt and "25" in script_txt

    assert "[int]$MaxInstances = 1" in ps_txt
    assert "--max-instances $MaxInstances" in ps_txt
    assert 'MAX_INSTANCES="${4:-1}"' in sh_txt
    assert '--max-instances "${MAX_INSTANCES}"' in sh_txt
    assert '$ErrorActionPreference = "Continue"' in seed_ps


def test_warmup_single_flight_lock_runs_blocking_load_once_under_concurrency() -> None:
    import asyncio
    import threading
    import time

    import httpx

    load_calls = {"asr": 0, "mt": 0, "tts": 0}
    lock = threading.Lock()

    class SlowASR:
        _model = None

        def _ensure_loaded(self) -> None:
            time.sleep(0.08)
            with lock:
                load_calls["asr"] += 1
            self._model = object()

        def reset_session(self) -> None:
            return None

    class SlowMT:
        def warmup(self) -> None:
            with lock:
                load_calls["mt"] += 1

    class SlowTTS:
        _tts = None

        def _ensure_loaded(self) -> None:
            with lock:
                load_calls["tts"] += 1
            self._tts = object()

    stub_runtime = PipelineRuntime(
        vad_factory=lambda: SimpleNamespace(),  # type: ignore[arg-type, return-value]
        asr=SlowASR(),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(),  # type: ignore[arg-type]
        mt=SlowMT(),  # type: ignore[arg-type]
        tts=SlowTTS(),  # type: ignore[arg-type]
    )
    app = create_app(runtime=stub_runtime)

    async def _run_concurrent_warmup() -> list[int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.get("/warmup", headers={"Origin": "https://vaanisetu.pages.dev"}),
                client.get("/warmup", headers={"Origin": "https://vaanisetu.pages.dev"}),
            )
            assert r1.json()["models_loaded"] is True
            assert r2.json()["models_loaded"] is True
            return [r1.status_code, r2.status_code]

    statuses = asyncio.run(_run_concurrent_warmup())
    assert statuses == [200, 200]
    assert load_calls == {"asr": 1, "mt": 1, "tts": 1}


def test_warmup_origin_and_rate_limit_credit_protection() -> None:
    stub_runtime = PipelineRuntime(
        vad_factory=lambda: SimpleNamespace(),  # type: ignore[arg-type, return-value]
        asr=SimpleNamespace(reset_session=lambda: None),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(),  # type: ignore[arg-type]
        mt=SimpleNamespace(),  # type: ignore[arg-type]
        tts=SimpleNamespace(),  # type: ignore[arg-type]
    )
    app = create_app(runtime=stub_runtime, security_policy=SecurityPolicy(api_key="guard-secret"))
    client = TestClient(app)

    assert client.get("/warmup").status_code == 403
    assert client.get("/warmup", headers={"Origin": "https://evil.example"}).status_code == 403
    assert (
        client.get(
            "/warmup",
            headers={"Origin": "https://vaanisetu.pages.dev", "X-API-Key": "wrong"},
        ).status_code
        == 403
    )

    for _ in range(4):
        ok_resp = client.get(
            "/warmup",
            headers={
                "Origin": "https://vaanisetu.pages.dev",
                "X-Forwarded-For": "203.0.113.10",
            },
        )
        assert ok_resp.status_code == 200

    throttled = client.get(
        "/warmup",
        headers={
            "Origin": "https://vaanisetu.pages.dev",
            "X-Forwarded-For": "203.0.113.10",
        },
    )
    assert throttled.status_code == 429

    other_ip = client.get(
        "/warmup",
        headers={
            "X-API-Key": "guard-secret",
            "X-Forwarded-For": "203.0.113.11",
        },
    )
    assert other_ip.status_code == 200


def test_ws_gpu_semaphore_serializes_concurrent_sessions() -> None:
    import asyncio
    from unittest.mock import MagicMock

    from backend.api.ws_stream import S2SSessionHandler
    from backend.pipeline.vad_endpointing import VADSegment

    active_state = {"current": 0, "max_seen": 0}

    class AsyncTrackingHandler(S2SSessionHandler):
        async def _process_turn(self, segment: VADSegment) -> None:
            active_state["current"] += 1
            active_state["max_seen"] = max(active_state["max_seen"], active_state["current"])
            await asyncio.sleep(0.04)
            active_state["current"] -= 1

    async def _run_concurrent() -> None:
        gpu_sem = asyncio.Semaphore(1)
        stub_rt = PipelineRuntime(
            vad_factory=lambda: SimpleNamespace(reset=lambda: None, process_frame=lambda _: []),  # type: ignore[arg-type, return-value]
            asr=SimpleNamespace(reset_session=lambda: None),  # type: ignore[arg-type]
            punctuator=SimpleNamespace(),  # type: ignore[arg-type]
            mt=SimpleNamespace(),  # type: ignore[arg-type]
            tts=SimpleNamespace(),  # type: ignore[arg-type]
        )
        from backend.core.hometown_resolver import HometownResolver

        resolver = HometownResolver()
        match = resolver.resolve("Chennai")
        h1 = AsyncTrackingHandler(
            MagicMock(),
            stub_rt,
            resolver,
            initial_match=match,
            initial_speaker="Charvi",
            gpu_semaphore=gpu_sem,
        )
        h2 = AsyncTrackingHandler(
            MagicMock(),
            stub_rt,
            resolver,
            initial_match=match,
            initial_speaker="Charvi",
            gpu_semaphore=gpu_sem,
        )
        seg = VADSegment(pcm16_bytes=b"\x00\x01" * 320, duration_sec=0.02, voiced_duration_sec=0.02)
        await h1._turn_queue.put(seg)
        await h2._turn_queue.put(seg)

        t1 = asyncio.create_task(h1._worker_loop())
        t2 = asyncio.create_task(h2._worker_loop())
        await h1._turn_queue.join()
        await h2._turn_queue.join()
        t1.cancel()
        t2.cancel()

    asyncio.run(_run_concurrent())
    assert active_state["max_seen"] == 1


def test_ws_hourly_session_rate_limit_and_max_session_cap() -> None:
    import pytest
    from starlette.websockets import WebSocketDisconnect

    stub_runtime = PipelineRuntime(
        vad_factory=lambda: SimpleNamespace(reset=lambda: None, process_frame=lambda _f: []),  # type: ignore[arg-type, return-value]
        asr=SimpleNamespace(reset_session=lambda: None),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(),  # type: ignore[arg-type]
        mt=SimpleNamespace(),  # type: ignore[arg-type]
        tts=SimpleNamespace(),  # type: ignore[arg-type]
    )
    app = create_app(
        runtime=stub_runtime,
        idle_timeout_sec=10.0,
        max_session_sec=0.15,
    )
    client = TestClient(app)

    headers = {
        "Origin": "https://vaanisetu.pages.dev",
        "X-Forwarded-For": "198.51.100.42",
    }
    with client.websocket_connect("/v1/s2s/stream?target_lang=ta", headers=headers) as ws:
        assert ws.receive_json()["type"] == "ready"
        cap_msg = ws.receive_json()
        assert cap_msg["type"] == "session_limit"
        assert "reconnect" in cap_msg["message"].lower()

    for _ in range(11):
        with client.websocket_connect(
            "/v1/s2s/stream?target_lang=ta",
            headers={"Origin": "https://vaanisetu.pages.dev", "X-Forwarded-For": "198.51.100.42"},
        ) as ws:
            assert ws.receive_json()["type"] == "ready"

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            "/v1/s2s/stream?target_lang=ta",
            headers={"Origin": "https://vaanisetu.pages.dev", "X-Forwarded-For": "198.51.100.42"},
        ) as ws:
            ws.receive_json()
    assert exc_info.value.code == 1008


def test_verify_cloudrun_l4_script_e2e_and_report_output(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import json
    import socket
    import threading
    import time

    import uvicorn

    from scripts.verify_cloudrun_l4 import build_ws_url, has_target_script, verify_live_cloudrun

    assert has_target_script("வணக்கம்", "ta") is True
    assert has_target_script("hello", "ta") is False
    assert has_target_script("नमस्ते", "hi") is True
    assert "wss://demo.a.run.app/v1/s2s/stream" in build_ws_url(
        "https://demo.a.run.app", target_lang="ta", hometown="Chennai", api_key="k1"
    )

    from backend.pipeline.interfaces import ASRResult, TTSChunk, VADSegment

    class StubVAD:
        def __init__(self) -> None:
            self._buf = bytearray()

        def reset(self) -> None:
            self._buf.clear()

        def process_frame(self, chunk: bytes):
            self._buf.extend(chunk)
            return []

        def flush(self):
            if not self._buf:
                return None
            raw = bytes(self._buf)
            self._buf.clear()
            return VADSegment(pcm16_bytes=raw[:3200], duration_sec=0.1, voiced_duration_sec=0.1)

    class StubASR:
        def reset_session(self) -> None:
            return None

        def transcribe_pcm16(self, _pcm16: bytes, **_kwargs):
            return ASRResult(text="नमस्ते", lang="hi", confidence=0.99)

    class StubMT:
        def translate(self, _text: str, src_flores: str, tgt_flores: str) -> str:
            return "வணக்கம்" if tgt_flores.startswith("tam") else "नमस्ते"

    class StubTTS:
        sample_rate = 24_000

        def synthesize_stream(self, _text: str, **_kwargs):
            yield TTSChunk(pcm16_bytes=b"\x01\x00" * 480, is_final=True)

    stub_runtime = PipelineRuntime(
        vad_factory=StubVAD,  # type: ignore[arg-type]
        asr=StubASR(),  # type: ignore[arg-type]
        punctuator=SimpleNamespace(restore=lambda text, lang="hi": text),  # type: ignore[arg-type]
        mt=StubMT(),  # type: ignore[arg-type]
        tts=StubTTS(),  # type: ignore[arg-type]
    )
    app = create_app(runtime=stub_runtime)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        ws="websockets-sansio",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)

    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    report_file = tmp_path / "cloudrun_l4_live_report.json"
    try:
        report = asyncio.run(
            verify_live_cloudrun(
                f"http://127.0.0.1:{port}",
                report_path=report_file,
                max_warm_health_ms=2000.0,
            )
        )
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)

    assert report["security_gates"]["evil_origin_warmup_status"] == 403
    assert report["security_gates"]["evil_origin_ws_rejected"] is True
    assert report["health"]["warm_status"] == 200
    assert report["warmup"]["models_loaded"] is True
    assert len(report["turns"]) >= 2
    saved = json.loads(report_file.read_text(encoding="utf-8"))
    assert saved["turns"][0]["pcm_bytes"] > 0
