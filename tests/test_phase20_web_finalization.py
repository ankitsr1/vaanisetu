"""Phase 20 Web Finalization tests: Auto-LID EN/HI, clause overlap, OFL fonts, GLSL orb & 1.8.0."""

from __future__ import annotations

import json
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.pipeline.clause_chunker import split_streaming_clauses
from backend.pipeline.interfaces import ASRResult, BaseASR, BaseMT, BaseTTS, TTSChunk
from backend.pipeline.local_rtx_profile import (
    IndicConformerSherpaASR,
    build_mock_runtime,
    select_dual_asr_hypothesis,
)


def _pcm16_silence(n_samples: int = 1600) -> bytes:
    return struct.pack(f"<{n_samples}h", *([0] * n_samples))


def test_dual_hypothesis_lid_distinguishes_english_from_hindi() -> None:
    lang_en, txt_en, conf_en = select_dual_asr_hypothesis(
        "कन्फर्म माई रेलवे टिकट फ्रॉम कानपुर टू चेन्नई",
        "Confirm my railway ticket from Kanpur to Chennai",
    )
    assert lang_en == "en"
    assert "railway ticket" in txt_en.lower()
    assert conf_en >= 0.88

    lang_hi, txt_hi, conf_hi = select_dual_asr_hypothesis(
        "नमस्ते, कृपया मुझे डॉक्टर से मिलने का समय बताइए।",
        "namaste kripaya mujhe doctor se milne ka samay bataiye",
    )
    assert lang_hi == "hi"
    assert "नमस्ते" in txt_hi
    assert conf_hi >= 0.90


def test_indicconformer_sherpa_asr_dual_hypothesis_and_explicit_override(tmp_path: Path) -> None:
    asr = IndicConformerSherpaASR(cache_dir=tmp_path, default_lang="hi")

    class _DummyStream:
        def __init__(self, lang_code: str) -> None:
            self.lang_code = lang_code
            self.result = type("Res", (), {"text": ""})()

        def accept_waveform(self, _sr: int, _floats: list[float]) -> None:
            return None

    class _DummyRec:
        def __init__(self, lang_code: str, out_text: str) -> None:
            self.lang_code = lang_code
            self.out_text = out_text

        def create_stream(self) -> _DummyStream:
            return _DummyStream(self.lang_code)

        def decode_stream(self, stream: _DummyStream) -> None:
            stream.result.text = self.out_text

    asr._recognizers["hi"] = _DummyRec("hi", "बुक माई फ्लाइट टिकट टू दिल्ली")
    asr._recognizers["en"] = _DummyRec("en", "Book my flight ticket to Delhi")

    auto_res = asr.transcribe_pcm16(_pcm16_silence())
    assert auto_res.lang == "en"
    assert auto_res.text == "Book my flight ticket to Delhi"

    forced_hi = asr.transcribe_pcm16(_pcm16_silence(), lang="hi")
    assert forced_hi.lang == "hi"
    assert forced_hi.text == "बुक माई फ्लाइट टिकट टू दिल्ली"


def test_ws_overlapped_multi_clause_streaming_and_chunker_defaults() -> None:
    assert split_streaming_clauses("नमस्ते, कृपया डॉक्टर से मिलिए और दवाई लें।")
    short_chunks = split_streaming_clauses("Please confirm my train ticket to Chennai today")
    assert len(short_chunks[0]) <= 14

    base = build_mock_runtime()
    mt_calls: list[tuple[str, str, str]] = []

    class _EnAsr(BaseASR):
        def reset_session(self) -> None:
            return None

        def transcribe_pcm16(self, *_args, **_kwargs) -> ASRResult:
            return ASRResult(
                text="Confirm my railway ticket, and send it to Kanpur desk.",
                lang="en",
                confidence=0.96,
            )

    class _SpyMT(BaseMT):
        def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
            mt_calls.append((text, src_flores, tgt_flores))
            return f"[{tgt_flores}] {text}"

    class _ChunkTTS(BaseTTS):
        sample_rate = 24_000

        def synthesize_stream(self, text: str, **_kwargs):
            yield TTSChunk(pcm16_bytes=b"\x01\x00" * 120, is_final=True)

    base.asr = _EnAsr()
    base.mt = _SpyMT()
    base.tts = _ChunkTTS()
    app = create_app(runtime=base)
    client = TestClient(app)

    speech = struct.pack("<2560h", *([4500] * 2560))
    with client.websocket_connect("/v1/s2s/stream?target_lang=hi&asr_mode=translate") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_bytes(speech)
        ws.send_json({"type": "flush"})
        events = []
        audio_bytes = 0
        while True:
            msg = ws.receive()
            if msg.get("bytes") is not None:
                audio_bytes += len(msg["bytes"])
            elif msg.get("text") is not None:
                ev = json.loads(msg["text"])
                events.append(ev)
                if ev["type"] == "metrics":
                    break
        mt_ev = next(e for e in events if e["type"] == "mt")
        assert mt_ev["src_flores"] == "eng_Latn"
        assert mt_ev["tgt_flores"] == "hin_Deva"
        assert len(mt_calls) == 2  # Clause 0 translated first, trailing clauses second
        assert audio_bytes > 0


def test_bundled_ofl_fonts_glsl_orb_and_v1_9_0_parity() -> None:
    root = Path(__file__).resolve().parents[1]
    fonts_dir = root / "app_mobile_web" / "assets" / "fonts"
    for fname in (
        "InstrumentSerif-Regular.ttf",
        "InstrumentSerif-Italic.ttf",
        "PlusJakartaSans-Regular.ttf",
        "PlusJakartaSans-Bold.ttf",
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Bold.ttf",
    ):
        fpath = fonts_dir / fname
        assert fpath.is_file(), f"Missing bundled OFL font: {fname}"
        assert fpath.read_bytes()[:4] in (b"\x00\x01\x00\x00", b"OTTO")

    orb_js = (root / "app_mobile_web" / "web" / "vaanisetu_3d_orb.js").read_text(encoding="utf-8")
    assert "window.VaaniSetu3DOrb" in orb_js
    assert "SphereGeometry" in orb_js
    assert "ShaderMaterial" in orb_js
    assert "PerspectiveCamera(36" in orb_js
    assert "cdn.jsdelivr.net" not in orb_js

    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    pubspec = (root / "app_mobile_web" / "pubspec.yaml").read_text(encoding="utf-8")
    assert 'version = "1.9.0"' in pyproject
    assert "version: 1.9.0+1" in pubspec
