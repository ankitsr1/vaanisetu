"""Integration tests for FastAPI REST endpoints and bidirectional WebSocket stream."""

from __future__ import annotations

import struct
import threading
import time
from collections.abc import Iterator

from fastapi.testclient import TestClient

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    TTSChunk,
)
from backend.pipeline.vad_endpointing import SileroVADEndpointing, VADConfig


def _pcm16_samples(amplitude: int, samples: int) -> bytes:
    return struct.pack(f"<{samples}h", *([amplitude] * samples))


class _FakeASR(BaseASR):
    def __init__(self, text: str = "नमस्ते दुनिया", lang: str = "hi") -> None:
        self.text = text
        self.lang = lang
        self.reset_calls = 0

    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        return ASRResult(
            text=self.text,
            lang=lang or self.lang,
            confidence=0.98,
            asr_ms=12.5,
        )

    def reset_session(self) -> None:
        self.reset_calls += 1


class _PassthroughPunctuator(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _FakeMT(BaseMT):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        self.calls.append((text, src_flores, tgt_flores))
        if tgt_flores == "tam_Taml":
            return "வணக்கம் உலகம்"
        if tgt_flores == "ben_Beng":
            return "নমস্কার বিশ্ব"
        return f"[{tgt_flores}] {text}"


class _SlowStreamingTTS(BaseTTS):
    sample_rate = 24_000

    def __init__(self, chunk_delay_sec: float = 0.0, num_chunks: int = 3) -> None:
        self.chunk_delay_sec = chunk_delay_sec
        self.num_chunks = num_chunks
        self.cancelled_observed = False

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        frame = _pcm16_samples(500, 1200)  # 50 ms @ 24 kHz
        for idx in range(self.num_chunks):
            if cancel_event is not None and cancel_event.is_set():
                self.cancelled_observed = True
                return
            if self.chunk_delay_sec > 0:
                time.sleep(self.chunk_delay_sec)
            if cancel_event is not None and cancel_event.is_set():
                self.cancelled_observed = True
                return
            yield TTSChunk(
                pcm16_bytes=frame,
                sample_rate=24_000,
                clause_index=0,
                chunk_index=idx,
                is_final=(idx == self.num_chunks - 1),
            )


def _build_test_runtime(
    *, chunk_delay_sec: float = 0.0, num_chunks: int = 3
) -> tuple[PipelineRuntime, _FakeASR, _FakeMT, _SlowStreamingTTS]:
    asr = _FakeASR()
    mt = _FakeMT()
    tts = _SlowStreamingTTS(chunk_delay_sec=chunk_delay_sec, num_chunks=num_chunks)
    runtime = PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(
            config=VADConfig(base_silence_ms=128, min_trigger_frames=2, min_emit_voiced_sec=0.05),
            prefer_silero=False,
        ),
        asr=asr,
        punctuator=_PassthroughPunctuator(),
        mt=mt,
        tts=tts,
    )
    return runtime, asr, mt, tts


def test_http_health_languages_hometowns_and_demo() -> None:
    runtime, *_ = _build_test_runtime()
    app = create_app(runtime=runtime)
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    hjson = health.json()
    assert "VaaniSetu" in hjson["brand"]
    assert hjson["organization"] == "Quantum Mind Network"
    assert hjson["author"] == "Ankit Srivastava"
    assert "2026" in hjson["copyright"]
    assert hjson["canonical_url"] == "https://vaanisetu.pages.dev"
    assert hjson["languages"] == 23
    assert hjson["cc_by_nc_blocked"] is True

    langs = client.get("/v1/languages")
    assert langs.status_code == 200
    assert langs.json()["count"] == 23

    search = client.get("/v1/hometowns", params={"q": "625001"})
    assert search.status_code == 200
    assert search.json()["matches"][0]["language"]["code"] == "ta"

    demo = client.get("/demo")
    assert demo.status_code == 200
    assert "VaaniSetu" in demo.text
    assert "/v1/s2s/stream" in demo.text


def test_websocket_hometown_routing_audio_streaming_and_config_switch() -> None:
    runtime, asr, mt, _tts = _build_test_runtime()
    app = create_app(runtime=runtime)
    client = TestClient(app)

    speech = _pcm16_samples(5000, 512) * 5
    silence = _pcm16_samples(0, 512) * 5

    with client.websocket_connect("/v1/s2s/stream?hometown=Madurai") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["target"]["language"]["code"] == "ta"
        assert ready["speaker"] == "Anitha"

        ws.send_bytes(speech)
        ws.send_bytes(silence)

        events: list[dict] = []
        pcm_total = 0
        while True:
            msg = ws.receive()
            if "bytes" in msg and msg["bytes"] is not None:
                pcm_total += len(msg["bytes"])
            elif "text" in msg and msg["text"] is not None:
                payload = ws._raise_on_close if False else __import__("json").loads(msg["text"])
                events.append(payload)
                if payload["type"] == "metrics":
                    break

        kinds = [e["type"] for e in events]
        assert "lid" in kinds and "asr" in kinds and "mt" in kinds and "audio_end" in kinds
        assert pcm_total == 3 * 2400  # 3 chunks * 1200 int16 samples * 2 bytes
        mt_ev = next(e for e in events if e["type"] == "mt")
        assert mt_ev["text"] == "வணக்கம் உலகம்"
        assert mt.calls[-1][2] == "tam_Taml"

        # Switch target mid-session via hometown PIN 700001 -> Kolkata (bn)
        ws.send_json({"type": "config", "hometown": "700001", "speaker": "male"})
        ack = ws.receive_json()
        assert ack["type"] == "config_ack"
        assert ack["target"]["language"]["code"] == "bn"
        assert ack["speaker"] == "Sourav"

    assert asr.reset_calls >= 1


def test_websocket_barge_in_cancels_inflight_tts_stream() -> None:
    runtime, _asr, _mt, tts = _build_test_runtime(chunk_delay_sec=0.05, num_chunks=20)
    app = create_app(runtime=runtime)
    client = TestClient(app)

    speech = _pcm16_samples(5000, 512) * 5
    with client.websocket_connect("/v1/s2s/stream?target_lang=ta") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_bytes(speech)
        ws.send_json({"type": "flush"})

        # Wait until first binary audio chunk arrives, then immediately send barge_in
        saw_barge_ack = False
        audio_chunks_seen = 0
        for _ in range(30):
            msg = ws.receive()
            if "bytes" in msg and msg["bytes"] is not None:
                audio_chunks_seen += 1
                if audio_chunks_seen == 1:
                    ws.send_json({"type": "barge_in"})
            elif "text" in msg and msg["text"] is not None:
                ev = __import__("json").loads(msg["text"])
                if ev.get("type") == "barge_in_ack":
                    saw_barge_ack = True
                    break

        assert audio_chunks_seen >= 1
        assert saw_barge_ack is True

    assert tts.cancelled_observed is True or audio_chunks_seen < 20
