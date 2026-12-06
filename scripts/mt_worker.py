"""Isolated JSON-RPC worker for IndicTrans2 translation (transformers==4.46.3).

Runs in a separate virtualenv pinned to transformers==4.46.3 so IndicTrans2
custom model/tokenizer code executes without transformers>=5 monkey-patches,
while the parent process stays on transformers>=5 for bodhan-ai/indic-speak.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

INDIC_INDIC_MODEL_ID = "ai4bharat/indictrans2-indic-indic-1B"
EN_INDIC_MODEL_ID = "ai4bharat/indictrans2-en-indic-dist-200M"
INDIC_EN_MODEL_ID = "ai4bharat/indictrans2-indic-en-dist-200M"


def select_mt_model_id(src_flores: str, tgt_flores: str) -> str:
    """Select the appropriate IndicTrans2 checkpoint for the language pair."""
    src_is_en = src_flores == "eng_Latn"
    tgt_is_en = tgt_flores == "eng_Latn"
    if src_is_en and tgt_is_en:
        raise ValueError("Source and target cannot both be eng_Latn")
    if src_is_en:
        return EN_INDIC_MODEL_ID
    if tgt_is_en:
        return INDIC_EN_MODEL_ID
    return INDIC_INDIC_MODEL_ID


class IndicTrans2Engine:
    """Lazy-loading IndicTrans2 engine supporting Indic-Indic and En<->Indic."""

    def __init__(self, device: str = "auto", models_dir: Path | None = None) -> None:
        self.requested_device = device
        self.models_dir = models_dir
        self._active_model_id: str | None = None
        self._tokenizer: Any = None
        self._model: Any = None
        self._processor: Any = None
        self._device: str = "cpu"

    def _resolve_model_source(self, model_id: str, token: str | None) -> str:
        if self.models_dir is None:
            return model_id
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        slug = model_id.split("/", 1)[-1]
        target_dir = self.models_dir / slug
        if (
            (target_dir / "config.json").is_file()
            and (target_dir / "model.safetensors").is_file()
        ):
            return str(target_dir)
        if not os.access(self.models_dir, os.W_OK):
            return model_id
        snapshot_download(
            model_id,
            local_dir=str(target_dir),
            ignore_patterns=["pytorch_model.bin", "*.png"],
            token=token,
        )
        return str(target_dir)

    def _ensure_loaded(self, model_id: str) -> None:
        if self._active_model_id == model_id and self._model is not None:
            return

        import torch  # noqa: PLC0415
        from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: PLC0415

        use_cuda = (self.requested_device == "cuda") or (
            self.requested_device == "auto" and torch.cuda.is_available()
        )
        target_device = "cuda" if use_cuda else "cpu"
        dtype = torch.float16 if use_cuda else torch.float32
        token = os.environ.get("HF_TOKEN") or None

        # Resolve source and tokenizer BEFORE evicting any currently hot model so
        # a gated/missing direction (e.g. 403 GatedRepoError) leaves the active
        # checkpoint untouched in memory.
        model_source = self._resolve_model_source(model_id, token)
        new_tokenizer = AutoTokenizer.from_pretrained(
            model_source, trust_remote_code=True, token=token
        )

        self.unload()
        self._device = target_device
        self._tokenizer = new_tokenizer
        self._model = AutoModelForSeq2SeqLM.from_pretrained(
            model_source,
            trust_remote_code=True,
            torch_dtype=dtype,
            token=token,
        ).to(self._device)
        self._model.eval()
        self._processor = IndicProcessor(inference=True)
        self._active_model_id = model_id

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        """Translate a single text segment from src_flores to tgt_flores."""
        if not text.strip():
            return ""
        import torch  # noqa: PLC0415

        model_id = select_mt_model_id(src_flores, tgt_flores)
        self._ensure_loaded(model_id)

        batch = self._processor.preprocess_batch(
            [text], src_lang=src_flores, tgt_lang=tgt_flores
        )
        inputs = self._tokenizer(
            batch,
            truncation=True,
            padding="longest",
            return_tensors="pt",
            return_attention_mask=True,
        ).to(self._device)
        with torch.no_grad():
            generated = self._model.generate(
                **inputs,
                use_cache=True,
                min_length=0,
                max_length=256,
                num_beams=5,
                num_return_sequences=1,
            )
        decoded = self._tokenizer.batch_decode(
            generated,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=True,
        )
        if hasattr(self._processor, "postprocess_batch"):
            post = self._processor.postprocess_batch(decoded, lang=tgt_flores)
        else:
            post = self._processor.decode_batch(
                decoded, src_lang=src_flores, tgt_lang=tgt_flores
            )
        return str(post[0]).strip() if post else ""

    def unload(self) -> None:
        """Release model weights and reclaim CUDA memory."""
        self._model = None
        self._tokenizer = None
        self._processor = None
        self._active_model_id = None
        gc.collect()
        try:
            import torch  # noqa: PLC0415

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


def handle_request(
    req: dict[str, Any],
    translator: Callable[[str, str, str], str],
    unloader: Callable[[], None],
) -> tuple[dict[str, Any], bool]:
    """Handle one JSON-RPC request and return (response, should_exit)."""
    op = req.get("op")
    if op == "ping":
        return {"ok": True, "op": "ping"}, False
    if op == "translate":
        t0 = time.perf_counter()
        translated = translator(
            str(req["text"]), str(req["src_flores"]), str(req["tgt_flores"])
        )
        mt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {"ok": True, "translated_text": translated, "mt_ms": mt_ms}, False
    if op == "warmup":
        _ = translator(
            "नमस्ते",
            str(req.get("src_flores", "hin_Deva")),
            str(req.get("tgt_flores", "tam_Taml")),
        )
        return {"ok": True, "op": "warmup"}, False
    if op == "unload":
        unloader()
        return {"ok": True, "op": "unload"}, True
    return {"ok": False, "error": f"Unknown operation: {op!r}"}, False


def serve_stdio(engine: IndicTrans2Engine | None = None) -> int:
    """Serve newline-delimited JSON-RPC translation requests over stdin/stdout."""
    active_engine = engine or IndicTrans2Engine()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        should_exit = False
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("JSON-RPC request must be an object")
            resp, should_exit = handle_request(
                req, active_engine.translate, active_engine.unload
            )
        except (
            json.JSONDecodeError,
            ImportError,
            KeyError,
            LookupError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            resp = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "preserved_active_model": active_engine._active_model_id,
            }

        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        if should_exit:
            break
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for the isolated IndicTrans2 worker."""
    parser = argparse.ArgumentParser(description="Isolated IndicTrans2 JSON-RPC worker")
    parser.add_argument("--device", default="auto", choices=("auto", "cuda", "cpu"))
    parser.add_argument("--models-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    return serve_stdio(IndicTrans2Engine(device=args.device, models_dir=args.models_dir))


if __name__ == "__main__":
    raise SystemExit(main())
