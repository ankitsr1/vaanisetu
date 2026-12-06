"""Translation backends: Isolated IndicTrans2 RPC worker + optional CTranslate2."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

from backend.pipeline.interfaces import BaseMT, validate_model_license
from scripts.mt_worker import (
    EN_INDIC_MODEL_ID,
    INDIC_EN_MODEL_ID,
    INDIC_INDIC_MODEL_ID,
    select_mt_model_id,
)

MT_MODEL_LICENSE = "MIT"
DEFAULT_MT_PYTHON = Path("/opt/venvs/mt_it2/bin/python")
DEFAULT_WORKER_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "mt_worker.py"


class IsolatedIndicTrans2MT(BaseMT):
    """Thread-safe persistent JSON-RPC client wrapping ``scripts/mt_worker.py``.

    Supports all 3 IndicTrans2 routes automatically:
    - Indic <-> Indic: ``ai4bharat/indictrans2-indic-indic-1B``
    - English -> Indic: ``ai4bharat/indictrans2-en-indic-dist-200M``
    - Indic -> English: ``ai4bharat/indictrans2-indic-en-dist-200M``
    """

    def __init__(
        self,
        *,
        mt_python: Path | None = None,
        worker_script: Path | None = None,
        device: str = "auto",
        models_dir: Path | None = None,
    ) -> None:
        validate_model_license(MT_MODEL_LICENSE, INDIC_INDIC_MODEL_ID)
        validate_model_license(MT_MODEL_LICENSE, EN_INDIC_MODEL_ID)
        validate_model_license(MT_MODEL_LICENSE, INDIC_EN_MODEL_ID)
        if mt_python is not None:
            self.mt_python = mt_python
        elif DEFAULT_MT_VENV_EXISTS():
            self.mt_python = DEFAULT_MT_PYTHON
        else:
            self.mt_python = Path(sys.executable)
        self.worker_script = worker_script or DEFAULT_WORKER_SCRIPT
        self.device = device
        self.models_dir = models_dir
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    def _ensure_started(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        if not self.worker_script.is_file():
            raise FileNotFoundError(f"MT worker script not found: {self.worker_script}")

        kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": None,
            "text": True,
            "encoding": "utf-8",
            "bufsize": 1,
        }
        if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        cmd = [str(self.mt_python), str(self.worker_script), "--device", self.device]
        if self.models_dir is not None:
            cmd.extend(["--models-dir", str(self.models_dir)])

        self._proc = subprocess.Popen(cmd, **kwargs)
        ping = self._rpc_locked({"op": "ping"})
        if not ping.get("ok"):
            raise RuntimeError(f"MT worker ping failed: {ping}")

    def _rpc_locked(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError("MT worker process is not running")
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()
        raw_line = self._proc.stdout.readline()
        if not raw_line:
            rc = self._proc.poll()
            raise RuntimeError(f"MT worker exited unexpectedly (returncode={rc})")
        resp = json.loads(raw_line)
        if not isinstance(resp, dict) or not resp.get("ok"):
            err = resp.get("error", "Unknown MT worker error") if isinstance(resp, dict) else resp
            raise RuntimeError(str(err))
        return resp

    def warmup(self, src_flores: str = "hin_Deva", tgt_flores: str = "tam_Taml") -> None:
        """Preload the checkpoint required for the given route."""
        with self._lock:
            self._ensure_started()
            self._rpc_locked(
                {"op": "warmup", "src_flores": src_flores, "tgt_flores": tgt_flores}
            )

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        """Translate text across any Indic/English pair cleanly."""
        if not text.strip() or src_flores == tgt_flores:
            return text.strip()
        _ = select_mt_model_id(src_flores, tgt_flores)
        with self._lock:
            self._ensure_started()
            resp = self._rpc_locked(
                {
                    "op": "translate",
                    "text": text,
                    "src_flores": src_flores,
                    "tgt_flores": tgt_flores,
                }
            )
            return str(resp.get("translated_text", "")).strip()

    def unload(self) -> None:
        """Cleanly shut down the worker process and release GPU memory."""
        with self._lock:
            proc = self._proc
            self._proc = None
            if proc is None:
                return
            try:
                if proc.poll() is None and proc.stdin is not None:
                    proc.stdin.write(json.dumps({"op": "unload"}) + "\n")
                    proc.stdin.flush()
                    proc.wait(timeout=15)
            except (OSError, subprocess.TimeoutExpired, BrokenPipeError):
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    proc.kill()
            finally:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream is not None:
                        with contextlib.suppress(OSError):
                            stream.close()


def DEFAULT_MT_VENV_EXISTS() -> bool:
    return DEFAULT_MT_PYTHON.is_file()


def _import_indic_processor() -> Any:
    """Import IndicProcessor while preserving transformers>=5.x compatibility."""
    import transformers.tokenization_utils as tu  # noqa: PLC0415
    import transformers.tokenization_utils_base as tub  # noqa: PLC0415

    if not hasattr(tu, "PreTrainedTokenizerBase") and hasattr(tub, "PreTrainedTokenizerBase"):
        tu.PreTrainedTokenizerBase = tub.PreTrainedTokenizerBase  # type: ignore[attr-defined]
    from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]

    return IndicProcessor


class _LocalIndicTransCT2Tokenizer:
    """Version-independent SentencePiece + vocab tokenizer matching IndicTransTokenizer."""

    def __init__(self, model_dir: Path) -> None:
        from sentencepiece import SentencePieceProcessor  # noqa: PLC0415

        self._src_encoder: dict[str, int] = json.loads(
            (model_dir / "dict.SRC.json").read_text(encoding="utf-8")
        )
        self._tgt_encoder: dict[str, int] = json.loads(
            (model_dir / "dict.TGT.json").read_text(encoding="utf-8")
        )
        self._src_decoder: dict[int, str] = {v: k for k, v in self._src_encoder.items()}
        self._tgt_decoder: dict[int, str] = {v: k for k, v in self._tgt_encoder.items()}
        self._src_spm = SentencePieceProcessor(model_file=str(model_dir / "model.SRC"))
        self._tgt_spm = SentencePieceProcessor(model_file=str(model_dir / "model.TGT"))
        self._unk_id = int(self._src_encoder.get("<unk>", 3))
        self._eos_id = int(self._src_encoder.get("</s>", 2))
        self._special_ids = {
            int(self._tgt_encoder.get("<s>", 0)),
            int(self._tgt_encoder.get("<pad>", 1)),
            int(self._tgt_encoder.get("</s>", 2)),
            int(self._tgt_encoder.get("<unk>", 3)),
        }
        self._input_mode = True
        self._encoder = self._src_encoder
        self._decoder = self._src_decoder

    def _switch_to_input_mode(self) -> None:
        self._input_mode = True
        self._encoder = self._src_encoder
        self._decoder = self._src_decoder

    def _switch_to_target_mode(self) -> None:
        self._input_mode = False
        self._encoder = self._tgt_encoder
        self._decoder = self._tgt_decoder

    def __call__(self, texts: list[str], *, truncation: bool = True) -> dict[str, list[list[int]]]:
        input_ids: list[list[int]] = []
        for text in texts:
            if self._input_mode:
                parts = text.split(" ", 2)
                if len(parts) == 3:
                    src_lang, tgt_lang, body = parts
                    pieces = [src_lang, tgt_lang, *self._src_spm.EncodeAsPieces(body)]
                else:
                    pieces = self._src_spm.EncodeAsPieces(text)
                unk_id = int(self._src_encoder.get("<unk>", 3))
                eos_id = int(self._src_encoder.get("</s>", 2))
            else:
                pieces = self._tgt_spm.EncodeAsPieces(text)
                unk_id = int(self._tgt_encoder.get("<unk>", 3))
                eos_id = int(self._tgt_encoder.get("</s>", 2))
            ids = [int(self._encoder.get(tok, unk_id)) for tok in pieces]
            if truncation and len(ids) >= 256:
                ids = ids[:255]
            ids.append(eos_id)
            input_ids.append(ids)
        return {"input_ids": input_ids}

    def convert_ids_to_tokens(self, ids: list[int]) -> list[str]:
        return [self._decoder.get(int(idx), "<unk>") for idx in ids]

    def convert_tokens_to_ids(self, tokens: list[str]) -> list[int]:
        unk_id = int(self._encoder.get("<unk>", self._unk_id))
        return [int(self._encoder.get(tok, unk_id)) for tok in tokens]

    def decode(
        self,
        ids: list[int],
        *,
        skip_special_tokens: bool = True,
        clean_up_tokenization_spaces: bool = True,
    ) -> str:
        _ = clean_up_tokenization_spaces
        kept = [
            int(idx)
            for idx in ids
            if not skip_special_tokens or int(idx) not in self._special_ids
        ]
        toks = self.convert_ids_to_tokens(kept)
        return "".join(toks).replace("▁", " ").strip()


class CTranslate2MT(BaseMT):
    """Optional CTranslate2 INT8/FP16 IndicTrans2 backend for low-latency benchmarking."""

    def __init__(
        self,
        *,
        ct2_models_dir: Path,
        hf_models_dir: Path | None = None,
        device: str = "auto",
        compute_type: str = "int8_float16",
    ) -> None:
        validate_model_license(MT_MODEL_LICENSE, INDIC_INDIC_MODEL_ID)
        self.ct2_models_dir = ct2_models_dir
        self.hf_models_dir = hf_models_dir
        self.device = device
        self.compute_type = compute_type
        self._lock = threading.Lock()
        self._active_model_id: str | None = None
        self._models: OrderedDict[str, tuple[Any, Any, Any]] = OrderedDict()
        self._max_cached_models = max(
            2, min(4, int(os.environ.get("VAANISETU_MT_CACHE_MODELS", "3")))
        )
        self._translator: Any = None
        self._tokenizer: Any = None
        self._processor: Any = None
        self._beam_size = max(1, min(5, int(os.environ.get("VAANISETU_MT_BEAM_SIZE", "1"))))
        self._tx_cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()

    def _resolve_hf_source(self, model_id: str) -> str:
        slug = model_id.split("/", 1)[-1]
        ct2_dir = self.ct2_models_dir / slug
        if (ct2_dir / "tokenizer_config.json").is_file():
            return str(ct2_dir)
        if self.hf_models_dir is not None and (self.hf_models_dir / slug / "config.json").is_file():
            return str(self.hf_models_dir / slug)
        return model_id

    def _ensure_loaded(self, model_id: str) -> None:
        cached_bundle = self._models.get(model_id)
        if cached_bundle is not None:
            self._models.move_to_end(model_id)
            self._translator, self._tokenizer, self._processor = cached_bundle
            self._active_model_id = model_id
            return
        if self._active_model_id == model_id and self._translator is not None:
            return
        import ctranslate2  # noqa: PLC0415
        from transformers import AutoTokenizer  # noqa: PLC0415

        IndicProcessor = _import_indic_processor()

        slug = model_id.split("/", 1)[-1]
        ct2_dir = self.ct2_models_dir / slug
        if not (ct2_dir / "model.bin").is_file():
            raise FileNotFoundError(
                f"Converted CTranslate2 model missing at {ct2_dir}; "
                "run ctranslate2.converters.TransformersConverter first."
            )

        dev = self.device
        if dev == "auto":
            import torch  # noqa: PLC0415

            dev = "cuda" if torch.cuda.is_available() else "cpu"
        ctype = self.compute_type if dev == "cuda" else "int8"

        hf_src = self._resolve_hf_source(model_id)
        if (
            (ct2_dir / "dict.SRC.json").is_file()
            and (ct2_dir / "dict.TGT.json").is_file()
            and (ct2_dir / "model.SRC").is_file()
            and (ct2_dir / "model.TGT").is_file()
        ):
            tokenizer = _LocalIndicTransCT2Tokenizer(ct2_dir)
        else:
            token = os.environ.get("HF_TOKEN") or None
            tokenizer = AutoTokenizer.from_pretrained(
                hf_src, trust_remote_code=True, token=token
            )
        translator = ctranslate2.Translator(
            str(ct2_dir),
            device=dev,
            compute_type=ctype,
            inter_threads=1,
            intra_threads=2,
        )
        processor = IndicProcessor(inference=True)
        self._models[model_id] = (translator, tokenizer, processor)
        while len(self._models) > self._max_cached_models:
            self._models.popitem(last=False)
        self._translator, self._tokenizer, self._processor = translator, tokenizer, processor
        self._active_model_id = model_id

    def warmup(self, pairs: tuple[tuple[str, str], ...] | None = None) -> None:
        """Pre-load multiple direction models in VRAM to eliminate hot-swap reload spikes."""
        target_pairs = pairs or (("hin_Deva", "tam_Taml"), ("eng_Latn", "hin_Deva"))
        seen_ids: set[str] = set()
        with self._lock:
            for src_f, tgt_f in target_pairs:
                mid = self.select_model_id(src_f, tgt_f)
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
                slug = mid.split("/", 1)[-1]
                if (self.ct2_models_dir / slug / "model.bin").is_file():
                    self._ensure_loaded(mid)

    def select_model_id(self, src_flores: str, tgt_flores: str) -> str:
        """Select checkpoint ID for the given FLORES language pair."""
        return select_mt_model_id(src_flores, tgt_flores)

    def translate(
        self,
        text: str,
        src_flores: str,
        tgt_flores: str,
        *,
        cache_bypass: bool = False,
    ) -> str:
        if not text.strip() or src_flores == tgt_flores:
            return text.strip()
        cache_key = (src_flores, tgt_flores, text.strip())
        if not cache_bypass:
            cached = self._tx_cache.get(cache_key)
            if cached is not None:
                self._tx_cache.move_to_end(cache_key)
                return cached
        model_id = self.select_model_id(src_flores, tgt_flores)
        with self._lock:
            self._ensure_loaded(model_id)
            batch = self._processor.preprocess_batch(
                [text], src_lang=src_flores, tgt_lang=tgt_flores
            )
            if hasattr(self._tokenizer, "_switch_to_input_mode"):
                self._tokenizer._switch_to_input_mode()
            tokens = self._tokenizer.convert_ids_to_tokens(
                self._tokenizer(batch, truncation=True)["input_ids"][0]
            )
            results = self._translator.translate_batch(
                [tokens], beam_size=self._beam_size, max_decoding_length=256
            )
            hyp_tokens = results[0].hypotheses[0]
            if hasattr(self._tokenizer, "_switch_to_target_mode"):
                self._tokenizer._switch_to_target_mode()
            hyp_ids = self._tokenizer.convert_tokens_to_ids(hyp_tokens)
            decoded = [
                self._tokenizer.decode(
                    hyp_ids, skip_special_tokens=True, clean_up_tokenization_spaces=True
                )
            ]
            if hasattr(self._processor, "postprocess_batch"):
                post = self._processor.postprocess_batch(decoded, lang=tgt_flores)
            else:
                post = self._processor.decode_batch(
                    decoded, src_lang=src_flores, tgt_lang=tgt_flores
                )
            out = str(post[0]).strip() if post else ""
            if out and not cache_bypass and len(cache_key[2]) <= 320:
                self._tx_cache[cache_key] = out
                if len(self._tx_cache) > 128:
                    self._tx_cache.popitem(last=False)
            return out
