"""Pluggable interfaces, license policy checks, and data models for VaaniSetu S2S."""

from __future__ import annotations

import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field

BLOCKED_LICENSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"cc[-_\s]*by[-_\s]*nc", re.IGNORECASE),
    re.compile(r"non[-_\s]*commercial", re.IGNORECASE),
)


def validate_model_license(license_id: str, repo_id: str = "") -> None:
    """Reject CC-BY-NC-4.0 or any non-commercial model checkpoint."""
    normalized = license_id.strip()
    if not normalized:
        raise ValueError(f"Empty license declared for {repo_id or 'model checkpoint'}")
    for pattern in BLOCKED_LICENSE_PATTERNS:
        if pattern.search(normalized):
            target = f" for {repo_id}" if repo_id else ""
            raise PermissionError(
                f"Blocked non-commercial license {license_id!r}{target}; "
                "use MIT, Apache-2.0, or Indic Open Model License v1.0 checkpoints only."
            )


@dataclass(frozen=True)
class VADSegment:
    """Completed utterance emitted by VAD endpointing."""

    pcm16_bytes: bytes
    sample_rate: int = 16_000
    duration_sec: float = 0.0
    voiced_duration_sec: float = 0.0
    forced_flush: bool = False


@dataclass(frozen=True)
class ASRResult:
    """Speech recognition and language-ID output for one VAD segment."""

    text: str
    lang: str
    confidence: float
    topk: tuple[tuple[str, float], ...] = ()
    hysteresis_held: bool = False
    lid_skipped_short_clip: bool = False
    asr_ms: float = 0.0


@dataclass(frozen=True)
class TTSChunk:
    """24 kHz PCM16 synthesized speech chunk returned to the WebSocket client."""

    pcm16_bytes: bytes
    sample_rate: int = 24_000
    clause_index: int = 0
    chunk_index: int = 0
    is_final: bool = False


@dataclass
class PipelineTurnMetrics:
    """Latency and RTF telemetry for a completed S2S turn."""

    src_lang: str
    tgt_lang: str
    tts_speaker: str
    asr_ms: float
    mt_ms: float
    tts_ms: float
    ttfa_ms: float
    input_duration_sec: float
    output_duration_sec: float
    rtf: float
    extra: dict[str, str | float | bool] = field(default_factory=dict)


class BaseVAD(ABC):
    """Abstract streaming voice-activity detector and utterance endpointer."""

    @abstractmethod
    def process_frame(self, pcm16_bytes: bytes) -> list[VADSegment]:
        """Consume a 16 kHz mono PCM16 chunk and return zero or more complete utterances."""

    @abstractmethod
    def flush(self) -> VADSegment | None:
        """Force-emit any buffered voiced speech when the speaker taps Send or stops."""

    @abstractmethod
    def reset(self) -> None:
        """Wipe all buffered audio state from memory."""


class BaseASR(ABC):
    """Abstract speech recognizer with top-k language identification."""

    @abstractmethod
    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        """Transcribe an in-memory PCM16 segment with optional auto-LID + hysteresis."""

    @abstractmethod
    def reset_session(self) -> None:
        """Reset per-session LID hysteresis state."""


class BasePunctuator(ABC):
    """Abstract punctuation restorer placed optionally between ASR and MT."""

    enabled: bool

    @abstractmethod
    def restore(self, text: str, lang: str) -> str:
        """Restore sentence and clause punctuation if needed."""


class BaseMT(ABC):
    """Abstract Indic-to-Indic and English<->Indic neural translator."""

    @abstractmethod
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        """Translate source text from ``src_flores`` to ``tgt_flores``."""


class BaseTTS(ABC):
    """Abstract streaming speech synthesizer producing 24 kHz PCM16 chunks."""

    sample_rate: int

    @abstractmethod
    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        """Yield synthesized PCM16 chunks progressively until finished or cancelled."""
