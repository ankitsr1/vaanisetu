"""Unit tests for Phase 2 pipeline stages: license, VAD, LID hysteresis, chunks, MT, TTS."""

from __future__ import annotations

import struct
from unittest.mock import patch

import pytest

from backend.pipeline.asr_lid import LIDHysteresisConfig, LIDHysteresisTracker
from backend.pipeline.clause_chunker import split_clauses
from backend.pipeline.interfaces import validate_model_license
from backend.pipeline.punctuator import CadencePunctuator
from backend.pipeline.tts_stream import IndicSpeakStreamingTTS, select_tts_dtype
from backend.pipeline.vad_endpointing import (
    EphemeralShmAudioScratch,
    SileroVADEndpointing,
    VADConfig,
)
from scripts.mt_worker import (
    EN_INDIC_MODEL_ID,
    INDIC_EN_MODEL_ID,
    INDIC_INDIC_MODEL_ID,
    select_mt_model_id,
)


def _pcm16_frame(amplitude: int, samples: int = 512) -> bytes:
    return struct.pack(f"<{samples}h", *([amplitude] * samples))


def test_license_policy_blocks_cc_by_nc_and_allows_permissive() -> None:
    validate_model_license("MIT", "ai4bharat/Cadence-Fast")
    validate_model_license("Apache-2.0", "ai4bharat/indic-parler-tts")
    validate_model_license("Indic Open Model License v1.0", "bodhan-ai/indic-speak")

    for bad in ("CC-BY-NC-4.0", "cc_by_nc_4.0", "Non-Commercial Research"):
        with pytest.raises(PermissionError, match="Blocked non-commercial license"):
            validate_model_license(bad, "test/blocked-model")


def test_vad_endpoints_on_silence_and_forces_flush_at_25s_cap() -> None:
    # Deterministic frame classifier based on sample magnitude
    def fake_prob(frame_bytes: bytes) -> float:
        sample = struct.unpack("<h", frame_bytes[:2])[0]
        return 0.9 if abs(sample) > 100 else 0.05

    vad = SileroVADEndpointing(
        config=VADConfig(
            base_silence_ms=160,
            max_chunk_sec=0.64,
            pre_roll_ms=64,
            min_trigger_frames=2,
            min_emit_voiced_sec=0.06,
        ),
        speech_prob_fn=fake_prob,
    )
    speech = _pcm16_frame(4000)
    silence = _pcm16_frame(0)

    # Pre-roll silence + speech + silence -> natural endpoint segment
    assert vad.process_frame(silence * 2) == []
    assert vad.process_frame(speech * 5) == []
    emitted = vad.process_frame(silence * 6)
    assert len(emitted) == 1
    assert emitted[0].forced_flush is False
    assert emitted[0].voiced_duration_sec >= 0.12

    # Continuous speech past max_chunk_sec forces Canary safety flush
    forced = vad.process_frame(speech * 25)
    assert len(forced) >= 1
    assert any(seg.forced_flush for seg in forced)
    vad.reset()
    assert vad.flush() is None


def test_ephemeral_shm_scratch_never_writes_persistent_workspace_disk(tmp_path) -> None:
    scratch = EphemeralShmAudioScratch()
    staged = scratch.stage_temp_bytes(b"1234", suffix=".wav")
    if scratch.uses_shm:
        assert staged is not None
        assert str(staged).startswith("/dev/shm")
        assert staged.exists()
        scratch.wipe()
        assert not staged.exists()
    else:
        assert staged is None


def test_lid_hysteresis_short_clip_gate_and_switch_margins() -> None:
    tracker = LIDHysteresisTracker(
        LIDHysteresisConfig(min_voiced_sec=1.5, switch_min_prob=0.85, switch_min_margin=0.15)
    )
    # Valid 2.4s Bengali utterance anchors active session language to 'bn'
    lang1, prob1, held1, short1 = tracker.decide(
        [("bn", 0.96), ("as", 0.03)], voiced_duration_sec=2.4
    )
    assert (lang1, held1, short1) == ("bn", False, False)
    assert prob1 == pytest.approx(0.96)

    # Short 0.83s 'বন্ধ'-style clip misclassified as 'as' is blocked by < 1.5s gate
    lang2, _prob2, held2, short2 = tracker.decide(
        [("as", 0.78), ("bn", 0.20)], voiced_duration_sec=0.83
    )
    assert (lang2, held2, short2) == ("bn", True, True)

    # Ambiguous 2.0s clip with narrow margin (< 0.15) holds active language 'bn'
    lang3, _prob3, held3, short3 = tracker.decide(
        [("as", 0.55), ("bn", 0.43)], voiced_duration_sec=2.0
    )
    assert (lang3, held3, short3) == ("bn", True, False)

    # Confident clear switch (>= 0.85 and margin >= 0.15 on >= 1.5s clip) updates active_lang
    lang4, _prob4, held4, short4 = tracker.decide(
        [("hi", 0.94), ("mr", 0.04)], voiced_duration_sec=2.2
    )
    assert (lang4, held4, short4) == ("hi", False, False)


def test_clause_chunker_handles_indic_urdu_santali_and_decimals() -> None:
    hi = "पहला वाक्य यह है। दूसरा वाक्य, छोटे हिस्से के साथ, यहाँ समाप्त होता है!"
    clauses = split_clauses(hi)
    assert len(clauses) >= 2
    assert clauses[0].endswith("है।")

    # Decimal must not split mid-number
    num_text = "तापमान 37.5 डिग्री सेल्सियस है। कृपया पानी पिएं।"
    num_clauses = split_clauses(num_text)
    assert "37.5" in num_clauses[0]

    # Urdu and Santali sentence terminators
    assert len(split_clauses("یہ پہلا جملہ ہے۔ اور یہ دوسرا جملہ ہے؟")) == 2
    assert len(split_clauses("ᱱᱚᱣᱟ ᱯᱩᱭᱞᱩ ᱟᱹᱭᱟᱹᱛ ᱠᱟᱱᱟ᱾ ᱱᱚᱣᱟ ᱫᱚᱥᱟᱨ ᱠᱟᱱᱟ᱾")) == 2


def test_punctuator_bypass_when_disabled_and_mt_route_selection() -> None:
    punct = CadencePunctuator(enabled=False)
    assert punct.restore("hello world", "en") == "hello world"

    assert select_mt_model_id("hin_Deva", "tam_Taml") == INDIC_INDIC_MODEL_ID
    assert select_mt_model_id("eng_Latn", "hin_Deva") == EN_INDIC_MODEL_ID
    assert select_mt_model_id("hin_Deva", "eng_Latn") == INDIC_EN_MODEL_ID


def test_tts_select_dtype_chooses_fp16_on_t4_and_bf16_on_l4() -> None:
    torch = pytest.importorskip("torch")
    with (
        patch("torch.cuda.is_available", return_value=True),
        patch("torch.cuda.get_device_capability", return_value=(7, 5)),
    ):
        assert select_tts_dtype("auto") == torch.float16
    with (
        patch("torch.cuda.is_available", return_value=True),
        patch("torch.cuda.get_device_capability", return_value=(8, 9)),
    ):
        assert select_tts_dtype("auto") == torch.bfloat16

    tts = IndicSpeakStreamingTTS()
    assert tts.resolve_speaker("ta", "auto") == "Anitha"
    assert tts.resolve_speaker("ta", "male") == "Arun"
    with pytest.raises(ValueError, match="Unverified"):
        tts.resolve_speaker("ta", "UnknownVoice")
