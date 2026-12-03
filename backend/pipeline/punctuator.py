"""Optional punctuation restoration via ai4bharat/Cadence-Fast (MIT)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.pipeline.interfaces import BasePunctuator, validate_model_license

CADENCE_FAST_MODEL_ID = "ai4bharat/Cadence-Fast"
CADENCE_FAST_LICENSE = "MIT"


class CadencePunctuator(BasePunctuator):
    """Restores sentence & clause punctuation for unpunctuated streaming ASR outputs.

    Note: ``ai4bharat/Cadence-Fast`` is a Gemma-3-270M punctuation model (NOT an
    acoustic end-of-turn detector). Leave ``enabled=False`` when ``bodhan-ai/indic-transcribe-core``
    already emits punctuation, and enable when using ``IndicConformer``.
    """

    def __init__(
        self,
        *,
        enabled: bool = False,
        model_id: str = CADENCE_FAST_MODEL_ID,
        device: str = "auto",
        models_dir: Path | None = None,
    ) -> None:
        validate_model_license(CADENCE_FAST_LICENSE, model_id)
        self.enabled = enabled
        self.model_id = model_id
        self.device = device
        self.models_dir = models_dir
        self._pipe: Any = None

    def _ensure_loaded(self) -> None:
        if self._pipe is not None:
            return
        import torch  # noqa: PLC0415
        from huggingface_hub import snapshot_download  # noqa: PLC0415
        from transformers import pipeline  # noqa: PLC0415

        if self.models_dir is not None:
            target = self.models_dir / self.model_id.split("/", 1)[-1]
            if not (target / "config.json").is_file():
                snapshot_download(self.model_id, local_dir=str(target))
            src = str(target)
        else:
            src = self.model_id

        use_cuda = (self.device == "cuda") or (
            self.device == "auto" and torch.cuda.is_available()
        )
        self._pipe = pipeline(
            "text2text-generation",
            model=src,
            device=0 if use_cuda else -1,
        )

    def restore(self, text: str, lang: str) -> str:
        """Restore punctuation when enabled and text is non-empty."""
        stripped = text.strip()
        if not self.enabled or not stripped:
            return stripped
        self._ensure_loaded()
        prompt = f"[{lang}] {stripped}"
        out = self._pipe(prompt, max_new_tokens=max(64, len(stripped) // 2 + 32))
        if isinstance(out, list) and out and isinstance(out[0], dict):
            candidate = str(out[0].get("generated_text", "")).strip()
            if candidate:
                return candidate
        return stripped
