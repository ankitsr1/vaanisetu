"""Silero VAD streaming endpointing with 25s Canary safety cap and zero disk audio."""

from __future__ import annotations

import logging
import math
import os
import struct
import tempfile
import warnings
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from backend.pipeline.interfaces import BaseVAD, VADSegment, validate_model_license

SILERO_VAD_REPO = "snakers4/silero-vad"
SILERO_VAD_LICENSE = "MIT"
DEFAULT_SAMPLE_RATE = 16_000
DEFAULT_FRAME_SAMPLES = 512  # 32 ms @ 16 kHz (native Silero VAD v5 window)


def pcm16_to_floats(pcm16_bytes: bytes) -> list[float]:
    """Decode little-endian mono PCM16 bytes into [-1.0, 1.0] samples."""
    sample_count = len(pcm16_bytes) // 2
    if sample_count == 0:
        return []
    ints = struct.unpack(f"<{sample_count}h", pcm16_bytes[: sample_count * 2])
    inv = 1.0 / 32768.0
    return [sample * inv for sample in ints]


def _rms_speech_probability(frame_bytes: bytes) -> float:
    """Lightweight calibrated energy estimator when Silero weights are unavailable."""
    samples = pcm16_to_floats(frame_bytes)
    if not samples:
        return 0.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    # Map typical speech RMS (~0.015-0.12) smoothly into [0, 1].
    if rms <= 0.004:
        return 0.05
    if rms >= 0.04:
        return 0.95
    return min(0.95, max(0.05, (rms - 0.004) / 0.036))


class EphemeralShmAudioScratch:
    """RAM-only `/dev/shm` ephemeral buffer helper for DPDP Act compliance.

    Audio is never written to persistent storage; on non-Linux hosts or when
    ``/dev/shm`` is absent, keeps payloads strictly inside process RAM.
    """

    def __init__(self) -> None:
        self._shm_dir = Path("/dev/shm") if Path("/dev/shm").is_dir() else None
        self._active_paths: list[Path] = []

    @property
    def uses_shm(self) -> bool:
        return self._shm_dir is not None

    def stage_temp_bytes(self, payload: bytes, suffix: str = ".raw") -> Path | None:
        """Write ephemeral bytes only to ``/dev/shm``; returns None if unavailable."""
        if self._shm_dir is None:
            return None
        fd, raw_path = tempfile.mkstemp(prefix="vaanisetu_", suffix=suffix, dir=self._shm_dir)
        path = Path(raw_path)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            self._active_paths.append(path)
            return path
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def wipe(self) -> None:
        """Overwrite-truncate and delete any staged ``/dev/shm`` buffers."""
        while self._active_paths:
            path = self._active_paths.pop()
            try:
                if path.exists():
                    size = path.stat().st_size
                    if size > 0:
                        with path.open("r+b") as handle:
                            handle.write(b"\x00" * size)
                            handle.flush()
                    path.unlink(missing_ok=True)
            except OSError as exc:
                logging.getLogger(__name__).debug("SHM wipe unlink skipped for %s: %s", path, exc)


@dataclass
class VADConfig:
    """Configuration for Silero VAD streaming endpointing."""

    sample_rate: int = DEFAULT_SAMPLE_RATE
    frame_samples: int = DEFAULT_FRAME_SAMPLES
    speech_threshold: float = 0.50
    min_trigger_frames: int = 2  # ~64 ms speech onset confirmation
    pre_roll_ms: int = 300
    base_silence_ms: int = 650
    long_utterance_silence_ms: int = 450
    long_utterance_threshold_sec: float = 6.0
    max_chunk_sec: float = 25.0  # Safety margin well below Canary 45s hard failure
    min_emit_voiced_sec: float = 0.16


class SileroVADEndpointing(BaseVAD):
    """Streaming 16 kHz mono PCM16 voice-activity endpointer backed by Silero VAD."""

    def __init__(
        self,
        config: VADConfig | None = None,
        *,
        speech_prob_fn: Callable[[bytes], float] | None = None,
        prefer_silero: bool = True,
    ) -> None:
        validate_model_license(SILERO_VAD_LICENSE, SILERO_VAD_REPO)
        self.config = config or VADConfig()
        self._frame_bytes = self.config.frame_samples * 2
        self._frame_sec = self.config.frame_samples / self.config.sample_rate
        pre_roll_frames = max(
            1, round((self.config.pre_roll_ms / 1000.0) / self._frame_sec)
        )
        self._pre_roll: deque[bytes] = deque(maxlen=pre_roll_frames)
        self._pending_tail = bytearray()
        self._speech_buf = bytearray()
        self._in_speech = False
        self._consecutive_speech = 0
        self._consecutive_silence = 0
        self._voiced_frames = 0
        self._onset_buf: list[bytes] = []

        if speech_prob_fn is not None:
            self._prob_fn = speech_prob_fn
        elif prefer_silero:
            self._prob_fn = self._build_silero_or_fallback()
        else:
            self._prob_fn = _rms_speech_probability

    def _build_silero_or_fallback(self) -> Callable[[bytes], float]:
        try:
            import torch  # noqa: PLC0415

            model, _utils = torch.hub.load(
                repo_or_dir=SILERO_VAD_REPO,
                model="silero_vad",
                trust_repo=True,
                verbose=False,
            )
            model.eval()
            sr = self.config.sample_rate

            def _silero_prob(frame_bytes: bytes) -> float:
                samples = pcm16_to_floats(frame_bytes)
                if not samples:
                    return 0.0
                tensor = torch.tensor(samples, dtype=torch.float32)
                with torch.inference_mode():
                    return float(model(tensor, sr).item())

            return _silero_prob
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            warnings.warn(
                f"Silero VAD unavailable ({type(exc).__name__}: {exc}); "
                "using calibrated RMS energy detector.",
                RuntimeWarning,
                stacklevel=2,
            )
            return _rms_speech_probability

    def _current_silence_frame_limit(self) -> int:
        buffered_sec = (len(self._speech_buf) / 2) / self.config.sample_rate
        silence_ms = (
            self.config.long_utterance_silence_ms
            if buffered_sec >= self.config.long_utterance_threshold_sec
            else self.config.base_silence_ms
        )
        return max(1, round((silence_ms / 1000.0) / self._frame_sec))

    def _emit_current_segment(self, *, forced: bool) -> VADSegment | None:
        if not self._speech_buf:
            return None
        voiced_sec = self._voiced_frames * self._frame_sec
        payload = bytes(self._speech_buf)
        duration_sec = (len(payload) / 2) / self.config.sample_rate
        self._clear_speech_state()
        if voiced_sec < self.config.min_emit_voiced_sec and not forced:
            return None
        if not payload:
            return None
        return VADSegment(
            pcm16_bytes=payload,
            sample_rate=self.config.sample_rate,
            duration_sec=duration_sec,
            voiced_duration_sec=voiced_sec,
            forced_flush=forced,
        )

    def _clear_speech_state(self) -> None:
        self._speech_buf.clear()
        self._onset_buf.clear()
        self._in_speech = False
        self._consecutive_speech = 0
        self._consecutive_silence = 0
        self._voiced_frames = 0

    def process_frame(self, pcm16_bytes: bytes) -> list[VADSegment]:
        """Buffer arbitrary PCM16 byte slices, evaluate 32 ms frames, and emit segments."""
        if not pcm16_bytes:
            return []
        self._pending_tail.extend(pcm16_bytes)
        emitted: list[VADSegment] = []

        while len(self._pending_tail) >= self._frame_bytes:
            frame = bytes(self._pending_tail[: self._frame_bytes])
            del self._pending_tail[: self._frame_bytes]
            prob = self._prob_fn(frame)
            is_speech = prob >= self.config.speech_threshold

            if not self._in_speech:
                if is_speech:
                    self._onset_buf.append(frame)
                    self._consecutive_speech += 1
                    if self._consecutive_speech >= self.config.min_trigger_frames:
                        for pre in self._pre_roll:
                            self._speech_buf.extend(pre)
                        for onset_frame in self._onset_buf:
                            self._speech_buf.extend(onset_frame)
                        self._voiced_frames = len(self._onset_buf)
                        self._onset_buf.clear()
                        self._pre_roll.clear()
                        self._in_speech = True
                        self._consecutive_silence = 0
                else:
                    for stale in self._onset_buf:
                        self._pre_roll.append(stale)
                    self._onset_buf.clear()
                    self._consecutive_speech = 0
                    self._pre_roll.append(frame)
            else:
                self._speech_buf.extend(frame)
                if is_speech:
                    self._voiced_frames += 1
                    self._consecutive_silence = 0
                else:
                    self._consecutive_silence += 1

                buffered_sec = (len(self._speech_buf) / 2) / self.config.sample_rate
                if buffered_sec >= self.config.max_chunk_sec:
                    seg = self._emit_current_segment(forced=True)
                    if seg is not None:
                        emitted.append(seg)
                elif self._consecutive_silence >= self._current_silence_frame_limit():
                    seg = self._emit_current_segment(forced=False)
                    if seg is not None:
                        emitted.append(seg)

        return emitted

    def flush(self) -> VADSegment | None:
        """Flush any active buffered speech (e.g., on manual end-of-speech button)."""
        if self._pending_tail and self._in_speech:
            self._speech_buf.extend(self._pending_tail)
        self._pending_tail.clear()
        if not self._in_speech and self._onset_buf:
            for pre in self._pre_roll:
                self._speech_buf.extend(pre)
            for onset_frame in self._onset_buf:
                self._speech_buf.extend(onset_frame)
            self._voiced_frames = max(1, len(self._onset_buf))
        if not self._speech_buf:
            self._clear_speech_state()
            return None
        return self._emit_current_segment(forced=True)

    def reset(self) -> None:
        """Wipe all audio ring buffers from RAM immediately."""
        self._pending_tail.clear()
        self._pre_roll.clear()
        self._clear_speech_state()
