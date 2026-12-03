"""Tests for Phase 11 VC Demo 8GB RTX profile, Domain glossaries, ZeroGPU Space & Mobile CI."""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from backend.app import create_configured_app
from backend.pipeline.local_rtx_profile import (
    LOCAL_RTX_8GB_MAX_VRAM_GB,
    AutoDownloadCTranslate2MT,
    IndicConformerSherpaASR,
    MithiFlashStreamingTTS,
    build_local_rtx_8gb_runtime,
    build_mock_runtime,
    parse_license_mode,
    parse_runtime_profile,
    resolve_external_cache_dir,
    safe_extract_tar,
)
from backend.pipeline.register_agent import RegisterToneAdapter, SpeechDomain
from scripts.deploy_hf_zerogpu_space import deploy_space, validate_space_bundle
from scripts.qr_terminal import render_qr_ascii

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_local_rtx_8gb_profile_cache_and_commercial_clean_enforcement(
    tmp_path: Path, monkeypatch
) -> None:
    assert LOCAL_RTX_8GB_MAX_VRAM_GB <= 5.5
    assert parse_runtime_profile("local_rtx_8gb").value == "local_rtx_8gb"
    assert parse_license_mode("commercial_clean").value == "commercial_clean"

    ext_cache = resolve_external_cache_dir(tmp_path / "ext_cache")
    assert not ext_cache.resolve().is_relative_to(ROOT_DIR.resolve())

    # commercial_clean must build MIT/Apache-2.0 stack and block Indic-Transcribe-core
    clean_rt = build_local_rtx_8gb_runtime(
        cache_dir=ext_cache,
        license_mode="commercial_clean",
        device="cpu",
    )
    assert isinstance(clean_rt.asr, IndicConformerSherpaASR)
    assert isinstance(clean_rt.mt, AutoDownloadCTranslate2MT)
    assert isinstance(clean_rt.tts, MithiFlashStreamingTTS)

    with pytest.raises(PermissionError, match="commercial_clean"):
        build_local_rtx_8gb_runtime(
            cache_dir=ext_cache,
            license_mode="commercial_clean",
            asr_backend="indic_transcribe",
        )

    monkeypatch.setenv("VAANISETU_PROFILE", "cloud_l4")
    monkeypatch.setenv("VAANISETU_LICENSE_MODE", "commercial_clean")
    app = create_configured_app()
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["license_mode"] == "commercial_clean"
    with pytest.raises(PermissionError, match="commercial_clean"):
        client.get("/warmup", headers={"Origin": "https://vaanisetu.pages.dev"})


def test_safe_extract_tar_extracts_valid_and_blocks_cwe22_traversal(tmp_path: Path) -> None:
    good_tar = tmp_path / "good.tar"
    with tarfile.open(good_tar, "w") as tf:
        data = b"ct2-ok"
        info = tarfile.TarInfo(name="indic/model.bin")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    out_dir = tmp_path / "dest"
    safe_extract_tar(good_tar, out_dir)
    assert (out_dir / "indic" / "model.bin").read_bytes() == b"ct2-ok"

    evil_tar = tmp_path / "evil.tar"
    with tarfile.open(evil_tar, "w") as tf:
        data = b"pwn"
        info = tarfile.TarInfo(name="../../escape.txt")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    with pytest.raises(PermissionError, match="Blocked unsafe archive"):
        safe_extract_tar(evil_tar, out_dir)


def test_register_domain_glossaries_and_ws_domain_config_flow(monkeypatch) -> None:
    adapter = RegisterToneAdapter()
    assert adapter.parse_domain("medical") == SpeechDomain.MEDICAL
    assert (
        adapter.prepare_for_mt("Check bp, ecg, and spo2 at opd", tone="neutral", domain="medical")
        == "Check BP, ECG, and SpO2 at OPD"
    )
    assert (
        adapter.prepare_for_mt("Share pnr and upi at irctc", tone="neutral", domain="travel")
        == "Share PNR and UPI at IRCTC"
    )
    assert (
        adapter.prepare_for_mt("Verify kyc, ifsc, aadhaar otp", tone="neutral", domain="banking")
        == "Verify KYC, IFSC, Aadhaar OTP"
    )

    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    monkeypatch.setenv("VAANISETU_LICENSE_MODE", "commercial_clean")
    mock_rt = build_mock_runtime()
    from backend.api.ws_stream import create_app

    app = create_app(runtime=mock_rt)
    client = TestClient(app)
    assert client.get("/health").json()["profile"] == "mock"

    with client.websocket_connect(
        "/v1/s2s/stream?target_lang=ta&domain=medical",
        headers={"Origin": "https://vaanisetu.pages.dev"},
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_text(json.dumps({"type": "config", "hometown": "Madurai", "domain": "banking"}))
        ack = ws.receive_json()
        assert ack["type"] == "config_ack"
        assert ack["domain"] == "banking"

        ws.send_bytes(b"\x01\x00" * 512)
        ws.send_text(json.dumps({"type": "flush"}))
        seen_metrics = None
        while True:
            msg = ws.receive()
            if "text" in msg and msg["text"]:
                payload = json.loads(msg["text"])
                if payload.get("type") == "metrics":
                    seen_metrics = payload
                    break
        assert seen_metrics is not None
        assert seen_metrics["profile"] == "mock"
        assert seen_metrics["domain"] == "banking"


def test_hf_zerogpu_space_bundle_dry_run_and_qr_terminal() -> None:
    import spaces.vaanisetu_live.app as space_app

    assert len(space_app.SPACE_LANGUAGE_OPTIONS) == 23
    iso, flores = space_app.resolve_space_target("Hindi — हिन्दी (Kanpur / Delhi / Lucknow)")
    assert (iso, flores) == ("hi", "hin_Deva")

    bundle = validate_space_bundle()
    assert bundle["sdk"] == "gradio"
    assert bundle["suggested_hardware"] == "zero-a10g"

    dry = deploy_space(dry_run=True)
    assert dry["dry_run"] is True
    assert dry["deployed"] is False
    assert "huggingface.co/spaces/ankitsrhbtu/vaanisetu-live" in dry["space_url"]

    qr_art = render_qr_ascii("https://vaanisetu.pages.dev/?backend=wss://demo.trycloudflare.com")
    assert len(qr_art.splitlines()) >= 3


def test_start_vc_demo_ps1_mobile_ci_yaml_and_vc_data_room_docs() -> None:
    ps_src = (ROOT_DIR / "scripts" / "start_vc_demo.ps1").read_text(encoding="utf-8")
    for token in (
        "local_rtx_8gb",
        "commercial_clean",
        "VAANISETU_CACHE_DIR",
        "trycloudflare",
        "scripts.qr_terminal",
        "https://vaanisetu.pages.dev/?backend=",
    ):
        assert token in ps_src

    wf_path = ROOT_DIR / ".github" / "workflows" / "build_mobile.yml"
    wf = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    assert "jobs" in wf
    assert "build-android-apk" in wf["jobs"]
    assert "build-ios-unsigned" in wf["jobs"]
    wf_raw = wf_path.read_text(encoding="utf-8")
    assert "-arm64-v8a.apk" in wf_raw
    assert "-unsigned.ipa" in wf_raw

    for doc_name, key_phrase in (
        ("VC_DATA_ROOM.md", "330.67 MB"),
        ("COMPETITIVE_BENCHMARK.md", "Gemini 4 Live"),
        ("ENTERPRISE_SDK_SPEC.md", "/v1/s2s/stream"),
        ("MOBILE_OFFLINE_GUIDE.md", "VaaniSetu-v1.3.0-arm64-v8a.apk"),
    ):
        doc_path = ROOT_DIR / "docs" / doc_name
        assert doc_path.is_file(), f"Missing doc: {doc_path}"
        assert key_phrase in doc_path.read_text(encoding="utf-8")


def test_ensure_ct2_pack_downloads_and_resolves_local_tokenizer(
    tmp_path: Path, monkeypatch
) -> None:
    import urllib.request

    from backend.pipeline.local_rtx_profile import ensure_ct2_pack
    from backend.pipeline.translator import CTranslate2MT

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for fname, payload in (
            ("model.bin", b"ct2-weights"),
            ("tokenizer_config.json", b"{}"),
        ):
            info = tarfile.TarInfo(name=f"indictrans2-indic-indic-dist-320M/{fname}")
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
    archive_bytes = buf.getvalue()

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda _req, timeout=180: _FakeResp(archive_bytes)
    )
    ct2_root = ensure_ct2_pack("ai4bharat/indictrans2-indic-indic-dist-320M", tmp_path)
    mt = AutoDownloadCTranslate2MT(cache_dir=tmp_path)
    assert mt.select_model_id("hin_Deva", "tam_Taml") == (
        "ai4bharat/indictrans2-indic-indic-dist-320M"
    )
    assert mt.select_model_id("eng_Latn", "hin_Deva") == (
        "ai4bharat/indictrans2-en-indic-dist-200M"
    )
    assert mt._resolve_hf_source("ai4bharat/indictrans2-indic-indic-dist-320M") == str(
        ct2_root / "indictrans2-indic-indic-dist-320M"
    )

    from backend.pipeline.local_rtx_profile import CT2_MODEL_ID_ALIASES

    assert CT2_MODEL_ID_ALIASES["ai4bharat/indictrans2-indic-indic-1B"] == (
        "ai4bharat/indictrans2-indic-indic-dist-320M"
    )
    _ = CTranslate2MT(ct2_models_dir=ct2_root)


def test_deploy_hf_space_handles_402_pro_gate_gracefully(monkeypatch) -> None:
    import httpx
    from huggingface_hub import HfApi
    from huggingface_hub.errors import HfHubHTTPError

    def _raise_402(*_args, **_kwargs):
        req = httpx.Request("POST", "https://huggingface.co/api/repos/create")
        resp = httpx.Response(402, request=req)
        raise HfHubHTTPError("402 Payment Required", response=resp)

    monkeypatch.setattr(HfApi, "create_repo", _raise_402)
    res = deploy_space(token="dummy-token", dry_run=False)
    assert res["deployed"] is False
    assert "402" in res["blocked_reason"]


def test_mithi_flash_tts_rejects_unsupported_beta_lang(tmp_path: Path) -> None:
    tts = MithiFlashStreamingTTS(cache_dir=tmp_path, device="cpu")
    with pytest.raises(ValueError, match="Beta"):
        list(tts.synthesize_stream("hello", tgt_lang="brx"))


def test_permanent_pages_url_kv_runtime_config_contract() -> None:
    wrangler_cfg = json.loads(
        (ROOT_DIR / "app_mobile_web" / "wrangler.jsonc").read_text(encoding="utf-8")
    )
    kv_bindings = wrangler_cfg.get("kv_namespaces") or []
    assert any(
        b.get("binding") == "VAANISETU_RUNTIME"
        and b.get("id") == "3221229a1b084f6eb2fe9ca437fc77d3"
        for b in kv_bindings
    )

    fn_src = (
        ROOT_DIR / "app_mobile_web" / "functions" / "runtime-config.json.js"
    ).read_text(encoding="utf-8")
    for token in (
        "onRequestGet",
        "VAANISETU_RUNTIME",
        "active_backend_ws",
        "no-store",
        "VALID_BACKEND_RE",
    ):
        assert token in fn_src

    headers_src = (ROOT_DIR / "app_mobile_web" / "web" / "_headers").read_text(
        encoding="utf-8"
    )
    assert "/runtime-config.json" in headers_src

    ps_src = (ROOT_DIR / "scripts" / "start_vc_demo.ps1").read_text(encoding="utf-8")
    for token in (
        "active_backend_ws",
        "3221229a1b084f6eb2fe9ca437fc77d3",
        "https://vaanisetu.pages.dev/",
    ):
        assert token in ps_src


def test_colab_t4_serve_kv_publisher_and_modal_commercial_parity(monkeypatch) -> None:
    import urllib.request

    from scripts.colab_t4_serve import (
        CLOUDFLARE_KV_NAMESPACE_ID,
        publish_kv_backend_url,
    )

    recorded_calls: list[tuple[str, str, str]] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    def _fake_urlopen(req, timeout=15):
        _ = timeout
        body = req.data.decode("utf-8") if req.data else ""
        recorded_calls.append((req.get_method(), req.full_url, body))
        return _FakeResp(b'{"success": true}')

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    ok = publish_kv_backend_url(
        "wss://colab-t4-demo.trycloudflare.com",
        account_id="acct-123",
        api_token="tok-xyz",
    )
    assert ok is True
    assert len(recorded_calls) == 2
    assert recorded_calls[0][0] == "PUT"
    assert CLOUDFLARE_KV_NAMESPACE_ID in recorded_calls[0][1]
    assert recorded_calls[0][1].endswith("/values/active_backend_ws")
    assert recorded_calls[0][2] == "wss://colab-t4-demo.trycloudflare.com"
    assert recorded_calls[1][1].endswith("/values/active_backend_updated_at")

    modal_src = (ROOT_DIR / "deploy" / "modal_app.py").read_text(encoding="utf-8")
    for token in (
        "commercial_clean",
        "build_local_rtx_8gb_runtime",
        "rapidocr-onnxruntime",
        "python-docx",
        "glm-ocr:q8_0",
    ):
        assert token in modal_src


def test_parse_tone_natural_alias_and_ws_handshake(monkeypatch) -> None:
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    adapter = RegisterToneAdapter()
    assert adapter.parse_tone("natural").value == "neutral"
    app = create_configured_app()
    with TestClient(app) as client, client.websocket_connect(
        "/v1/s2s/stream?target_lang=hi&tone=natural&domain=general"
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_json({"type": "config", "target_lang": "hi", "tone": "natural"})
        ack = ws.receive_json()
        assert ack["type"] == "config_ack"
        assert ack["tone"] == "neutral"
        ws.send_json({"type": "barge_in"})
        barge = ws.receive_json()
        assert barge["type"] == "barge_in_ack"



