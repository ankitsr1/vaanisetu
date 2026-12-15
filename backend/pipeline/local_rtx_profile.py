"""Local 8 GB RTX GPU hybrid profile & MIT/Apache-2.0 commercial-clean pipeline builder.

Designed so VaaniSetu runs smoothly on 8 GB VRAM laptops (peak VRAM <= 5.5 GB)
with zero large model weights saved inside the repository workspace.
"""

from __future__ import annotations

import logging
import os
import re
import tarfile
import threading
import time
import urllib.request
from collections import OrderedDict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, suppress
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.asr_lid import IndicTranscribeASR, LIDHysteresisConfig, LIDHysteresisTracker
from backend.pipeline.clause_chunker import split_clauses, split_streaming_clauses
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    BaseVAD,
    TTSChunk,
    VADSegment,
    validate_model_license,
)
from backend.pipeline.translator import CTranslate2MT
from backend.pipeline.tts_stream import DEFAULT_SAMPLE_RATE, floats_to_pcm16_bytes
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from scripts.mt_worker import select_mt_model_id

if TYPE_CHECKING:
    from backend.api.ws_stream import PipelineRuntime

LOCAL_RTX_8GB_MAX_VRAM_GB = 5.5
HF_EDGE_PACKS_BASE = "https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main"
INDIC_INDIC_CT2_MODEL_ID = "ai4bharat/indictrans2-indic-indic-dist-320M"
CT2_MODEL_ID_ALIASES: dict[str, str] = {
    "ai4bharat/indictrans2-indic-indic-1B": INDIC_INDIC_CT2_MODEL_ID,
}
SHERPA_INDICCONFORMER_REPO = "NiranjanYadavIN/indicconformer-sherpa-onnx"
MITHI_FLASH_REPO = "Oomni/mithi-v1-flash"
MITHI_SUPPORTED_LANGS: frozenset[str] = frozenset(
    {"bn", "en", "gu", "hi", "kn", "ml", "mr", "or", "pa", "ta", "te"}
)

_EN_COMMON_WORDS: frozenset[str] = frozenset(
    {
        "a", "about", "account", "address", "am", "an", "and", "appointment", "are", "at",
        "bank", "be", "been", "book", "booking", "bus", "but", "call", "can", "cancel",
        "card", "check", "come", "confirm", "could", "did", "do", "doctor", "does", "english",
        "evening", "find", "flight", "for", "from", "get", "give", "go", "good", "had", "has",
        "have", "he", "hello", "help", "her", "hi", "hindi", "his", "hospital", "how", "i",
        "in", "invoice", "is", "it", "know", "language", "make", "me", "medicine", "morning",
        "much", "my", "name", "need", "no", "not", "number", "of", "on", "one", "or", "order",
        "our", "payment", "please", "railway", "receipt", "report", "see", "send", "she",
        "should", "show", "sorry", "speak", "station", "status", "take", "tamil", "tell",
        "telugu", "thank", "thanks", "that", "the", "their", "these", "they", "this", "those",
        "ticket", "to", "today", "tomorrow", "train", "translate", "two", "very", "voice",
        "want", "was", "water", "we", "were", "what", "when", "where", "which", "who", "why",
        "will", "with", "would", "yes", "you", "your",
    }
)
_HI_CORE_WORDS: frozenset[str] = frozenset(
    {
        "है", "हैं", "हूँ", "हो", "था", "थी", "थे", "का", "की", "के", "को", "में", "से", "पर",
        "ने", "भी", "ही", "नहीं", "हाँ", "कृपया", "नमस्ते", "धन्यवाद", "मुझे", "मेरा", "मेरी",
        "मेरे", "आप", "आपका", "हम", "यह", "वह", "क्या", "कब", "कहाँ", "कैसे", "क्यों", "और",
        "लेकिन", "या", "करना", "करें", "बोलिए", "बताइए", "चाहिए", "मदद", "दें", "दीजिए",
    }
)
_DEVA_PHONETIC_EN_RE = re.compile(
    r"(?:कन्फर्म|कैंसल|टिकट|माई|रेलवे|बुकिंग|फ्लाइट|फ़्लाइट|हॉस्पिटल|डॉक्टर|प्लीज|प्लीज़|"
    r"थैंक|स्टेशन|नंबर|अकाउंट|पेमेंट|इनवॉइस|अपॉइंटमेंट|स्टेटस|हेलो|व्हाट|हाउ|वेयर|फ्रॉम)"
)


def select_dual_asr_hypothesis(
    hi_text: str,
    en_text: str,
    *,
    default_lang: str = "hi",
) -> tuple[str, str, float]:
    """Choose between Hindi (or default) and English CTC hypotheses cleanly."""
    hi_clean = hi_text.strip()
    en_clean = en_text.strip()
    if not hi_clean and en_clean:
        return "en", en_clean, 0.92
    if not en_clean:
        return default_lang, hi_clean, 0.95 if hi_clean else 0.0

    hi_tokens = {tok.strip("।,.?!:;\"'()[]") for tok in hi_clean.split() if tok.strip()}
    hi_core_hits = len(hi_tokens & _HI_CORE_WORDS)
    hi_phonetic_hits = len(_DEVA_PHONETIC_EN_RE.findall(hi_clean))

    en_words = re.findall(r"[A-Za-z]{1,}", en_clean.lower())
    en_common_hits = sum(1 for w in en_words if w in _EN_COMMON_WORDS)
    long_en = [w for w in en_words if len(w) >= 2]
    en_vowel_ratio = (
        sum(1 for w in long_en if re.search(r"[aeiouy]", w)) / len(long_en)
        if long_en
        else 0.0
    )

    en_score = (
        (en_common_hits * 2.2)
        + (hi_phonetic_hits * 1.5)
        + (0.8 if len(long_en) >= 3 and en_vowel_ratio >= 0.85 else 0.0)
        - (hi_core_hits * 2.5)
    )
    if (en_common_hits >= 2 and hi_core_hits == 0) or en_score >= 2.6:
        conf = min(0.98, 0.88 + (0.02 * en_common_hits))
        return "en", en_clean, round(conf, 4)

    conf = min(0.98, 0.92 + (0.015 * min(4, hi_core_hits))) if hi_clean else 0.0
    return default_lang, hi_clean, round(conf, 4)


class RuntimeProfile(StrEnum):
    """Execution hardware/cost profile for VaaniSetu backend."""

    CLOUD_L4 = "cloud_l4"
    LOCAL_RTX_8GB = "local_rtx_8gb"
    MOCK = "mock"


class LicenseMode(StrEnum):
    """IP/license enforcement policy for loaded model checkpoints."""

    OPEN = "open"
    COMMERCIAL_CLEAN = "commercial_clean"


def parse_runtime_profile(raw: str | None) -> RuntimeProfile:
    cleaned = (raw or RuntimeProfile.CLOUD_L4.value).strip().lower()
    for member in RuntimeProfile:
        if member.value == cleaned:
            return member
    raise ValueError(
        f"Unsupported VAANISETU_PROFILE {raw!r}; expected cloud_l4, local_rtx_8gb, or mock"
    )


def parse_license_mode(raw: str | None) -> LicenseMode:
    cleaned = (raw or LicenseMode.OPEN.value).strip().lower()
    for member in LicenseMode:
        if member.value == cleaned:
            return member
    raise ValueError(
        f"Unsupported VAANISETU_LICENSE_MODE {raw!r}; expected open or commercial_clean"
    )


def resolve_external_cache_dir(explicit: Path | str | None = None) -> Path:
    """Resolve external cache path outside the repository so local code stays < 500 MB."""
    if explicit is not None and str(explicit).strip():
        root = Path(explicit).expanduser()
    else:
        env_dir = os.environ.get("VAANISETU_CACHE_DIR", "").strip()
        if env_dir:
            root = Path(env_dir).expanduser()
        elif os.name == "nt":
            local_app = os.environ.get("LOCALAPPDATA", "").strip()
            base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
            root = base / "VaaniSetu" / "cache"
        else:
            root = Path.home() / ".cache" / "vaanisetu"
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_extract_tar(tar_path: Path, dest_dir: Path) -> Path:
    """Extract a .tar archive safely while blocking path traversal and symlinks (CWE-22)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise PermissionError(f"Blocked unsafe link entry in archive: {member.name!r}")
            member_path = Path(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise PermissionError(f"Blocked unsafe archive member path: {member.name!r}")
            target = (dest_resolved / member_path).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise PermissionError(f"Blocked archive escape path: {member.name!r}")
        tf.extractall(dest_resolved, filter="data")
    return dest_resolved


def ensure_ct2_pack(model_id: str, cache_dir: Path) -> Path:
    """Download & safely extract the MIT CTranslate2 INT8 archive into external cache_dir."""
    resolved_id = CT2_MODEL_ID_ALIASES.get(model_id, model_id)
    validate_model_license("MIT", resolved_id)
    slug = resolved_id.split("/", 1)[-1]
    ct2_root = cache_dir / "mt_ct2_int8"
    model_dir = ct2_root / slug
    if (model_dir / "model.bin").is_file():
        return ct2_root

    downloads_dir = cache_dir / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    tar_path = downloads_dir / f"{slug}.tar"
    if not tar_path.is_file():
        url = f"{HF_EDGE_PACKS_BASE}/mt_ct2_int8/{slug}.tar"
        req = urllib.request.Request(url, headers={"User-Agent": "VaaniSetu-VC-Demo/1.0"})
        tmp_path = tar_path.with_suffix(".tar.part")
        with urllib.request.urlopen(req, timeout=180) as resp, tmp_path.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        tmp_path.replace(tar_path)

    safe_extract_tar(tar_path, model_dir)
    if not (model_dir / "model.bin").is_file():
        nested = model_dir / slug
        if (nested / "model.bin").is_file():
            for child in nested.iterdir():
                child.replace(model_dir / child.name)
    return ct2_root


class AutoDownloadCTranslate2MT(CTranslate2MT):
    """CTranslate2 INT8 translator that lazily caches MIT CT2 packs outside the workspace."""

    def __init__(
        self,
        *,
        cache_dir: Path,
        device: str = "auto",
        compute_type: str = "int8_float16",
    ) -> None:
        self.cache_dir = cache_dir
        super().__init__(
            ct2_models_dir=cache_dir / "mt_ct2_int8",
            device=device,
            compute_type=compute_type,
        )

    def select_model_id(self, src_flores: str, tgt_flores: str) -> str:
        raw_id = select_mt_model_id(src_flores, tgt_flores)
        return CT2_MODEL_ID_ALIASES.get(raw_id, raw_id)

    def warmup(self, src_flores: str = "hin_Deva", tgt_flores: str = "tam_Taml") -> None:
        pairs = ((src_flores, tgt_flores), ("eng_Latn", "hin_Deva"), ("hin_Deva", "eng_Latn"))
        seen_ids: set[str] = set()
        for src_f, tgt_f in pairs:
            model_id = self.select_model_id(src_f, tgt_f)
            if model_id in seen_ids:
                continue
            seen_ids.add(model_id)
            ensure_ct2_pack(model_id, self.cache_dir)
            with self._lock:
                self._ensure_loaded(model_id)
        # Pre-compile CUDA CTranslate2 kernels across Indic-Indic and En-Indic before turn 1.
        for sample_text, s_f, t_f in (
            ("नमस्ते", "hin_Deva", "tam_Taml"),
            ("नमस्ते", "hin_Deva", "tel_Telu"),
            ("confirmed my railway ticket from Kanpur to Chennai", "eng_Latn", "hin_Deva"),
        ):
            with suppress(Exception):
                self.translate(sample_text, s_f, t_f, cache_bypass=True)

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
        model_id = self.select_model_id(src_flores, tgt_flores)
        ensure_ct2_pack(model_id, self.cache_dir)
        return super().translate(text, src_flores, tgt_flores, cache_bypass=cache_bypass)


class IndicConformerSherpaASR(BaseASR):
    """MIT-licensed sherpa-onnx IndicConformer INT8 ASR (~0.2 GB RAM, 0.17 CPU RTF)."""

    def __init__(
        self,
        *,
        cache_dir: Path,
        default_lang: str = "hi",
        num_threads: int = 2,
    ) -> None:
        validate_model_license("MIT", SHERPA_INDICCONFORMER_REPO)
        self.cache_dir = cache_dir
        self.default_lang = default_lang.strip().lower() or "hi"
        self.num_threads = num_threads
        self._lock = threading.Lock()
        self._lang_locks: dict[str, threading.Lock] = {}
        self._recognizers: dict[str, Any] = {}
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="vaani-asr")
        self._hysteresis = LIDHysteresisTracker(
            LIDHysteresisConfig(default_fallback_lang=self.default_lang)
        )

    def _lock_for(self, code: str) -> threading.Lock:
        with self._lock:
            lock = self._lang_locks.get(code)
            if lock is None:
                lock = threading.Lock()
                self._lang_locks[code] = lock
            return lock

    def _ensure_recognizer(self, lang: str) -> Any:
        code = (lang or self.default_lang).strip().lower()
        if code in self._recognizers:
            return self._recognizers[code]
        import sherpa_onnx  # type: ignore[import-not-found]
        from huggingface_hub import hf_hub_download  # noqa: PLC0415

        token = os.environ.get("HF_TOKEN") or None
        local_dir = self.cache_dir / "indicconformer-sherpa-onnx"
        local_dir.mkdir(parents=True, exist_ok=True)
        try:
            tokens_path = hf_hub_download(
                SHERPA_INDICCONFORMER_REPO,
                filename=f"{code}/tokens.txt",
                local_dir=str(local_dir),
                token=token,
            )
        except Exception:  # noqa: BLE001
            tokens_path = hf_hub_download(
                SHERPA_INDICCONFORMER_REPO,
                filename="tokens.txt",
                local_dir=str(local_dir),
                token=token,
            )
        model_path = hf_hub_download(
            SHERPA_INDICCONFORMER_REPO,
            filename=f"{code}/model.int8.onnx",
            local_dir=str(local_dir),
            token=token,
        )
        rec = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(model_path),
            tokens=str(tokens_path),
            num_threads=self.num_threads,
            decoding_method="greedy_search",
        )
        self._recognizers[code] = rec
        return rec

    def _ensure_loaded(self) -> None:
        with self._lock:
            self._ensure_recognizer(self.default_lang)
            if self.default_lang != "en":
                with suppress(Exception):
                    self._ensure_recognizer("en")

    def warmup(self) -> None:
        self._ensure_loaded()
        # Run a tiny silent probe on default + en recognizers to pre-allocate ONNX arenas.
        probe = [0.0] * 3200
        with suppress(Exception):
            self._decode_single_lang(self.default_lang, probe, 16_000)
        if self.default_lang != "en":
            with suppress(Exception):
                self._decode_single_lang("en", probe, 16_000)

    def reset_session(self) -> None:
        self._hysteresis.reset()

    def _decode_single_lang(
        self,
        lang_code: str,
        floats: list[float],
        sample_rate: int,
    ) -> str:
        with self._lock:
            rec = self._ensure_recognizer(lang_code)
        with self._lock_for(lang_code):
            stream = rec.create_stream()
            stream.accept_waveform(sample_rate, floats)
            rec.decode_stream(stream)
            return str(getattr(stream.result, "text", "")).strip()

    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        t0 = time.perf_counter()
        _ = voiced_duration_sec
        requested = (lang or "").strip().lower()
        floats = (
            np.frombuffer(pcm16_bytes, dtype="<i2").astype(np.float32) * np.float32(1.0 / 32768.0)
        ).tolist()

        if requested and requested != "auto":
            text = self._decode_single_lang(requested, floats, sample_rate)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return ASRResult(
                text=text,
                lang=requested,
                confidence=0.95 if text else 0.0,
                asr_ms=elapsed_ms,
            )

        if self.default_lang == "en":
            en_text = self._decode_single_lang("en", floats, sample_rate)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return ASRResult(
                text=en_text,
                lang="en",
                confidence=0.95 if en_text else 0.0,
                asr_ms=elapsed_ms,
            )

        fut_primary = self._executor.submit(
            self._decode_single_lang, self.default_lang, floats, sample_rate
        )
        fut_en = self._executor.submit(self._decode_single_lang, "en", floats, sample_rate)
        hi_text = fut_primary.result()
        try:
            en_text = fut_en.result()
        except Exception:  # noqa: BLE001
            en_text = ""

        chosen_lang, chosen_text, conf = select_dual_asr_hypothesis(
            hi_text,
            en_text,
            default_lang=self.default_lang,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ASRResult(
            text=chosen_text,
            lang=chosen_lang,
            confidence=conf,
            asr_ms=elapsed_ms,
        )


class MithiFlashStreamingTTS(BaseTTS):
    """Apache-2.0 Oomni/mithi-v1-flash 24 kHz TTS (197 MB, 11 major Indian languages)."""

    sample_rate = DEFAULT_SAMPLE_RATE

    def __init__(
        self,
        *,
        cache_dir: Path,
        device: str = "auto",
    ) -> None:
        validate_model_license("Apache-2.0", MITHI_FLASH_REPO)
        self.cache_dir = cache_dir
        self.device = device
        self._lock = threading.Lock()
        self._tts: Any = None
        self._cuda_stream: Any = None
        self._sr = DEFAULT_SAMPLE_RATE
        self._pcm_cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()

    def _ensure_loaded(self) -> Any:
        if self._tts is not None:
            return self._tts
        import sys  # noqa: PLC0415

        import torch  # noqa: PLC0415
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        mithi_dir = self.cache_dir / "mithi-v1-flash"
        if not (mithi_dir / "decoder.safetensors").is_file():
            token = os.environ.get("HF_TOKEN") or None
            snapshot_download(
                MITHI_FLASH_REPO,
                local_dir=str(mithi_dir),
                ignore_patterns=["assets/*", "*.mp4"],
                token=token,
            )
        dir_str = str(mithi_dir)
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
        import mithi_tts  # type: ignore[import-not-found]

        dev = self.device
        if dev == "auto":
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        self._tts = mithi_tts.Mithi(str(mithi_dir), device=dev)
        self._sr = int(getattr(mithi_tts, "SR", DEFAULT_SAMPLE_RATE))
        self._cuda_stream = torch.cuda.Stream() if dev == "cuda" else None
        # Pre-warm CUDA JIT graphs across hi/ta/te clauses to avoid cold turn-1 compile.
        stream_ctx = (
            torch.cuda.stream(self._cuda_stream)
            if self._cuda_stream is not None
            else nullcontext()
        )
        for warm_lang, warm_text in (
            ("hi", "नमस्ते"),
            ("hi", "कानपुर से चेन्नई के लिए"),
            ("ta", "வணக்கம்"),
            ("ta", "தயவுசெய்து உதவுங்கள்"),
            ("te", "నమస్తే"),
            ("te", "దయచేసి సహాయం చేయండి"),
            ("mr", "नमस्कार"),
            ("kn", "ನಮಸ್ಕಾರ"),
        ):
            try:
                with stream_ctx, torch.inference_mode():
                    _ = self._tts.synthesize(warm_text, lang=warm_lang, voice="charvi")
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).debug(
                    "Mithi TTS warmup skipped for lang=%s: %s", warm_lang, exc
                )
        return self._tts

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
        cache_bypass: bool = False,
    ) -> Iterator[TTSChunk]:
        code = tgt_lang.strip().lower()
        if code not in MITHI_SUPPORTED_LANGS:
            raise ValueError(
                f"Language {tgt_lang!r} is in Beta for TTS and not yet in Mithi v1 Flash; "
                f"supported languages: {sorted(MITHI_SUPPORTED_LANGS)}"
            )
        try:
            import torch  # noqa: PLC0415

            inference_ctx: Any = torch.inference_mode
        except ImportError:
            inference_ctx = nullcontext

        with self._lock:
            tts = self._ensure_loaded()
        voice = "satvik" if speaker.strip().lower() == "male" or code == "en" else "charvi"
        clauses = split_clauses(text, min_clause_chars=18)
        if len(clauses) == 1 and len(clauses[0]) > 110:
            clauses = split_streaming_clauses(
                text, first_max_chars=36, next_max_chars=84, first_max_words=8
            )
        if not clauses:
            clauses = [text]
        cuda_stream = getattr(self, "_cuda_stream", None)
        try:
            import torch as _torch  # noqa: PLC0415

            stream_ctx: Any = (
                _torch.cuda.stream(cuda_stream) if cuda_stream is not None else nullcontext()
            )
        except ImportError:
            stream_ctx = nullcontext()

        for c_idx, clause in enumerate(clauses):
            if cancel_event is not None and cancel_event.is_set():
                return
            cache_key = (code, voice, clause.strip())
            pcm16 = None if cache_bypass else self._pcm_cache.get(cache_key)
            if pcm16 is not None:
                self._pcm_cache.move_to_end(cache_key)
            else:
                with self._lock, stream_ctx, inference_ctx():
                    raw_audio = tts.synthesize(clause, lang=code, voice=voice)
                audio = (
                    raw_audio
                    if isinstance(raw_audio, np.ndarray) and raw_audio.dtype == np.float32
                    else np.asarray(raw_audio, dtype=np.float32)
                ).copy()
                # Smooth 8 ms boundary ramps prevent inter-clause clicks/pops cleanly.
                fade_len = min(int(self._sr * 0.008), audio.size // 4)
                if fade_len >= 4:
                    ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
                    audio[:fade_len] *= ramp
                    audio[-fade_len:] *= ramp[::-1]
                pcm16 = floats_to_pcm16_bytes(audio)
                if pcm16 and not cache_bypass and len(cache_key[2]) <= 96:
                    self._pcm_cache[cache_key] = pcm16
                    if len(self._pcm_cache) > 32:
                        self._pcm_cache.popitem(last=False)
            if pcm16:
                yield TTSChunk(
                    pcm16_bytes=pcm16,
                    sample_rate=self._sr,
                    clause_index=c_idx,
                    chunk_index=0,
                    is_final=(c_idx == len(clauses) - 1),
                )


class _PassThroughPunctuator(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _MockVAD(BaseVAD):
    def __init__(self) -> None:
        self._buf = bytearray()

    def process_frame(self, pcm16_bytes: bytes) -> list[VADSegment]:
        self._buf.extend(pcm16_bytes)
        if len(self._buf) >= 32_000:
            raw = bytes(self._buf)
            self._buf.clear()
            return [VADSegment(pcm16_bytes=raw, duration_sec=1.0, voiced_duration_sec=1.0)]
        return []

    def flush(self) -> VADSegment | None:
        if not self._buf:
            return None
        raw = bytes(self._buf)
        self._buf.clear()
        dur = max(0.2, len(raw) / 32_000.0)
        return VADSegment(pcm16_bytes=raw, duration_sec=dur, voiced_duration_sec=dur)

    def reset(self) -> None:
        self._buf.clear()


class _MockASR(BaseASR):
    def reset_session(self) -> None:
        return None

    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        return ASRResult(text="नमस्ते, कृपया OPD में मदद करें।", lang=lang or "hi", confidence=0.98)


class _MockMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        if tgt_flores.startswith("tam"):
            return "வணக்கம், தயவுசெய்து OPD-இல் உதவுங்கள்."
        return text


class _MockTTS(BaseTTS):
    sample_rate = DEFAULT_SAMPLE_RATE

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> Iterator[TTSChunk]:
        t = np.linspace(0.0, 0.35, int(self.sample_rate * 0.35), endpoint=False, dtype=np.float32)
        wave_arr = 0.12 * np.sin(2.0 * np.pi * 440.0 * t)
        yield TTSChunk(pcm16_bytes=floats_to_pcm16_bytes(wave_arr), is_final=True)


def build_mock_runtime() -> PipelineRuntime:
    """Zero-download deterministic runtime used for CI & local smoke tests."""
    from backend.api.ws_stream import PipelineRuntime  # noqa: PLC0415

    return PipelineRuntime(
        vad_factory=_MockVAD,
        asr=_MockASR(),
        punctuator=_PassThroughPunctuator(),
        mt=_MockMT(),
        tts=_MockTTS(),
    )


def _gpu_total_vram_gb() -> float:
    try:
        import torch  # noqa: PLC0415

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            return float(props.total_memory) / (1024.0**3)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("CUDA total VRAM lookup unavailable: %s", exc)
    return 0.0


def build_local_rtx_8gb_runtime(
    *,
    cache_dir: Path | str | None = None,
    license_mode: str = LicenseMode.OPEN.value,
    device: str = "auto",
    asr_backend: str | None = None,
    resolver: HometownResolver | None = None,
) -> PipelineRuntime:
    """Build hybrid 8 GB RTX runtime staying <= 5.5 GB peak VRAM and outside repo storage."""
    from backend.api.ws_stream import PipelineRuntime  # noqa: PLC0415

    _ = resolver
    parsed_license = parse_license_mode(license_mode)
    ext_cache = resolve_external_cache_dir(cache_dir)
    requested_asr = (asr_backend or os.environ.get("VAANISETU_LOCAL_ASR", "auto")).strip().lower()

    if parsed_license == LicenseMode.COMMERCIAL_CLEAN:
        if requested_asr == "indic_transcribe":
            raise PermissionError(
                "Indic-Transcribe-core (Indic Open Model License v1.0) is blocked in "
                "VAANISETU_LICENSE_MODE=commercial_clean; use sherpa (IndicConformer MIT)."
            )
        asr_stage: BaseASR = IndicConformerSherpaASR(cache_dir=ext_cache)
    else:
        use_sherpa = requested_asr == "sherpa" or (
            requested_asr == "auto" and _gpu_total_vram_gb() < 6.0 and device != "cuda"
        )
        if use_sherpa:
            asr_stage = IndicConformerSherpaASR(cache_dir=ext_cache)
        else:
            asr_stage = IndicTranscribeASR(
                device=device,
                models_dir=ext_cache / "hf_models" if (ext_cache / "hf_models").exists() else None,
            )

    mt_stage = AutoDownloadCTranslate2MT(
        cache_dir=ext_cache,
        device=device,
        compute_type="int8_float16",
    )
    tts_stage = MithiFlashStreamingTTS(cache_dir=ext_cache, device=device)
    return PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=True),
        asr=asr_stage,
        punctuator=_PassThroughPunctuator(),
        mt=mt_stage,
        tts=tts_stage,
    )
