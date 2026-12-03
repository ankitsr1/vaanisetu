"""Tests for Phase 3 HardwareRouter, CT2 parity gate, SHA-256 manifests, VITS & Edge API."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.edge.hardware_router import (
    FLAGSHIP_PACK_ID,
    DeviceTelemetry,
    ExecutionTier,
    HardwareRouter,
)
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
)
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from edge_export.build_pack_manifest import (
    build_default_manifest,
    validate_manifest_document,
    verify_file_sha256,
)
from edge_export.distill_vits_recipe import LOW_RESOURCE_VITS_LANGS, build_vits_recipe_plan
from edge_export.export_mt_ct2 import compute_chrf_pp, evaluate_parity_gate


class _DummyASR(BaseASR):
    def transcribe_pcm16(
        self, pcm16_bytes, *, sample_rate=16000, voiced_duration_sec=None, lang=None
    ):
        return ASRResult(text="ok", lang=lang or "hi", confidence=0.99)

    def reset_session(self) -> None:
        pass


class _DummyPunct(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _DummyMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        return text


class _DummyTTS(BaseTTS):
    sample_rate = 24_000

    def synthesize_stream(self, text, *, tgt_lang, speaker="auto", cancel_event=None):
        return iter(())


def test_hardware_router_flagship_midrange_cloud_and_failover() -> None:
    router = HardwareRouter()

    # Tier 1 Flagship Edge when >= 8 GB RAM and Flagship pack downloaded
    d1 = router.select_tier(
        DeviceTelemetry(
            total_ram_gb=8.0,
            free_ram_gb=4.2,
            free_storage_gb=12.0,
            downloaded_packs=(FLAGSHIP_PACK_ID,),
            target_lang="ta",
        )
    )
    assert d1.tier == ExecutionTier.FLAGSHIP_EDGE
    assert d1.edge_ready is True
    assert d1.asr_backend == "adidsh/indic-transcribe-core-int8-onnx"

    # Tier 2 Mid-Range Edge when 4-6 GB RAM and language in 11 major languages
    d2 = router.select_tier(
        DeviceTelemetry(
            total_ram_gb=6.0,
            free_ram_gb=2.4,
            free_storage_gb=4.0,
            downloaded_packs=("tier2-midrange-ta",),
            target_lang="ta",
        )
    )
    assert d2.tier == ExecutionTier.MIDRANGE_EDGE
    assert d2.tts_backend == "Oomni/mithi-v1-flash"

    # Low-resource language on 6 GB phone falls back to Cloud Streaming (not Mithi)
    d3_lr = router.select_tier(
        DeviceTelemetry(
            total_ram_gb=6.0,
            free_ram_gb=2.4,
            free_storage_gb=4.0,
            downloaded_packs=("tier2-midrange-ta",),
            target_lang="brx",
        )
    )
    assert d3_lr.tier == ExecutionTier.CLOUD_STREAMING

    # Network degradation (> 450 ms RTT) fails over automatically to cached Edge pack
    d_failover = router.select_tier(
        DeviceTelemetry(
            total_ram_gb=6.0,
            free_ram_gb=2.2,
            free_storage_gb=4.0,
            network_rtt_ms=620.0,
            downloaded_packs=("tier2-midrange-hi",),
            target_lang="hi",
        )
    )
    assert d_failover.tier == ExecutionTier.MIDRANGE_EDGE
    assert d_failover.failover_active is True

    # Thermal throttle or low RAM offloads to Cloud WS to avoid Android OOM
    d_thermal = router.select_tier(
        DeviceTelemetry(
            total_ram_gb=8.0,
            free_ram_gb=4.5,
            free_storage_gb=10.0,
            downloaded_packs=(FLAGSHIP_PACK_ID,),
            thermal_throttled=True,
            network_rtt_ms=60.0,
            target_lang="hi",
        )
    )
    assert d_thermal.tier == ExecutionTier.CLOUD_STREAMING


def test_pack_manifest_sha256_integrity_and_license_gate(tmp_path) -> None:
    manifest = build_default_manifest()
    validate_manifest_document(manifest)
    assert len(manifest["packs"]) >= 15

    # Verify SHA-256 verification catches tampered bytes
    pack_file = tmp_path / "sample.onnx"
    pack_file.write_bytes(b"valid onnx payload")
    import hashlib

    good_sha = hashlib.sha256(b"valid onnx payload").hexdigest()
    verify_file_sha256(pack_file, good_sha)

    pack_file.write_bytes(b"tampered onnx payload")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_file_sha256(pack_file, good_sha)

    # Reject CC-BY-NC-4.0 checkpoint in manifest
    bad_manifest = json.loads(json.dumps(manifest))
    bad_manifest["packs"][0]["license"] = "CC-BY-NC-4.0"
    with pytest.raises(PermissionError, match="Blocked non-commercial license"):
        validate_manifest_document(bad_manifest)


def test_ct2_parity_gate_enforces_chrf_and_target_script() -> None:
    assert compute_chrf_pp("यह एक परीक्षण वाक्य है।", "यह एक परीक्षण वाक्य है।") == 100.0
    ok = evaluate_parity_gate(
        src_lang="hi",
        tgt_lang="ta",
        model_id="ai4bharat/indictrans2-indic-indic-dist-320M",
        ref_translation="இது கலை வடிவில் தனித்துவமானது",
        int8_translation="இது கலை வடிவில் தனித்துவமானது",
    )
    assert ok.passed is True

    bad_drop = evaluate_parity_gate(
        src_lang="hi",
        tgt_lang="ta",
        model_id="ai4bharat/indictrans2-indic-indic-dist-320M",
        ref_translation="ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை",
        int8_translation="வேறு ஏதோ தவறான சொல்",
    )
    assert bad_drop.passed is False
    assert "chrF++ relative drop" in bad_drop.error


def test_vits_recipe_covers_11_low_resource_langs_and_blocks_nc() -> None:
    assert len(LOW_RESOURCE_VITS_LANGS) == 11
    plan = build_vits_recipe_plan("sat")
    assert plan.output_filename == "vaanisetu_vits_sat_int8.onnx"
    assert plan.max_target_size_mb == 80.0
    with pytest.raises(PermissionError, match="Blocked non-commercial license"):
        build_vits_recipe_plan("sat", source_license="CC-BY-NC-4.0")


def test_edge_api_packs_and_route_endpoints() -> None:
    runtime = PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
        asr=_DummyASR(),
        punctuator=_DummyPunct(),
        mt=_DummyMT(),
        tts=_DummyTTS(),
    )
    app = create_app(runtime=runtime)
    client = TestClient(app)

    packs_resp = client.get("/v1/edge/packs", params={"tier": "MIDRANGE_EDGE", "lang": "ta"})
    assert packs_resp.status_code == 200
    assert packs_resp.json()["count"] >= 2

    route_resp = client.post(
        "/v1/edge/route",
        json={
            "total_ram_gb": 6.0,
            "free_ram_gb": 2.5,
            "free_storage_gb": 5.0,
            "hometown": "Madurai",
            "downloaded_packs": ["tier2-midrange-ta"],
        },
    )
    assert route_resp.status_code == 200
    body = route_resp.json()
    assert body["target_lang"] == "ta"
    assert body["tier"] == "MIDRANGE_EDGE"


def test_mt_worker_preserves_loaded_model_when_new_direction_fails(tmp_path) -> None:
    worker_py = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, '.')\n"
        "import scripts.mt_worker as mw\n"
        "eng = mw.IndicTrans2Engine(device='cpu')\n"
        "eng._active_model_id = mw.INDIC_INDIC_MODEL_ID\n"
        "eng._model = object()\n"
        "def fake_resolve(model_id, token):\n"
        "    if model_id == mw.EN_INDIC_MODEL_ID:\n"
        "        raise OSError('GatedRepoError: 403')\n"
        "    return model_id\n"
        "eng._resolve_model_source = fake_resolve\n"
        "def fake_translate(text, s, t):\n"
        "    mid = mw.select_mt_model_id(s, t)\n"
        "    eng._ensure_loaded(mid)\n"
        "    return f'{s}->{t}:{text}'\n"
        "eng.translate = fake_translate\n"
        "raise SystemExit(mw.serve_stdio(eng))\n"
    )
    script_file = tmp_path / "run_hotfix_check.py"
    script_file.write_text(worker_py, encoding="utf-8")

    with subprocess.Popen(
        [sys.executable, str(script_file)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        assert proc.stdin is not None and proc.stdout is not None
        # 1. Fail on gated direction
        bad_req = {
            "op": "translate",
            "text": "hi",
            "src_flores": "eng_Latn",
            "tgt_flores": "hin_Deva",
        }
        proc.stdin.write(json.dumps(bad_req) + "\n")
        proc.stdin.flush()
        err_resp = json.loads(proc.stdout.readline())
        assert err_resp["ok"] is False
        assert err_resp["preserved_active_model"] == "ai4bharat/indictrans2-indic-indic-1B"

        # 2. Subsequent Indic<->Indic request succeeds in the SAME worker without reload
        ok_req = {
            "op": "translate",
            "text": "test",
            "src_flores": "tel_Telu",
            "tgt_flores": "mar_Deva",
        }
        proc.stdin.write(json.dumps(ok_req) + "\n")
        proc.stdin.flush()
        ok_resp = json.loads(proc.stdout.readline())
        assert ok_resp["ok"] is True
        assert ok_resp["translated_text"] == "tel_Telu->mar_Deva:test"

        proc.stdin.write(json.dumps({"op": "unload"}) + "\n")
        proc.stdin.flush()
        assert proc.wait(timeout=5) == 0
