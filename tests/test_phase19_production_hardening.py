"""Phase 19 production hardening & performance test suite."""

from __future__ import annotations

import inspect
import io
import json
import struct
import tempfile
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.agents.agent_store import AgentStore
from backend.agents.compliance import GuardrailsConfig
from backend.agents.telephony import CampaignManager
from backend.api.preferences import PreferencesStore, SpeechPreferencesPayload
from backend.api.ws_stream import PipelineRuntime, create_app
from backend.core.model_gateway import ModelRegistry, get_vram_telemetry
from backend.pipeline.clause_chunker import split_streaming_clauses
from backend.pipeline.local_rtx_profile import MithiFlashStreamingTTS, build_mock_runtime
from backend.pipeline.translator import CTranslate2MT
from backend.storage.sqlite_store import VaaniStateStore


def _make_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n, *([500] * n)))
    return buf.getvalue()


def test_sqlite_wal_persists_preferences_across_restart() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "prefs.db"
        store1 = VaaniStateStore(db)
        assert store1.wal_enabled is True
        p1 = PreferencesStore(state_store=store1)
        p1.update(
            "client_a",
            SpeechPreferencesPayload(
                default_output_lang="ta",
                hometown_label="Chennai",
                voice_persona="satvik",
                pace=1.15,
                pitch=0.1,
                asr_mode="codemix",
            ),
        )

        # Fresh store simulating server restart
        store2 = VaaniStateStore(db)
        p2 = PreferencesStore(state_store=store2)
        loaded = p2.get("client_a")
        assert loaded["default_output_lang"] == "ta"
        assert loaded["voice_persona"] == "satvik"
        assert loaded["asr_mode"] == "codemix"
        assert store2.status()["audio_bytes_persisted"] == 0


def test_sqlite_wal_persists_agents_versions_and_insights_across_restart() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "agents.db"
        store1 = VaaniStateStore(db)
        a1 = AgentStore(state_store=store1)
        created = a1.create_agent(
            {
                "name": "Rural Telemedicine Desk",
                "default_language": "te",
                "system_prompt": "Polite AI assistant recorded for patient assistance.",
            }
        )
        aid = created["agent_id"]
        a1.update_agent(aid, {"name": "Rural Telemedicine v2"})
        a1.record_execution(
            aid,
            {
                "execution_id": "exec_persist_01",
                "source": "live_rtx4060",
                "language": "te",
                "status": "completed",
                "task_completed": True,
                "waterfall_ms": {"e2e_ttfa_ms": 489.2},
            },
        )

        store2 = VaaniStateStore(db)
        a2 = AgentStore(state_store=store2)
        reloaded = a2.get_agent(aid)
        assert reloaded["name"] == "Rural Telemedicine v2"
        assert reloaded["draft_version"] == 2
        ins = a2.get_insights(aid)
        assert any(r["execution_id"] == "exec_persist_01" for r in ins["executions"])


def test_sqlite_wal_persists_campaigns_without_raw_phone_pii() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "campaigns.db"
        store1 = VaaniStateStore(db)
        cm1 = CampaignManager(state_store=store1)
        csv_text = (
            "phone,name,hometown,target_lang,dnd_opt_out\n"
            "+919876543210,Ananya Rao,Hyderabad,te,false\n"
        )
        created = cm1.create_campaign(
            name="OPD Followup",
            agent_id="agent_hospital_opd",
            provider="browser_webrtc",
            csv_content=csv_text,
            guardrails=GuardrailsConfig(),
        )
        cid = created["campaign_id"]

        raw_db_text = json.dumps(store1.list_campaigns())
        assert "9876543210" not in raw_db_text

        store2 = VaaniStateStore(db)
        cm2 = CampaignManager(state_store=store2)
        execs = cm2.get_executions(cid)
        assert execs["total_rows"] == 1
        assert execs["executions"][0]["phone_masked"].endswith("3210")


def test_sqlite_wal_persists_clone_profiles_zero_audio_across_app_reboot(monkeypatch) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "studio.db"
        monkeypatch.setenv("VAANISETU_STATE_DB_PATH", str(db))

        app1 = create_app(runtime=build_mock_runtime())
        with TestClient(app1) as client1:
            wav = _make_wav_bytes(0.4)
            resp = client1.post(
                "/api/v1/studio/voice-clone-profile",
                files={"file": ("sample.wav", wav, "audio/wav")},
                data={
                    "profile_name": "Kisan Host",
                    "target_lang": "hi",
                    "dpdp_consent_confirmed": "true",
                },
            )
            assert resp.status_code == 200
            assert resp.json()["raw_audio_retained"] is False
            assert resp.json()["bytes_stored_on_disk"] == 0

        app2 = create_app(runtime=build_mock_runtime())
        with TestClient(app2) as client2:
            voices = client2.get("/api/v1/studio/voices").json()
            assert any(p["profile_name"] == "Kisan Host" for p in voices["cloned_profiles"])


def test_ctranslate2_mt_multi_model_lru_cache_and_cache_bypass(monkeypatch) -> None:
    monkeypatch.setenv("VAANISETU_MT_CACHE_MODELS", "3")
    monkeypatch.setenv("VAANISETU_MT_BEAM_SIZE", "1")
    mt = CTranslate2MT(ct2_models_dir=Path("."))
    assert hasattr(mt, "_models")
    assert mt._max_cached_models == 3
    assert mt._beam_size == 1
    assert "cache_bypass" in inspect.signature(mt.translate).parameters

    # Verify cache_bypass=True forces direct execution rather than hitting _tx_cache
    mt._tx_cache[("eng_Latn", "hin_Deva", "Cached phrase")] = "STALE_VALUE"
    assert (
        mt.translate("Cached phrase", "eng_Latn", "hin_Deva", cache_bypass=False)
        == "STALE_VALUE"
    )

    # When cache_bypass=True, _ensure_loaded will execute cleanly with mock bundle
    calls = {"n": 0}

    def _fake_ensure(model_id: str) -> None:
        calls["n"] += 1
        mt._translator = SimpleNamespace(
            translate_batch=lambda *_a, **_kw: [SimpleNamespace(hypotheses=[["fresh"]])]
        )
        mt._tokenizer = lambda batch, truncation=True: {"input_ids": [[1, 2]]}  # type: ignore[assignment]
        mt._tokenizer.convert_ids_to_tokens = lambda ids: ["tok"]  # type: ignore[attr-defined]
        mt._tokenizer.convert_tokens_to_ids = lambda toks: [1]  # type: ignore[attr-defined]
        mt._tokenizer.decode = lambda *_a, **_kw: "ताज़ा अनुवाद"  # type: ignore[attr-defined]
        mt._processor = SimpleNamespace(
            preprocess_batch=lambda items, **_kw: items,
            postprocess_batch=lambda items, **_kw: items,
        )
        mt._active_model_id = model_id

    monkeypatch.setattr(mt, "_ensure_loaded", _fake_ensure)
    fresh = mt.translate("Cached phrase", "eng_Latn", "hin_Deva", cache_bypass=True)
    assert calls["n"] == 1
    assert fresh == "ताज़ा अनुवाद"
    # Unbypassed cache remains clean / unpolluted by stale value unless updated intentionally
    assert mt._tx_cache[("eng_Latn", "hin_Deva", "Cached phrase")] == "STALE_VALUE"


def test_mithi_streaming_cache_bypass_and_clause_chunker_tuning() -> None:
    sig = inspect.signature(split_streaming_clauses)
    assert int(sig.parameters["first_max_chars"].default) <= 18
    clauses = split_streaming_clauses(
        "Please bring your OPD card to room number twelve immediately"
    )
    assert len(clauses) >= 2
    assert len(clauses[0]) <= 22

    tts = MithiFlashStreamingTTS(cache_dir=Path("."))
    assert "cache_bypass" in inspect.signature(tts.synthesize_stream).parameters

    synth_calls = {"n": 0}

    class _FakeMithi:
        def synthesize(self, clause: str, lang: str = "hi", voice: str = "charvi"):
            synth_calls["n"] += 1
            return [0.05] * 240

    tts._ensure_loaded = lambda: _FakeMithi()  # type: ignore[method-assign]
    list(tts.synthesize_stream("नमस्ते", tgt_lang="hi", cache_bypass=False))
    assert synth_calls["n"] == 1
    # Cached hit skips synth
    list(tts.synthesize_stream("नमस्ते", tgt_lang="hi", cache_bypass=False))
    assert synth_calls["n"] == 1
    # cache_bypass=True forces re-synthesis
    list(tts.synthesize_stream("नमस्ते", tgt_lang="hi", cache_bypass=True))
    assert synth_calls["n"] == 2


def test_ws_stream_propagates_cache_bypass_and_config_ack() -> None:
    seen_bypass: list[bool] = []
    base = build_mock_runtime()

    class _SpyMT:
        def translate(
            self, text: str, src_flores: str, tgt_flores: str, *, cache_bypass: bool = False
        ) -> str:
            seen_bypass.append(cache_bypass)
            return base.mt.translate(text, src_flores, tgt_flores)

    class _SpyTTS:
        sample_rate = 24000

        def synthesize_stream(
            self,
            text: str,
            *,
            tgt_lang: str,
            speaker: str = "auto",
            cancel_event: threading.Event | None = None,
            cache_bypass: bool = False,
        ):
            seen_bypass.append(cache_bypass)
            yield from base.tts.synthesize_stream(
                text, tgt_lang=tgt_lang, speaker=speaker, cancel_event=cancel_event
            )

    rt = PipelineRuntime(
        vad_factory=base.vad_factory,
        asr=base.asr,
        punctuator=base.punctuator,
        mt=_SpyMT(),  # type: ignore[arg-type]
        tts=_SpyTTS(),  # type: ignore[arg-type]
    )
    app = create_app(runtime=rt)
    with TestClient(app) as client:
        with client.websocket_connect(
            "/v1/s2s/stream?target_lang=ta&cache_bypass=true",
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ) as ws:
            ws.send_text(json.dumps({"type": "config", "cache_bypass": True}))
            ack: dict[str, object] | None = None
            for _ in range(5):
                msg = ws.receive()
                if msg.get("text"):
                    ev = json.loads(msg["text"])
                    if ev.get("type") == "config_ack":
                        ack = ev
                        break
            assert ack is not None
            assert ack["cache_bypass"] is True

            ws.send_bytes(b"\x00\x10" * 16_000)
            ws.send_text(json.dumps({"type": "flush"}))
            frames = []
            for _ in range(10):
                msg = ws.receive()
                if msg.get("text"):
                    ev = json.loads(msg["text"])
                    frames.append(ev)
                    if ev.get("type") == "metrics":
                        break
            assert any(ev.get("type") == "metrics" for ev in frames)
    assert seen_bypass == [True, True]


def test_vram_telemetry_gateway_and_studio_dub_line() -> None:
    vram = get_vram_telemetry()
    assert {"cuda_available", "used_gb", "budget_gb", "within_budget"} <= set(vram.keys())

    snap = ModelRegistry().snapshot()
    assert snap["third_party_ai_proxies"] == 0
    assert "vram" in snap

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["version"] == "1.0.0"
        assert health["platform_version"] == "2.0.0"
        assert health["persistence"]["audio_bytes_persisted"] == 0

        dub_resp = client.post(
            "/api/v1/studio/dub-line",
            json={
                "block_id": "block_42",
                "text": "Welcome to Madurai",
                "src_lang": "en",
                "target_lang": "ta",
                "voice_persona": "charvi",
                "pace": 1.05,
                "cache_bypass": True,
            },
        )
        assert dub_resp.status_code == 200
        body = dub_resp.json()
        assert body["block_id"] == "block_42"
        assert body["bytes_stored_on_disk"] == 0
        assert len(body["audio_wav_b64"]) > 20


def test_agent_ws_supports_barge_in_interrupt() -> None:
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        with client.websocket_connect(
            "/api/v1/agents/agent_hospital_opd/call",
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ) as ws:
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "call_ready"
            disclosure = json.loads(ws.receive_text())
            assert disclosure["type"] == "agent_turn"

            ws.send_text(json.dumps({"type": "barge_in"}))
            barge_ack = None
            for _ in range(6):
                msg = ws.receive()
                if msg.get("text"):
                    ev = json.loads(msg["text"])
                    if ev.get("type") == "barge_in_ack":
                        barge_ack = ev
                        break
            assert barge_ack is not None


def test_web_self_hosted_threejs_and_strict_csp_files() -> None:
    root = Path(__file__).resolve().parent.parent
    three_js = root / "app_mobile_web" / "web" / "vendor" / "three.min.js"
    assert three_js.is_file() and three_js.stat().st_size > 500_000

    headers = (root / "app_mobile_web" / "web" / "_headers").read_text(encoding="utf-8")
    assert "cdn.jsdelivr.net" not in headers
    assert "script-src 'self'" in headers

    orb_js = (root / "app_mobile_web" / "web" / "vaanisetu_3d_orb.js").read_text(encoding="utf-8")
    assert "vendor/three.min.js" in orb_js
    assert "cdn.jsdelivr.net" not in orb_js
