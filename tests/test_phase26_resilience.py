"""Regression tests for 23-lang TTS script pivoting, BCP-47 locales, JSON docs & env limits."""

from __future__ import annotations

import io
import wave
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.document_ai import (
    DocumentAIProcessor,
    DocumentValidationError,
    _should_invoke_vlm,
)
from backend.pipeline.interfaces import BaseTTS, TTSChunk, synthesize_stream_resilient
from backend.pipeline.local_rtx_profile import (
    MITHI_SUPPORTED_LANGS,
    build_mock_runtime,
    floats_to_pcm16_bytes,
)
from backend.pipeline.register_agent import (
    RegisterToneAdapter,
    SpeechTone,
    transliterate_indic_to_latin,
)


class _MithiStrictMockTTS(BaseTTS):
    """Mimics Mithi v1 Flash strict 11-language contract inside deterministic unit tests."""

    sample_rate = 24_000

    def __init__(self) -> None:
        self.called_langs: list[str] = []

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: Any = None,
    ):
        _ = (text, speaker, cancel_event)
        code = tgt_lang.strip().lower()
        self.called_langs.append(code)
        if code not in MITHI_SUPPORTED_LANGS:
            raise ValueError(
                f"Language {tgt_lang!r} is in Beta for TTS and not yet in Mithi v1 Flash; "
                f"supported languages: {sorted(MITHI_SUPPORTED_LANGS)}"
            )
        samples = np.full(2400, 0.1, dtype=np.float32)
        yield TTSChunk(
            pcm16_bytes=floats_to_pcm16_bytes(samples), sample_rate=24_000, is_final=True
        )


def test_resilient_tts_supports_all_23_languages_without_beta_crash() -> None:
    resolver = HometownResolver()
    tts = _MithiStrictMockTTS()
    proc = DocumentAIProcessor(resolver=resolver)
    rt = build_mock_runtime()
    rt.tts = tts
    gw = InferenceGateway(runtime_getter=lambda: rt)

    all_codes = [lang.code for lang in resolver.list_languages()]
    assert len(all_codes) == 23

    for code in all_codes:
        pcm, sr, _ = gw.synthesize_pcm16("नमस्ते काउंटर 2 तैयार है।", tgt_lang=code)
        assert sr == 24_000
        assert len(pcm) > 0, f"Empty PCM for language {code}"

        wav_bytes, doc_sr = proc.synthesize_audio_wav(
            text="Patient fee Rs 500.", tts_stage=tts, target_lang_code=code
        )
        assert doc_sr == 24_000
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            assert wf.getnframes() > 0

        chunks = list(synthesize_stream_resilient(tts, "Hello", tgt_lang=code))
        assert len(chunks) == 1 and len(chunks[0].pcm16_bytes) > 0

    # Script mismatch guard: Devanagari passed to 'ml' pivots safely to 'hi' instead of stalling
    ml_chunks = list(synthesize_stream_resilient(tts, "नमस्ते", tgt_lang="ml"))
    assert len(ml_chunks) == 1
    assert tts.called_langs[-1] == "hi"
    # Native Malayalam script stays 'ml'
    ml_native_chunks = list(synthesize_stream_resilient(tts, "നമസ്കാരം", tgt_lang="ml"))
    assert len(ml_native_chunks) == 1
    assert tts.called_langs[-1] == "ml"


def test_hometown_resolver_supports_bcp47_locale_tags() -> None:
    resolver = HometownResolver()
    for tag, expected in [
        ("hi_IN", "hi"),
        ("hi-IN", "hi"),
        ("ta-IN", "ta"),
        ("ta_IN", "ta"),
        ("en_US", "en"),
        ("ml-IN", "ml"),
        ("ur_PK", "ur"),
        ("kok_IN", "kok"),
    ]:
        assert resolver.resolve(tag).language.code == expected
        assert resolver.get_language(tag).code == expected


def test_document_ai_accepts_safe_json_and_blocks_xss_json() -> None:
    proc = DocumentAIProcessor()
    res = proc.process_document(
        data=b'{"invoice": "INV-101", "total": "11800"}',
        filename="invoice.json",
        translate=False,
    )
    assert res.detected_format == "text"
    assert "INV-101" in res.raw_text

    with pytest.raises(DocumentValidationError):
        proc.process_document(
            data=b'{"html": "<script>alert(1)</script>"}',
            filename="bad.json",
            translate=False,
        )


def test_env_rate_limit_override_allows_interactive_bursts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VAANISETU_DOCS_PER_MIN", "35")
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)
    statuses = [
        client.post(
            "/v1/documents/speak",
            json={"text": "Hello", "target_lang": "hi"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        ).status_code
        for _ in range(15)
    ]
    assert all(code == 200 for code in statuses)


def test_o_n_glossary_formal_tone_and_smart_vlm_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = RegisterToneAdapter()
    assert adapter.parse_tone("formal") == SpeechTone.POLITE
    normed = adapter.normalize_glossary(
        "Pay opd fee via upi or atm with gst", domain="banking"
    )
    assert "UPI" in normed and "ATM" in normed and "GST" in normed and "OPD" in normed
    assert transliterate_indic_to_latin("नमस्ते") == "nmste"

    # Crisp high-confidence RapidOCR skips blocking VLM under auto mode
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    crisp_boxes = [{"confidence": 0.94}, {"confidence": 0.91}]
    assert (
        _should_invoke_vlm(
            text="BHARAT FREIGHT GST TAX INVOICE\nGSTIN: 09AABCU9603R1ZM\nTotal: Rs 11800",
            boxes=crisp_boxes,
            quality={"is_blurry": False},
            category="GST_INVOICE",
        )
        is False
    )
    # Blurry or sparse OCR or general picture invokes VLM
    assert (
        _should_invoke_vlm(
            text="blurred text",
            boxes=[{"confidence": 0.55}],
            quality={"is_blurry": True},
            category="GST_INVOICE",
        )
        is True
    )
    assert (
        _should_invoke_vlm(
            text="A" * 80,
            boxes=[{"confidence": 0.95}],
            quality={"is_blurry": False},
            category="GENERAL_PICTURE",
        )
        is True
    )
