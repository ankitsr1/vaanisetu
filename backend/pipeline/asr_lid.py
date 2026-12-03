"""Bodhan Indic-Transcribe Core ASR wrapper with 1.5s voiced gate & LID hysteresis."""

from __future__ import annotations

import importlib.util
import os
import struct
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.pipeline.interfaces import ASRResult, BaseASR, validate_model_license

ASR_MODEL_ID = "bodhan-ai/indic-transcribe-core"
ASR_MODEL_LICENSE = "Indic Open Model License v1.0"
CONFUSABLE_LID_PAIRS: tuple[frozenset[str], ...] = (
    frozenset({"bn", "as"}),
    frozenset({"hi", "mr", "bho", "mai", "ne"}),
    frozenset({"hi", "ur"}),
)


@dataclass
class LIDHysteresisConfig:
    """Short-utterance guard and session language stickiness thresholds."""

    min_voiced_sec: float = 1.5
    switch_min_prob: float = 0.85
    switch_min_margin: float = 0.15
    default_fallback_lang: str = "hi"


class LIDHysteresisTracker:
    """Stabilize auto-LID across turns so short clips do not flip bn/as or hi/mr."""

    def __init__(self, config: LIDHysteresisConfig | None = None) -> None:
        self.config = config or LIDHysteresisConfig()
        self.active_lang: str | None = None

    def reset(self) -> None:
        """Clear session language state."""
        self.active_lang = None

    def decide(
        self,
        topk: Sequence[tuple[str, float]],
        *,
        voiced_duration_sec: float,
    ) -> tuple[str, float, bool, bool]:
        """Resolve stable language from ranked ``identify()`` candidates.

        Returns ``(chosen_lang, confidence, hysteresis_held, skipped_short_clip)``.
        """
        if not topk:
            lang = self.active_lang or self.config.default_fallback_lang
            return lang, 0.0, self.active_lang is not None, False

        norm_topk = [(str(code).strip().lower(), float(prob)) for code, prob in topk]
        top1_lang, top1_prob = norm_topk[0]
        top2_prob = norm_topk[1][1] if len(norm_topk) > 1 else 0.0
        margin = top1_prob - top2_prob

        if voiced_duration_sec < self.config.min_voiced_sec:
            chosen = self.active_lang or top1_lang
            return chosen, top1_prob, self.active_lang is not None, True

        if self.active_lang is None:
            self.active_lang = top1_lang
            return top1_lang, top1_prob, False, False

        if top1_lang == self.active_lang:
            return top1_lang, top1_prob, False, False

        can_switch = (
            top1_prob >= self.config.switch_min_prob
            and margin >= self.config.switch_min_margin
        )
        if can_switch:
            self.active_lang = top1_lang
            return top1_lang, top1_prob, False, False

        # Preserve prior speaker language when confidence or top-1/top-2 margin is ambiguous.
        held_prob = next(
            (prob for lang, prob in norm_topk if lang == self.active_lang),
            top1_prob,
        )
        return self.active_lang, held_prob, True, False


def select_compute_dtype_for_cuda(device: str = "auto") -> Any:
    """Use fp16 on SM < 8.0 (e.g. Tesla T4) to avoid slow bf16 software emulation."""
    import torch  # noqa: PLC0415

    use_cuda = (device == "cuda") or (device == "auto" and torch.cuda.is_available())
    if not use_cuda:
        return torch.float32
    major, _minor = torch.cuda.get_device_capability()
    return torch.bfloat16 if major >= 8 else torch.float16


def _load_isolated_module(module_alias: str, file_path: Path, repo_dir: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_alias, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module spec from {file_path}")
    module = importlib.util.module_from_spec(spec)
    repo_str = str(repo_dir)
    added = repo_str not in sys.path
    if added:
        sys.path.insert(0, repo_str)
    try:
        sys.modules[module_alias] = module
        spec.loader.exec_module(module)
        return module
    finally:
        if added and repo_str in sys.path:
            sys.path.remove(repo_str)


def _pcm16_bytes_to_float_array(pcm16_bytes: bytes) -> Any:
    import numpy as np  # noqa: PLC0415

    samples = len(pcm16_bytes) // 2
    if samples == 0:
        return np.zeros((0,), dtype=np.float32)
    ints = struct.unpack(f"<{samples}h", pcm16_bytes[: samples * 2])
    return np.asarray(ints, dtype=np.float32) / 32768.0


class IndicTranscribeASR(BaseASR):
    """Streaming-friendly wrapper around ``bodhan-ai/indic-transcribe-core``."""

    def __init__(
        self,
        model_id: str = ASR_MODEL_ID,
        *,
        device: str = "auto",
        models_dir: Path | None = None,
        hysteresis_config: LIDHysteresisConfig | None = None,
    ) -> None:
        validate_model_license(ASR_MODEL_LICENSE, model_id)
        self.model_id = model_id
        self.device = device
        self.models_dir = models_dir
        self._tracker = LIDHysteresisTracker(hysteresis_config)
        self._model: Any = None
        self._recommended_langs: Sequence[str] | None = None

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch  # noqa: PLC0415
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        if self.models_dir is not None:
            target_dir = self.models_dir / self.model_id.split("/", 1)[-1]
            if (
                (target_dir / "indic_transcribe.py").is_file()
                and (target_dir / "model.safetensors").is_file()
            ):
                model_dir = target_dir
            elif os.access(self.models_dir, os.W_OK):
                snapshot_download(
                    self.model_id,
                    local_dir=str(target_dir),
                    ignore_patterns=["nemo/*", "*.png"],
                )
                model_dir = target_dir
            else:
                model_dir = Path(
                    snapshot_download(self.model_id, ignore_patterns=["nemo/*", "*.png"])
                )
        else:
            model_dir = Path(
                snapshot_download(self.model_id, ignore_patterns=["nemo/*", "*.png"])
            )

        native_file = model_dir / "indic_transcribe.py"
        if not native_file.is_file():
            raise FileNotFoundError(f"Expected indic_transcribe.py in {model_dir}")

        mod = _load_isolated_module("bodhan_indic_transcribe_stream", native_file, model_dir)
        dtype = select_compute_dtype_for_cuda(self.device)
        resolved_device = (
            "cuda"
            if (self.device == "cuda" or (self.device == "auto" and torch.cuda.is_available()))
            else "cpu"
        )
        self._model = mod.IndicTranscribe.from_pretrained(
            str(model_dir),
            device=resolved_device,
            dtype=dtype,
        )
        self._recommended_langs = getattr(mod, "RECOMMENDED_LANGS", None)

    def warmup(self) -> None:
        """Warm up encoder + decoder kernels before serving live turns."""
        import numpy as np  # noqa: PLC0415

        self._ensure_loaded()
        _ = self._model.transcribe(np.zeros((16_000,), dtype=np.float32), lang="hi")

    def identify(self, pcm16_bytes: bytes, topk: int = 5) -> list[tuple[str, float]]:
        """Run encoder-only ranked LID on raw PCM16 audio in memory."""
        self._ensure_loaded()
        wav = _pcm16_bytes_to_float_array(pcm16_bytes)
        if len(wav) == 0:
            return []
        return list(
            self._model.identify(
                wav, topk=topk, allowed_langs=self._recommended_langs
            )
        )

    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        """Transcribe in-memory 16 kHz mono PCM16 with LID gating and hysteresis."""
        if sample_rate != 16_000:
            raise ValueError(f"IndicTranscribeASR requires 16000 Hz audio, got {sample_rate}")
        self._ensure_loaded()
        wav = _pcm16_bytes_to_float_array(pcm16_bytes)
        if len(wav) == 0:
            return ASRResult(text="", lang=self._tracker.active_lang or "hi", confidence=0.0)

        t0 = time.perf_counter()
        duration_sec = (
            voiced_duration_sec
            if voiced_duration_sec is not None
            else len(wav) / float(sample_rate)
        )
        topk: tuple[tuple[str, float], ...] = ()
        held = False
        skipped_short = False

        if lang is not None:
            resolved_lang = lang.strip().lower()
            confidence = 1.0
        else:
            raw_topk = self._model.identify(
                wav, topk=5, allowed_langs=self._recommended_langs
            )
            topk = tuple((str(code), float(prob)) for code, prob in raw_topk)
            resolved_lang, confidence, held, skipped_short = self._tracker.decide(
                topk, voiced_duration_sec=duration_sec
            )

        out = self._model.transcribe(
            wav,
            lang=resolved_lang,
            allowed_langs=self._recommended_langs,
        )
        text = str(out[0] if isinstance(out, tuple) else out).strip()
        asr_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ASRResult(
            text=text,
            lang=resolved_lang,
            confidence=confidence,
            topk=topk,
            hysteresis_held=held,
            lid_skipped_short_clip=skipped_short,
            asr_ms=asr_ms,
        )

    def reset_session(self) -> None:
        self._tracker.reset()
