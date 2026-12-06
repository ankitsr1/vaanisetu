"""Phase 30 tests: Overlapped S2S streaming, parallel Bridge Rooms, Smart AI Frame & AR HUD."""

from __future__ import annotations

import base64
import io
import json
import struct
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.pipeline.clause_chunker import split_mt_streaming_clauses
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    TTSChunk,
)
from backend.pipeline.smart_frame import (
    MAX_WS_HUD_FRAME_BYTES,
    SpatialAnchorTracker,
    assert_commercial_clean_vision_engine,
)
from backend.pipeline.vad_endpointing import SileroVADEndpointing, VADConfig


def _make_signage_png_bytes(lines: list[str] | None = None) -> bytes:
    img = Image.new("RGB", (760, 340), (245, 248, 252))
    draw = ImageDraw.Draw(img)
    draw.rectangle((24, 24, 736, 316), outline=(22, 32, 58), width=4)
    font = ImageFont.load_default(size=24)
    text_lines = lines or [
        "CAUTION 415V MAIN BREAKER PANEL",
        "HELPLINE +91-9810012345",
        "ISOLATE LOCKOUT BEFORE SERVICE",
    ]
    for idx, text in enumerate(text_lines):
        draw.text((48, 56 + idx * 72), text, fill=(15, 23, 42), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()
    return buf.getvalue()


class _FixedASR(BaseASR):
    def __init__(self, text: str, lang: str = "hi") -> None:
        self._text = text
        self._lang = lang

    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        _ = (pcm16_bytes, sample_rate, voiced_duration_sec)
        return ASRResult(text=self._text, lang=lang or self._lang, confidence=0.97, asr_ms=10.0)

    def reset_session(self) -> None:
        return None


class _PassthroughPunct(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _DelayedTailMT(BaseMT):
    """Translates Clause 1 instantaneously and intentionally delays trailing clause MT."""

    def __init__(self, tail_delay_sec: float = 0.35) -> None:
        self.tail_delay_sec = tail_delay_sec
        self.calls: list[str] = []

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        self.calls.append(text)
        if len(self.calls) >= 2:
            time.sleep(self.tail_delay_sec)
        return f"[{tgt_flores}] {text}"


class _FastTTS(BaseTTS):
    sample_rate = 24_000

    def __init__(self, delay_sec: float = 0.0) -> None:
        self.delay_sec = delay_sec

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        _ = (text, tgt_lang, speaker, cancel_event)
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        pcm = struct.pack("<1200h", *([240] * 1200))
        yield TTSChunk(pcm16_bytes=pcm, sample_rate=24_000, is_final=True)


def test_long_unpunctuated_clause_split_preserves_sov_and_streams_overlapped_ttfa() -> None:
    # Preserve simple 8-word SOV single clause
    sov = "confirmed my railway ticket from Kanpur to Chennai"
    assert split_mt_streaming_clauses(sov) == [sov]

    # Split 9+ word unpunctuated Indic turn cleanly so Clause 1 streams before tail MT finishes
    long_indic = "होशंगाबाद मावट तिरकाण उल्लूर कलई वडिवम अलद कई विनय"
    parts = split_mt_streaming_clauses(long_indic)
    assert len(parts) == 2

    mt = _DelayedTailMT(tail_delay_sec=0.35)
    runtime = PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(
            config=VADConfig(base_silence_ms=100, min_trigger_frames=2, min_emit_voiced_sec=0.05),
            prefer_silero=False,
        ),
        asr=_FixedASR(long_indic, lang="hi"),
        punctuator=_PassthroughPunct(),
        mt=mt,
        tts=_FastTTS(),
    )
    app = create_app(runtime=runtime)
    pcm_speech = struct.pack("<512h", *([4500] * 512)) * 5

    with TestClient(app) as client, client.websocket_connect(
        "/v1/s2s/stream?target_lang=ta", headers={"Origin": "https://vaanisetu.pages.dev"}
    ) as ws:
        _ = ws.receive_json()  # ready
        t0 = time.perf_counter()
        ws.send_bytes(pcm_speech)
        ws.send_json({"type": "flush"})

        first_audio_ms: float | None = None
        seen_types: list[str] = []
        while True:
            msg = ws.receive()
            if msg.get("bytes") is not None and first_audio_ms is None:
                first_audio_ms = (time.perf_counter() - t0) * 1000.0
            elif msg.get("text") is not None:
                ev = json.loads(msg["text"])
                seen_types.append(ev["type"])
                if ev["type"] == "metrics":
                    break

        assert "mt_partial" in seen_types
        assert "mt" in seen_types
        # Crucial proof: first audio streamed BEFORE the 350ms trailing MT finished!
        assert first_audio_ms is not None and first_audio_ms < 250.0


def test_bridge_room_parallel_tts_beats_serial_wall_time() -> None:
    app = create_app(
        runtime=PipelineRuntime(
            vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
            asr=_FixedASR("OPD room check"),
            punctuator=_PassthroughPunct(),
            mt=_DelayedTailMT(tail_delay_sec=0.0),
            tts=_FastTTS(delay_sec=0.09),
        )
    )
    with TestClient(app) as client:
        r_create = client.post(
            "/api/v1/rooms",
            json={"host_name": "Host", "host_lang": "en", "title": "Parallel Test"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert r_create.status_code == 200
        code = r_create.json()["room_code"]
        with (
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Host&lang=en",
                headers={"Origin": "https://vaanisetu.pages.dev"},
            ) as ws_en,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Hi&lang=hi",
                headers={"Origin": "https://vaanisetu.pages.dev"},
            ) as ws_hi,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Ta&lang=ta",
                headers={"Origin": "https://vaanisetu.pages.dev"},
            ) as ws_ta,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Te&lang=te",
                headers={"Origin": "https://vaanisetu.pages.dev"},
            ) as ws_te,
        ):
            for sock in (ws_en, ws_hi, ws_ta, ws_te):
                _ = sock.receive_json()

            t0 = time.perf_counter()
            ws_en.send_json(
                {
                    "type": "text",
                    "text": "Proceed to gate four.",
                    "src_lang": "en",
                    "speak": True,
                }
            )
            turns: dict[str, dict[str, Any]] = {}
            for key, sock in (("hi", ws_hi), ("ta", ws_ta), ("te", ws_te)):
                for _ in range(10):
                    ev = sock.receive_json()
                    if ev.get("type") == "room_turn":
                        turns[key] = ev
                        break
            elapsed = time.perf_counter() - t0
            assert len(turns) == 3
            # 4 unique target langs (en, hi, ta, te) * 90ms serial would take >= 0.36s;
            # bounded Semaphore(2) finishes around ~0.18-0.28s.
            assert elapsed < 0.34
            assert turns["ta"]["group_dedup_metrics"]["tts_calls_executed"] == 4


def test_smart_frame_agpl_blocker_and_spatial_tracker() -> None:
    assert_commercial_clean_vision_engine("rf_detr_n_onnx", license_id="Apache-2.0")
    with pytest.raises(PermissionError):
        assert_commercial_clean_vision_engine("ultralytics/yolo11n.pt", license_id="AGPL-3.0")
    with pytest.raises(PermissionError):
        assert_commercial_clean_vision_engine("custom_yolo26.onnx", license_id="Apache-2.0")

    tracker = SpatialAnchorTracker(alpha=0.5, max_anchors=32)
    f1 = tracker.smooth_anchors(
        [{"bbox": [0.1, 0.2, 0.5, 0.3], "source_text": "PLATFORM 4", "translated_text": "P4"}]
    )
    assert f1[0]["anchor_id"] == "anc_01"
    f2 = tracker.smooth_anchors(
        [{"bbox": [0.14, 0.2, 0.54, 0.3], "source_text": "PLATFORM 4", "translated_text": "P4"}]
    )
    assert f2[0]["anchor_id"] == "anc_01"
    assert f2[0]["stability_hits"] == 2
    assert 0.11 <= f2[0]["bbox"][0] <= 0.13


def test_smart_frame_rest_agent_mesh_and_ws_hud() -> None:
    app = create_app(
        runtime=PipelineRuntime(
            vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
            asr=_FixedASR("Caution 415V breaker"),
            punctuator=_PassthroughPunct(),
            mt=_DelayedTailMT(tail_delay_sec=0.0),
            tts=_FastTTS(),
        )
    )
    png_bytes = _make_signage_png_bytes()

    with TestClient(app) as client:
        caps = client.get("/api/v1/smart-frame/capabilities")
        assert caps.status_code == 200
        cdata = caps.json()
        assert cdata["third_party_ai_proxies"] == 0
        assert cdata["agpl_engines"] == 0
        assert cdata["bytes_stored_on_disk"] == 0
        assert len(cdata["scenarios"]) == 7

        # Spoofed non-image upload -> HTTP 415
        bad_resp = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("spoof.png", b"%PDF-1.4\nFAKE_IMAGE", "image/png")},
            data={"target_lang": "gu", "scenario": "industrial"},
        )
        assert bad_resp.status_code == 415

        # Forbidden origin -> 403
        evil_resp = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("frame.png", png_bytes, "image/png")},
            headers={"Origin": "https://evil.example"},
        )
        assert evil_resp.status_code == 403

        # Valid AR frame upload (PNG & JPEG) -> RAM only, DPDP redacted, 24 kHz WAV cue
        ok_resp = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("frame.png", png_bytes, "image/png")},
            data={
                "target_lang": "gu",
                "scenario": "industrial",
                "redact_pii": "true",
                "speak_cue": "true",
            },
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert ok_resp.status_code == 200
        rj = ok_resp.json()
        assert rj["bytes_stored_on_disk"] == 0
        assert rj["third_party_ai_proxies"] == 0
        assert rj["agpl_engines"] == 0
        assert "9810012345" not in json.dumps(rj)
        assert len(rj["spatial_cues"]) >= 1
        assert len(rj["ar_cog_sync_log"]) >= 3

        # JPEG browser canvas upload (detect_document_format -> "jpeg") must return HTTP 200
        jpg_buf = io.BytesIO()
        with Image.open(io.BytesIO(png_bytes)) as im_png:
            im_png.convert("RGB").save(jpg_buf, format="JPEG", quality=88)
        jpg_resp = client.post(
            "/api/v1/smart-frame/analyze-frame",
            files={"file": ("pov_frame.jpg", jpg_buf.getvalue(), "image/jpeg")},
            data={"target_lang": "hi", "scenario": "industrial", "redact_pii": "true"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert jpg_resp.status_code == 200
        assert jpg_resp.json()["detected_format"] == "jpeg"

        # Wearable AI Agent Mesh extra key rejected with 422
        mesh_bad = client.post(
            "/api/v1/smart-frame/agent-mesh",
            json={"question": "Safe?", "rogue_field": 1},
        )
        assert mesh_bad.status_code == 422

        mesh_ok = client.post(
            "/api/v1/smart-frame/agent-mesh",
            json={
                "question": "What breaker voltage is shown and is helpline redacted?",
                "target_lang": "hi",
                "scenario": "industrial",
                "scene_summary": "415V Main Breaker Panel · Helpline +91-9810012345",
                "detected_texts": ["CAUTION 415V MAIN BREAKER PANEL"],
                "objects": ["control_panel"],
                "speak_answer": True,
            },
        )
        assert mesh_ok.status_code == 200
        mj = mesh_ok.json()
        assert mj["bytes_stored_on_disk"] == 0
        assert "9810012345" not in mj["answer"]
        assert mj["answer"].startswith("[hin_Deva]")
        assert mj["voice_cue"].startswith("[hin_Deva]")
        assert len(mj["voice_cue"]) <= 120
        assert len(mj["answer"]) <= 140
        assert bool(mj.get("audio_wav_b64"))

        # Mixed-script input still translates remaining English prose when target_lang != 'en'
        mesh_mixed = client.post(
            "/api/v1/smart-frame/agent-mesh",
            json={
                "question": "Safe to reset?",
                "target_lang": "ta",
                "scenario": "industrial",
                "scene_summary": "सावधानी 415V · Wait thirty seconds before reset",
                "detected_texts": ["सावधानी 415V · Wait thirty seconds before reset"],
                "objects": ["control_panel"],
                "speak_answer": False,
            },
        )
        assert mesh_mixed.status_code == 200
        mmj = mesh_mixed.json()
        assert mmj["answer"].startswith("[tam_Taml]")
        assert mmj["voice_cue"].startswith("[tam_Taml]")

        # WS /api/v1/smart-frame/hud bidirectional telemetry & 256 KiB cap
        with client.websocket_connect(
            "/api/v1/smart-frame/hud?target_lang=ta&scenario=industrial",
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ) as ws:
            ready = ws.receive_json()
            assert ready["type"] == "hud_ready"
            assert ready["ws_frame_cap_bytes"] == MAX_WS_HUD_FRAME_BYTES

            ws.send_bytes(png_bytes)
            frame_ev = ws.receive_json()
            assert frame_ev["type"] == "hud_frame"
            assert frame_ev["bytes_stored_on_disk"] == 0

            ws.send_json(
                {
                    "type": "frame_b64",
                    "image_b64": base64.b64encode(png_bytes).decode("ascii"),
                    "scenario": "railway_signage",
                }
            )
            frame_ev2 = ws.receive_json()
            assert frame_ev2["type"] == "hud_frame"

            ws.send_json(
                {
                    "type": "subtitle_turn",
                    "text": "Proceed to Platform 4 Helpline +91-9810012345",
                    "src_lang": "en",
                    "speak": False,
                }
            )
            sub_ev = ws.receive_json()
            assert sub_ev["type"] == "hud_subtitle"
            assert "9810012345" not in sub_ev["translated_text"]

            ws.send_json({"type": "pose_6dof", "yaw": 1.25, "pitch": -0.5, "roll": 0.1})
            pose_ev = ws.receive_json()
            assert pose_ev["type"] == "hud_pose_ack"

            # Exceeding 256 KiB cap closes socket with 1009
            ws.send_bytes(b"\xff" * (MAX_WS_HUD_FRAME_BYTES + 64))
            err_ev = ws.receive_json()
            assert err_ev["type"] == "error"
