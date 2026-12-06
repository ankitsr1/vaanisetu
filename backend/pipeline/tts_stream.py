"""Streaming TTS via bodhan-ai/indic-speak with fp16 T4 optimization and barge-in."""

from __future__ import annotations

import importlib.util
import os
import queue
import sys
import threading
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.clause_chunker import split_clauses
from backend.pipeline.interfaces import BaseTTS, TTSChunk, validate_model_license

TTS_MODEL_ID = "bodhan-ai/indic-speak"
TTS_MODEL_LICENSE = "Indic Open Model License v1.0"
DEFAULT_SAMPLE_RATE = 24_000
NUM_SNAC_CODEBOOKS = 7
SNAC_SAMPLES_PER_FRAME = 2048  # 24 kHz SNAC quantizer frame stride


def select_tts_dtype(device: str = "auto") -> Any:
    """Choose float16 on Turing/older (T4 sm_75) and bfloat16 on Ampere/Ada+ (L4/A100)."""
    import torch  # noqa: PLC0415

    use_cuda = (device == "cuda") or (device == "auto" and torch.cuda.is_available())
    if not use_cuda:
        return torch.float32
    major, _minor = torch.cuda.get_device_capability()
    return torch.bfloat16 if major >= 8 else torch.float16


def floats_to_pcm16_bytes(samples: np.ndarray) -> bytes:
    """Convert float32 [-1.0, 1.0] mono audio to little-endian PCM16 bytes."""
    if samples.size == 0:
        return b""
    clipped = np.clip(samples, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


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


class IndicSpeakStreamingTTS(BaseTTS):
    """Clause + token streaming wrapper around ``bodhan-ai/indic-speak``."""

    sample_rate = DEFAULT_SAMPLE_RATE

    def __init__(
        self,
        model_id: str = TTS_MODEL_ID,
        *,
        device: str = "auto",
        models_dir: Path | None = None,
        token_streaming: bool = True,
        first_chunk_frames: int = 6,
        stream_chunk_frames: int = 12,
        overlap_frames: int = 4,
        use_torch_compile: bool = False,
        resolver: HometownResolver | None = None,
    ) -> None:
        validate_model_license(TTS_MODEL_LICENSE, model_id)
        self.model_id = model_id
        self.device = device
        self.models_dir = models_dir
        self.token_streaming = token_streaming
        self.first_chunk_frames = first_chunk_frames
        self.stream_chunk_frames = stream_chunk_frames
        self.overlap_frames = overlap_frames
        self.use_torch_compile = use_torch_compile
        self._resolver = resolver or HometownResolver()
        self._mod: Any = None
        self._tts: Any = None
        self._lock = threading.Lock()
        self.loaded_dtype_name: str = "unloaded"
        self.last_hit_max_new_tokens: bool = False

    def resolve_speaker(self, tgt_lang: str, speaker: str = "auto") -> str:
        """Resolve a verified Bodhan voice name for ``tgt_lang``."""
        info = self._resolver.get_language(tgt_lang)
        cleaned = speaker.strip()
        if not cleaned or cleaned.lower() == "auto":
            return info.female_voice
        if cleaned.lower() in {"female", "male"}:
            return info.pick_voice(cleaned)
        valid_names = {
            v.lower(): v
            for lang in self._resolver.list_languages()
            for v in (lang.female_voice, lang.male_voice)
        }
        canonical = valid_names.get(cleaned.lower())
        if canonical is None:
            raise ValueError(f"Unverified Bodhan Indic-Speak speaker: {speaker!r}")
        return canonical

    def _ensure_loaded(self) -> None:
        if self._tts is not None:
            return
        import torch  # noqa: PLC0415
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        if self.models_dir is not None:
            target_dir = self.models_dir / self.model_id.split("/", 1)[-1]
            if (
                (target_dir / "inference.py").is_file()
                and (target_dir / "model.safetensors").is_file()
            ):
                model_dir = target_dir
            elif os.access(self.models_dir, os.W_OK):
                snapshot_download(
                    self.model_id,
                    local_dir=str(target_dir),
                    ignore_patterns=["*.png"],
                )
                model_dir = target_dir
            else:
                model_dir = Path(snapshot_download(self.model_id, ignore_patterns=["*.png"]))
        else:
            model_dir = Path(snapshot_download(self.model_id, ignore_patterns=["*.png"]))

        inference_file = model_dir / "inference.py"
        if not inference_file.is_file():
            raise FileNotFoundError(f"Expected inference.py in {model_dir}")

        mod = _load_isolated_module("bodhan_indic_speak_stream", inference_file, model_dir)
        target_dtype = select_tts_dtype(self.device)
        resolved_device = (
            "cuda"
            if (self.device == "cuda" or (self.device == "auto" and torch.cuda.is_available()))
            else "cpu"
        )

        # Load SNAC & Vocos cleanly, then enforce compute-capability dtype (fp16 on T4).
        model_dir_str = str(model_dir)
        sys.path.insert(0, model_dir_str)
        try:
            tts = mod.TTS(model_dir_str, device=resolved_device)
        finally:
            if model_dir_str in sys.path:
                sys.path.remove(model_dir_str)

        if tts.lm.dtype != target_dtype:
            tts.lm = tts.lm.to(dtype=target_dtype)
        tts.lm.eval()

        if self.use_torch_compile and resolved_device == "cuda":
            try:
                tts.lm = torch.compile(tts.lm, mode="reduce-overhead")
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
                warnings.warn(
                    f"torch.compile skipped ({type(exc).__name__}: {exc})",
                    RuntimeWarning,
                    stacklevel=2,
                )

        self._mod = mod
        self._tts = tts
        self.loaded_dtype_name = str(tts.lm.dtype).replace("torch.", "")

    def warmup(self, speaker: str = "Anitha") -> None:
        """Warm up LM + SNAC + Vocos kernels so first turn TTFA stays crisp."""
        self._ensure_loaded()
        for _ in self.synthesize_stream("வணக்கம்", tgt_lang="ta", speaker=speaker):
            pass
        self.last_hit_max_new_tokens = False

    def _decode_snac_window(self, frame_tokens: list[int]) -> np.ndarray:
        """Decode exact 7*N SNAC audio tokens to float32 24 kHz waveform."""
        import torch  # noqa: PLC0415

        codes = self._mod.ids_to_codes(frame_tokens, self._tts._base, self._tts.device)
        with torch.inference_mode():
            z_q = self._tts.snac.quantizer.from_codes(codes)
            wav = self._tts.vocos(z_q.float())
        return wav[0, 0].clamp(-1, 1).float().cpu().numpy()

    def _synthesize_clause_streaming(
        self,
        text: str,
        *,
        speaker: str,
        clause_index: int,
        is_last_clause: bool,
        cancel_event: threading.Event | None,
        max_new_tokens: int = 2520,
    ) -> Iterator[TTSChunk]:
        import torch  # noqa: PLC0415
        from transformers import StoppingCriteria, StoppingCriteriaList  # noqa: PLC0415

        tts = self._tts
        mod = self._mod
        prompt = mod.build_prompt(tts.tok, text, speaker, "")
        prompt_len = len(prompt)
        input_ids = torch.tensor([prompt], device=tts.device)

        if not self.token_streaming:
            with torch.inference_mode(), warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", RuntimeWarning)
                wav = tts(text, speaker=speaker, max_new_tokens=max_new_tokens)
            if any("max_new_tokens" in str(item.message) for item in caught):
                self.last_hit_max_new_tokens = True
            pcm = floats_to_pcm16_bytes(np.asarray(wav, dtype=np.float32))
            if pcm:
                yield TTSChunk(
                    pcm16_bytes=pcm,
                    sample_rate=self.sample_rate,
                    clause_index=clause_index,
                    chunk_index=0,
                    is_final=is_last_clause,
                )
            return

        token_queue: queue.Queue[list[int] | None] = queue.Queue()
        gen_errors: list[BaseException] = []

        class _SNACTokenStreamer:
            def __init__(self) -> None:
                self._skipped_prompt = False

            def put(self, value: torch.Tensor) -> None:
                ids_list = value.reshape(-1).tolist()
                if not self._skipped_prompt:
                    self._skipped_prompt = True
                    if len(ids_list) >= prompt_len:
                        ids_list = ids_list[prompt_len:]
                if ids_list:
                    token_queue.put([int(t) for t in ids_list])

            def end(self) -> None:
                token_queue.put(None)

        class _BargeInStop(StoppingCriteria):
            def __call__(
                self,
                _input_ids: torch.LongTensor,
                _scores: torch.FloatTensor,
                **_kwargs: Any,
            ) -> bool:
                return bool(cancel_event is not None and cancel_event.is_set())

        streamer = _SNACTokenStreamer()
        stopping = StoppingCriteriaList([_BargeInStop()]) if cancel_event is not None else None

        def _generate() -> None:
            try:
                with torch.inference_mode():
                    tts.lm.generate(
                        input_ids=input_ids,
                        attention_mask=torch.ones_like(input_ids),
                        max_new_tokens=max_new_tokens,
                        eos_token_id=[tts._eos, tts.tok.eos_token_id],
                        pad_token_id=tts.tok.eos_token_id,
                        do_sample=True,
                        temperature=0.6,
                        top_p=0.9,
                        top_k=50,
                        streamer=streamer,
                        stopping_criteria=stopping,
                    )
            except BaseException as exc:  # noqa: BLE001, pragma: no cover - surfaced on consumer side
                gen_errors.append(exc)
            finally:
                token_queue.put(None)

        gen_thread = threading.Thread(target=_generate, daemon=True)
        gen_thread.start()

        base = tts._base
        hi = base + NUM_SNAC_CODEBOOKS * 4096
        audio_tokens: list[int] = []
        total_generated = 0
        emitted_frames = 0
        chunk_idx = 0
        hit_end = False

        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    break
                batch = token_queue.get()
                if batch is None:
                    hit_end = True
                else:
                    for tok_id in batch:
                        total_generated += 1
                        if base <= tok_id < hi:
                            audio_tokens.append(tok_id)
                        elif tok_id in (tts._eos, tts.tok.eos_token_id):
                            break

                complete_frames = len(audio_tokens) // NUM_SNAC_CODEBOOKS
                target_frames = (
                    self.first_chunk_frames if emitted_frames == 0 else self.stream_chunk_frames
                )
                guard_frames = 0 if hit_end else 1
                ready_frames = complete_frames - guard_frames

                if (ready_frames - emitted_frames) >= target_frames or (
                    hit_end and complete_frames > emitted_frames
                ):
                    end_frame = complete_frames if hit_end else ready_frames
                    ctx_start = max(0, emitted_frames - self.overlap_frames)
                    win_tokens = audio_tokens[
                        ctx_start * NUM_SNAC_CODEBOOKS : end_frame * NUM_SNAC_CODEBOOKS
                    ]
                    try:
                        wav_win = self._decode_snac_window(win_tokens)
                    except ValueError:
                        wav_win = np.zeros((0,), dtype=np.float32)

                    if wav_win.size > 0:
                        win_frames = max(1, end_frame - ctx_start)
                        stride = len(wav_win) / float(win_frames)
                        drop_samples = round((emitted_frames - ctx_start) * stride)
                        chunk_wav = wav_win[drop_samples:]
                        pcm = floats_to_pcm16_bytes(chunk_wav)
                        if pcm:
                            yield TTSChunk(
                                pcm16_bytes=pcm,
                                sample_rate=self.sample_rate,
                                clause_index=clause_index,
                                chunk_index=chunk_idx,
                                is_final=bool(is_last_clause and hit_end),
                            )
                            chunk_idx += 1
                    emitted_frames = end_frame

                if hit_end:
                    break
        finally:
            gen_thread.join(timeout=10.0)

        if gen_errors:
            raise gen_errors[0]
        if total_generated >= max_new_tokens:
            self.last_hit_max_new_tokens = True
            warnings.warn(
                f"TTS clause hit max_new_tokens ({max_new_tokens})",
                RuntimeWarning,
                stacklevel=2,
            )

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        """Synthesize clauses progressively, honoring barge-in cancellation."""
        clauses = split_clauses(text)
        if not clauses:
            return
        self.last_hit_max_new_tokens = False
        resolved_speaker = self.resolve_speaker(tgt_lang, speaker)

        with self._lock:
            self._ensure_loaded()
            last_idx = len(clauses) - 1
            for idx, clause in enumerate(clauses):
                if cancel_event is not None and cancel_event.is_set():
                    break
                yield from self._synthesize_clause_streaming(
                    clause,
                    speaker=resolved_speaker,
                    clause_index=idx,
                    is_last_clause=(idx == last_idx),
                    cancel_event=cancel_event,
                )
