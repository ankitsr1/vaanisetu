"""Pluggable streaming Speech-to-Speech pipeline stages for VaaniSetu S2S."""

from backend.pipeline.asr_lid import (
    IndicTranscribeASR,
    LIDHysteresisConfig,
    LIDHysteresisTracker,
    select_compute_dtype_for_cuda,
)
from backend.pipeline.clause_chunker import split_clauses
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    BaseVAD,
    PipelineTurnMetrics,
    TTSChunk,
    VADSegment,
    validate_model_license,
)
from backend.pipeline.punctuator import CadencePunctuator
from backend.pipeline.translator import CTranslate2MT, IsolatedIndicTrans2MT
from backend.pipeline.tts_stream import IndicSpeakStreamingTTS, select_tts_dtype
from backend.pipeline.vad_endpointing import (
    EphemeralShmAudioScratch,
    SileroVADEndpointing,
    VADConfig,
)

__all__ = [
    "ASRResult",
    "BaseASR",
    "BaseMT",
    "BasePunctuator",
    "BaseTTS",
    "BaseVAD",
    "CTranslate2MT",
    "CadencePunctuator",
    "EphemeralShmAudioScratch",
    "IndicSpeakStreamingTTS",
    "IndicTranscribeASR",
    "IsolatedIndicTrans2MT",
    "LIDHysteresisConfig",
    "LIDHysteresisTracker",
    "PipelineTurnMetrics",
    "SileroVADEndpointing",
    "TTSChunk",
    "VADConfig",
    "VADSegment",
    "select_compute_dtype_for_cuda",
    "select_tts_dtype",
    "split_clauses",
    "validate_model_license",
]
