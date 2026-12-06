"""Remote Google Colab Speech-to-Speech benchmark pipeline for VaaniSetu S2S.

Stages:
1. Stream audio samples from ``ai4bharat/IndicVoices`` (``streaming=True``).
2. Transcribe source speech & extract LID with ``bodhan-ai/indic-transcribe-core``.
3. Translate text via isolated JSON-RPC worker ``scripts/mt_worker.py``
   (``transformers==4.46.3`` + ``ai4bharat/indictrans2-indic-indic-1B``).
4. Synthesize target speech with ``bodhan-ai/indic-speak`` using verified voices.
5. Verify round-trip intelligibility via ASR-on-TTS and enforce 5 hard gates.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import gc
import importlib
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
import warnings
import wave
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Protocol

INDICVOICES_DATASET_ID = "ai4bharat/IndicVoices"
ASR_MODEL_ID = "bodhan-ai/indic-transcribe-core"
MT_MODEL_ID = "ai4bharat/indictrans2-indic-indic-1B"
TTS_MODEL_ID = "bodhan-ai/indic-speak"
DEFAULT_MT_VENV_PYTHON = Path("/opt/venvs/mt_it2/bin/python")

PLACEHOLDER_TOKENS = frozenset(
    {
        "",
        "hf_replace_with_your_read_token",
        "hf_your_full_suzr_token_here",
        "your_hf_token",
    }
)

WEAK_LID_LANGS = frozenset({"bho", "hi", "mai", "ur"})

# Verified 44-voice roster from bodhan-ai/indic-speak/voices.md (Female, Male).
SPEAKER_REGISTRY: dict[str, tuple[str, str]] = {
    "as": ("Prastuti", "Ankur"),
    "bn": ("Ishita", "Sourav"),
    "brx": ("Gwrbw", "Sansuma"),
    "doi": ("Preeti", "Sham"),
    "en": ("Kavya", "Amit"),
    "gu": ("Dhara", "Parth"),
    "hi": ("Kavya", "Amit"),
    "kn": ("Deepika", "Adarsh"),
    "ks": ("Zoon", "Ishfaq"),
    "kok": ("Anjali", "Sandeep"),
    "mai": ("Vaidehi", "Madhukar"),
    "ml": ("Lakshmi", "Kiran"),
    "mni": ("Thoibi", "Chaoba"),
    "mr": ("Anagha", "Chinmay"),
    "ne": ("Srijana", "Sagar"),
    "or": ("Itishree", "Akash"),
    "pa": ("Kaur", "Manpreet"),
    "sa": ("Bharati", "Aryaman"),
    "sat": ("Phulmani", "Sibu"),
    "sd": ("Moomal", "Rano"),
    "ta": ("Anitha", "Arun"),
    "te": ("Sravani", "Vamsi"),
    "ur": ("Saba", "Zaid"),
}

_VERIFIED_SPEAKER_BY_LOWER: dict[str, str] = {
    name.lower(): name for pair in SPEAKER_REGISTRY.values() for name in pair
}

SCRIPT_UNICODE_RANGES: dict[str, tuple[tuple[int, int], ...]] = {
    "Arab": ((0x0600, 0x06FF), (0x0750, 0x077F)),
    "Beng": ((0x0980, 0x09FF),),
    "Deva": ((0x0900, 0x097F),),
    "Gujr": ((0x0A80, 0x0AFF),),
    "Guru": ((0x0A00, 0x0A7F),),
    "Knda": ((0x0C80, 0x0CFF),),
    "Latn": ((0x0041, 0x005A), (0x0061, 0x007A)),
    "Mlym": ((0x0D00, 0x0D7F),),
    "Olck": ((0x1C50, 0x1C7F),),
    "Orya": ((0x0B00, 0x0B7F),),
    "Taml": ((0x0B80, 0x0BFF),),
    "Telu": ((0x0C00, 0x0C7F),),
}


@dataclass(frozen=True)
class LanguageSpec:
    """Canonical language mapping across IndicVoices, ASR, and IndicTrans2."""

    indicvoices_config: str
    asr_code: str
    flores_code: str


LANGUAGE_SPECS: tuple[LanguageSpec, ...] = (
    LanguageSpec("assamese", "as", "asm_Beng"),
    LanguageSpec("bengali", "bn", "ben_Beng"),
    LanguageSpec("bodo", "brx", "brx_Deva"),
    LanguageSpec("dogri", "doi", "doi_Deva"),
    LanguageSpec("english", "en", "eng_Latn"),
    LanguageSpec("gujarati", "gu", "guj_Gujr"),
    LanguageSpec("hindi", "hi", "hin_Deva"),
    LanguageSpec("kannada", "kn", "kan_Knda"),
    LanguageSpec("kashmiri", "ks", "kas_Arab"),
    LanguageSpec("konkani", "kok", "gom_Deva"),
    LanguageSpec("maithili", "mai", "mai_Deva"),
    LanguageSpec("malayalam", "ml", "mal_Mlym"),
    LanguageSpec("manipuri", "mni", "mni_Beng"),
    LanguageSpec("marathi", "mr", "mar_Deva"),
    LanguageSpec("nepali", "ne", "npi_Deva"),
    LanguageSpec("odia", "or", "ory_Orya"),
    LanguageSpec("punjabi", "pa", "pan_Guru"),
    LanguageSpec("sanskrit", "sa", "san_Deva"),
    LanguageSpec("santali", "sat", "sat_Olck"),
    LanguageSpec("sindhi", "sd", "snd_Arab"),
    LanguageSpec("tamil", "ta", "tam_Taml"),
    LanguageSpec("telugu", "te", "tel_Telu"),
    LanguageSpec("urdu", "ur", "urd_Arab"),
)

_LANGUAGE_INDEX: dict[str, LanguageSpec] = {}
for _spec in LANGUAGE_SPECS:
    _LANGUAGE_INDEX[_spec.indicvoices_config.lower()] = _spec
    _LANGUAGE_INDEX[_spec.asr_code.lower()] = _spec
    _LANGUAGE_INDEX[_spec.flores_code.lower()] = _spec
_LANGUAGE_INDEX["gom"] = _LANGUAGE_INDEX["konkani"]


def resolve_language(value: str) -> LanguageSpec:
    """Resolve an IndicVoices config, ISO code, or FLORES-200 tag to LanguageSpec."""
    key = value.strip().lower()
    spec = _LANGUAGE_INDEX.get(key)
    if spec is None:
        supported = ", ".join(item.indicvoices_config for item in LANGUAGE_SPECS)
        raise ValueError(f"Unsupported language {value!r}. Supported: {supported}")
    return spec


def resolve_speaker(tgt_lang: str, requested_speaker: str | None = None) -> str:
    """Resolve and validate a verified Bodhan Indic-Speak speaker name."""
    if requested_speaker and requested_speaker.strip().lower() != "auto":
        canonical = _VERIFIED_SPEAKER_BY_LOWER.get(requested_speaker.strip().lower())
        if canonical is None:
            raise ValueError(
                f"Unverified speaker {requested_speaker!r}. Must be 'auto' or one of the "
                "verified voices from bodhan-ai/indic-speak/voices.md."
            )
        return canonical

    spec = resolve_language(tgt_lang)
    pair = SPEAKER_REGISTRY.get(spec.asr_code)
    if pair is None:
        raise ValueError(f"No verified speaker mapped for target language {tgt_lang!r}")
    return pair[0]


def validate_target_script_gate(text: str, tgt_spec: LanguageSpec) -> tuple[bool, str]:
    """Reject empty, punctuation-only, or wrong-script translation outputs."""
    stripped = text.strip()
    non_punct = [
        ch
        for ch in stripped
        if not unicodedata.category(ch).startswith(("P", "Z", "S", "C"))
    ]
    if len(non_punct) < 3:
        return False, (
            f"Target-script gate failed: translation too short/punctuation-only ({stripped!r})"
        )

    script_tag = tgt_spec.flores_code.split("_", 1)[-1]
    ranges = SCRIPT_UNICODE_RANGES.get(script_tag)
    if not ranges:
        return True, ""

    alpha_chars = [ch for ch in stripped if ch.isalpha()]
    if not alpha_chars:
        return False, f"Target-script gate failed: no alphabetic chars in {stripped!r}"

    in_script = sum(
        1 for ch in alpha_chars if any(lo <= ord(ch) <= hi for lo, hi in ranges)
    )
    ratio = in_script / len(alpha_chars)
    if ratio < 0.5:
        return False, (
            f"Target-script gate failed for {tgt_spec.flores_code}: "
            f"script ratio {ratio:.2f} < 0.50 in {stripped!r}"
        )
    return True, ""


def validate_lid_gate(
    expected_asr_code: str,
    detected_lid: str | None,
    topk: Sequence[tuple[str, float]] | None = None,
    *,
    require_lid: bool = False,
    strict_all: bool = False,
) -> tuple[bool, str]:
    """Verify detected language matches expected benchmark language."""
    if detected_lid is None:
        if require_lid:
            return False, (
                f"LID gate failed: missing detected_lid for expected {expected_asr_code!r}"
            )
        return True, ""

    norm_expected = expected_asr_code.strip().lower()
    norm_detected = detected_lid.strip().lower()
    if norm_detected == norm_expected:
        return True, ""

    if (
        not strict_all
        and norm_expected in WEAK_LID_LANGS
        and norm_detected in WEAK_LID_LANGS
        and topk
    ):
        top3_langs = {lang.strip().lower() for lang, _ in list(topk)[:3]}
        if norm_expected in top3_langs:
            return True, ""

    return False, (
        f"LID gate failed: expected {norm_expected!r}, detected {norm_detected!r}"
    )


def validate_tts_gate(
    tts_duration_sec: float,
    input_duration_sec: float,
    hit_max_new_tokens: bool,
) -> tuple[bool, str]:
    """Reject truncated, silent, or runaway TTS generations."""
    if hit_max_new_tokens:
        return False, "TTS gate failed: hit max_new_tokens ceiling (runaway audio)"
    if tts_duration_sec < 0.4:
        return False, f"TTS gate failed: audio too short ({tts_duration_sec:.3f}s < 0.400s)"
    upper_bound = max(15.0, 3.0 * max(0.0, input_duration_sec))
    if tts_duration_sec > upper_bound:
        return False, (
            f"TTS gate failed: duration {tts_duration_sec:.2f}s exceeds cap {upper_bound:.2f}s"
        )
    return True, ""


def load_dotenv_file(env_path: Path | None) -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without external dependencies."""
    if env_path is None or not env_path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key:
            parsed[key] = val
    return parsed


def _default_colab_userdata_get(key: str) -> str | None:
    if importlib.util.find_spec("google.colab") is None:
        return None
    try:
        from google.colab import userdata  # type: ignore[import-not-found]

        return userdata.get(key)
    except (ImportError, KeyError, RuntimeError, ValueError):
        return None


def _is_valid_hf_token(token: str | None) -> bool:
    if not token:
        return False
    normalized = token.strip()
    return normalized.lower() not in PLACEHOLDER_TOKENS


def resolve_hf_token(
    explicit_token: str | None = None,
    env_path: Path | None = Path(".env"),
    userdata_getter: Callable[[str], str | None] | None = None,
) -> str:
    """Resolve HF_TOKEN from CLI arg, environment, .env file, or Colab Secrets."""
    candidates = [
        explicit_token,
        os.environ.get("HF_TOKEN"),
        load_dotenv_file(env_path).get("HF_TOKEN"),
    ]
    for candidate in candidates:
        if _is_valid_hf_token(candidate):
            return str(candidate).strip()

    getter = userdata_getter if userdata_getter is not None else _default_colab_userdata_get
    secret = getter("HF_TOKEN")
    if _is_valid_hf_token(secret):
        return str(secret).strip()

    raise RuntimeError(
        "Valid HF_TOKEN not found. Set HF_TOKEN in .env, environment variables, "
        "Google Colab Secrets, or --hf-token, and accept gated terms on Hugging Face for "
        f"{ASR_MODEL_ID}, {TTS_MODEL_ID}, {MT_MODEL_ID}, and {INDICVOICES_DATASET_ID}."
    )


def prepare_storage_paths(
    drive_root: Path,
    cache_dir: Path | None,
    mount_drive: bool,
) -> tuple[Path, Path]:
    """Ensure Drive mount when inside Colab and resolve persistent cache root."""
    if mount_drive:
        drive_mount_point = Path("/content/drive")
        mydrive_dir = drive_mount_point / "MyDrive"
        in_colab = importlib.util.find_spec("google.colab") is not None
        if in_colab and not mydrive_dir.exists():
            try:
                from google.colab import drive  # type: ignore[import-not-found]

                drive.mount(str(drive_mount_point), force_remount=False)
            except Exception as exc:
                raise RuntimeError(
                    "Failed to mount Google Drive inside Colab. If running via "
                    "`google-colab-cli`, run `colab drivemount` first or pass "
                    "--no-mount-drive with an explicit --cache-dir."
                ) from exc

    resolved_cache = cache_dir if cache_dir is not None else drive_root / "hf_cache"
    return drive_root, resolved_cache


def configure_hf_cache_env(cache_root: Path) -> dict[str, Path]:
    """Create HF/PyTorch cache directories and pin environment variables."""
    paths = {
        "hf_home": cache_root,
        "hub": cache_root / "hub",
        "datasets": cache_root / "datasets",
        "torch": cache_root / "torch",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)

    os.environ["HF_HOME"] = str(paths["hf_home"])
    os.environ["HF_HUB_CACHE"] = str(paths["hub"])
    os.environ["HF_DATASETS_CACHE"] = str(paths["datasets"])
    os.environ["TORCH_HOME"] = str(paths["torch"])
    return paths


def _to_mono_samples(data: Any) -> list[float]:
    if hasattr(data, "cpu"):
        data = data.cpu()
    if hasattr(data, "numpy"):
        data = data.numpy()
    if hasattr(data, "tolist"):
        data = data.tolist()

    if isinstance(data, (list, tuple)):
        if not data:
            return []
        if isinstance(data[0], (list, tuple)):
            channels = [list(map(float, ch)) for ch in data]
            num_frames = min(len(ch) for ch in channels)
            return [
                sum(ch[idx] for ch in channels) / len(channels) for idx in range(num_frames)
            ]
        return [float(x) for x in data]
    raise ValueError(f"Unsupported audio sample container: {type(data).__name__}")


def extract_audio_payload(payload: Any) -> tuple[list[float], int]:
    """Normalize Hugging Face datasets audio dicts or AudioDecoder objects."""
    if isinstance(payload, Mapping):
        if "array" in payload and "sampling_rate" in payload:
            return _to_mono_samples(payload["array"]), int(payload["sampling_rate"])
        raise ValueError(f"Unsupported audio payload keys: {sorted(payload.keys())}")

    if hasattr(payload, "get_all_samples"):
        decoded = payload.get_all_samples()
        return _to_mono_samples(decoded.data), int(decoded.sample_rate)

    raise ValueError(f"Unsupported audio payload type: {type(payload).__name__}")


def extract_sample_audio(sample: Mapping[str, Any]) -> tuple[list[float], int]:
    """Extract normalized audio samples from an IndicVoices row."""
    payload = sample.get("audio_filepath") or sample.get("audio")
    if payload is None:
        raise ValueError("Dataset sample missing audio_filepath/audio field")
    return extract_audio_payload(payload)


def extract_reference_text(sample: Mapping[str, Any]) -> str:
    """Extract reference transcript preferring normalized IndicVoices text."""
    for key in ("normalized", "text", "verbatim"):
        value = sample.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def resample_linear(samples: Sequence[float], src_sr: int, dst_sr: int) -> list[float]:
    """Lightweight linear resampler for fallback sample-rate alignment to 16 kHz."""
    if src_sr <= 0 or dst_sr <= 0:
        raise ValueError(f"Sample rates must be positive: src={src_sr}, dst={dst_sr}")
    if src_sr == dst_sr or len(samples) <= 1:
        return [float(x) for x in samples]

    out_len = max(1, round(len(samples) * dst_sr / src_sr))
    ratio = (len(samples) - 1) / max(1, out_len - 1)
    resampled: list[float] = []
    for idx in range(out_len):
        pos = idx * ratio
        lo = math.floor(pos)
        hi = min(lo + 1, len(samples) - 1)
        frac = pos - lo
        resampled.append(float(samples[lo]) * (1.0 - frac) + float(samples[hi]) * frac)
    return resampled


def write_wav_pcm16(out_path: Path, samples: Sequence[float], sample_rate: int = 16000) -> Path:
    """Write mono float samples clamped to [-1.0, 1.0] as a 16-bit PCM WAV file."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pcm_frames = bytearray()
    for sample in samples:
        clamped = max(-1.0, min(1.0, float(sample)))
        val = round(clamped * 32767.0)
        pcm_frames.extend(val.to_bytes(2, byteorder="little", signed=True))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(bytes(pcm_frames))
    return out_path


def _levenshtein(seq_a: Sequence[str], seq_b: Sequence[str]) -> int:
    if len(seq_a) < len(seq_b):
        return _levenshtein(seq_b, seq_a)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, token_a in enumerate(seq_a, start=1):
        curr = [i]
        for j, token_b in enumerate(seq_b, start=1):
            cost = 0 if token_a == token_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def compute_wer(reference: str, hypothesis: str) -> float:
    """Compute Word Error Rate using Levenshtein distance over whitespace tokens."""
    ref_tokens = reference.strip().split()
    hyp_tokens = hypothesis.strip().split()
    if not ref_tokens:
        return 0.0 if not hyp_tokens else 1.0
    return _levenshtein(ref_tokens, hyp_tokens) / len(ref_tokens)


def compute_cer(reference: str, hypothesis: str) -> float:
    """Compute Character Error Rate over stripped character sequences."""
    ref_chars = list(reference.strip())
    hyp_chars = list(hypothesis.strip())
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0
    return _levenshtein(ref_chars, hyp_chars) / len(ref_chars)


class ASRStage(Protocol):
    """Protocol for Automatic Speech Recognition stages."""

    def transcribe(self, wav_path: Path, lang: str) -> str:
        """Transcribe a mono 16 kHz WAV file into source-language text."""


class MTStage(Protocol):
    """Protocol for Machine Translation stages."""

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        """Translate text from src_flores to tgt_flores."""


class TTSStage(Protocol):
    """Protocol for Text-to-Speech synthesis stages."""

    sample_rate: int

    def synthesize(self, text: str, speaker: str) -> Sequence[float]:
        """Synthesize target-language speech waveform."""


def _release_stage(stage: Any) -> None:
    unload_fn = getattr(stage, "unload", None)
    if callable(unload_fn):
        unload_fn()
    gc.collect()
    if importlib.util.find_spec("torch") is not None:
        import torch  # noqa: PLC0415

        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def _load_isolated_module(module_alias: str, file_path: Path, repo_dir: Path) -> Any:
    """Load a snapshot python file under an isolated sys.modules alias."""
    spec = importlib.util.spec_from_file_location(module_alias, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module spec from {file_path}")
    module = importlib.util.module_from_spec(spec)
    added = False
    repo_str = str(repo_dir)
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)
        added = True
    try:
        sys.modules[module_alias] = module
        spec.loader.exec_module(module)
        return module
    finally:
        if added and repo_str in sys.path:
            sys.path.remove(repo_str)


class IndicTranscribeASRStage:
    """Bodhan AI Indic-Transcribe Core ASR + LID wrapper."""

    def __init__(
        self,
        model_id: str = ASR_MODEL_ID,
        device: str = "auto",
        models_dir: Path | None = None,
    ) -> None:
        self.model_id = model_id
        self.device = device
        self.models_dir = models_dir
        self._model: Any = None
        self._pipeline: Any = None
        self._recommended_langs: Sequence[str] | None = None
        self.last_detected_lid: str | None = None
        self.last_lid_prob: float = 0.0
        self.last_lid_topk: list[tuple[str, float]] = []

    def _ensure_loaded(self) -> None:
        if self._model is not None or self._pipeline is not None:
            return
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        if self.models_dir is not None:
            target_dir = self.models_dir / self.model_id.split("/", 1)[-1]
            if not (
                (target_dir / "indic_transcribe.py").is_file()
                and (target_dir / "model.safetensors").is_file()
            ):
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
        native_file = model_dir / "indic_transcribe.py"
        if native_file.is_file():
            mod = _load_isolated_module(
                "bodhan_indic_transcribe_mod", native_file, model_dir
            )
            self._model = mod.IndicTranscribe.from_pretrained(str(model_dir))
            self._recommended_langs = getattr(mod, "RECOMMENDED_LANGS", None)
            return

        import torch  # noqa: PLC0415
        from transformers import pipeline  # noqa: PLC0415

        use_cuda = (self.device == "cuda") or (
            self.device == "auto" and torch.cuda.is_available()
        )
        self._pipeline = pipeline(
            "automatic-speech-recognition",
            model=str(model_dir),
            trust_remote_code=True,
            device=0 if use_cuda else -1,
        )

    def warmup(self, work_dir: Path, lang: str = "hi") -> None:
        """Run one untimed warmup pass so model load never skews sample latencies."""
        self._ensure_loaded()
        warmup_wav = work_dir / "_asr_warmup.wav"
        try:
            write_wav_pcm16(warmup_wav, [0.0] * 16000, sample_rate=16000)
            _ = self.transcribe(warmup_wav, lang)
        finally:
            warmup_wav.unlink(missing_ok=True)
            self.last_detected_lid = None
            self.last_lid_prob = 0.0
            self.last_lid_topk = []

    def transcribe(self, wav_path: Path, lang: str) -> str:
        self._ensure_loaded()
        self.last_detected_lid = None
        self.last_lid_prob = 0.0
        self.last_lid_topk = []

        if self._model is not None:
            if hasattr(self._model, "transcribe"):
                result = self._model.transcribe(
                    str(wav_path),
                    lang=lang,
                    return_lid=True,
                    allowed_langs=self._recommended_langs,
                )
            else:
                result = self._model(str(wav_path), lang=lang)
            if isinstance(result, tuple) and len(result) == 2:
                text, lid_info = result
                if isinstance(lid_info, Mapping):
                    topk = lid_info.get("topk") or []
                    self.last_lid_topk = [
                        (str(code), float(prob)) for code, prob in topk
                    ]
                    if self.last_lid_topk:
                        self.last_detected_lid = self.last_lid_topk[0][0]
                        self.last_lid_prob = self.last_lid_topk[0][1]
                    elif lid_info.get("lang"):
                        self.last_detected_lid = str(lid_info["lang"])
                return str(text).strip()
            if isinstance(result, Mapping):
                return str(result.get("text", "")).strip()
            return str(result).strip()

        out = self._pipeline(str(wav_path))
        return str(out.get("text", "")).strip()

    def unload(self) -> None:
        self._model = None
        self._pipeline = None
        self._recommended_langs = None


def resolve_mt_python(explicit_python: Path | None = None) -> Path:
    """Resolve the isolated MT worker Python interpreter path."""
    if explicit_python is not None:
        return explicit_python
    if DEFAULT_MT_VENV_PYTHON.is_file():
        return DEFAULT_MT_VENV_PYTHON
    return Path(sys.executable)


class IsolatedMTStage:
    """Subprocess JSON-RPC MT stage isolating IndicTrans2 on transformers==4.46.3."""

    def __init__(
        self,
        mt_python: Path | None = None,
        worker_script: Path | None = None,
        device: str = "auto",
        models_dir: Path | None = None,
    ) -> None:
        self.mt_python = resolve_mt_python(mt_python)
        self.worker_script = worker_script or Path(__file__).with_name("mt_worker.py")
        self.device = device
        self.models_dir = models_dir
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
        ping_resp = self._rpc({"op": "ping"})
        if not ping_resp.get("ok"):
            raise RuntimeError(f"MT worker ping failed: {ping_resp}")

    def _rpc(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError("MT worker process is not running")
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()
        raw_line = self._proc.stdout.readline()
        if not raw_line:
            rc = self._proc.poll()
            raise RuntimeError(f"MT worker exited unexpectedly (returncode={rc})")
        resp = json.loads(raw_line)
        if not isinstance(resp, dict):
            raise RuntimeError(f"Invalid MT worker response: {resp!r}")
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "Unknown MT worker error"))
        return resp

    def warmup(self, src_flores: str = "hin_Deva", tgt_flores: str = "tam_Taml") -> None:
        """Preload IndicTrans2 checkpoint before timed translations."""
        self._ensure_started()
        self._rpc({"op": "warmup", "src_flores": src_flores, "tgt_flores": tgt_flores})

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        self._ensure_started()
        resp = self._rpc(
            {
                "op": "translate",
                "text": text,
                "src_flores": src_flores,
                "tgt_flores": tgt_flores,
            }
        )
        return str(resp.get("translated_text", "")).strip()

    def unload(self) -> None:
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
            proc.kill()
            proc.wait(timeout=5)
        finally:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    with contextlib.suppress(OSError):
                        stream.close()


class IndicSpeakTTSStage:
    """Bodhan AI Indic-Speak TTS wrapper with warning capture and symlink-safe loading."""

    sample_rate: int = 24000

    def __init__(
        self,
        model_id: str = TTS_MODEL_ID,
        device: str = "auto",
        models_dir: Path | None = None,
    ) -> None:
        self.model_id = model_id
        self.device = device
        self.models_dir = models_dir
        self._tts: Any = None
        self._pipeline: Any = None
        self.last_hit_max_new_tokens: bool = False

    def _ensure_loaded(self) -> None:
        if self._tts is not None or self._pipeline is not None:
            return
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        if self.models_dir is not None:
            target_dir = self.models_dir / self.model_id.split("/", 1)[-1]
            if not (
                (target_dir / "inference.py").is_file()
                and (target_dir / "model.safetensors").is_file()
            ):
                snapshot_download(
                    self.model_id,
                    local_dir=str(target_dir),
                    ignore_patterns=["*.png"],
                )
            model_dir = target_dir
        else:
            model_dir = Path(
                snapshot_download(self.model_id, ignore_patterns=["*.png"])
            )
        inference_file = model_dir / "inference.py"
        if inference_file.is_file():
            importlib.invalidate_caches()
            mod = _load_isolated_module(
                "bodhan_indic_speak_inference", inference_file, model_dir
            )
            model_dir_str = str(model_dir)
            added = model_dir_str not in sys.path
            if added:
                sys.path.insert(0, model_dir_str)
            try:
                self._tts = mod.TTS(model_dir_str)
            finally:
                if added and model_dir_str in sys.path:
                    sys.path.remove(model_dir_str)
            return

        import torch  # noqa: PLC0415
        from transformers import pipeline  # noqa: PLC0415

        use_cuda = (self.device == "cuda") or (
            self.device == "auto" and torch.cuda.is_available()
        )
        self._pipeline = pipeline(
            "text-to-speech",
            model=str(model_dir),
            trust_remote_code=True,
            device=0 if use_cuda else -1,
        )

    def warmup(self, speaker: str = "Anitha") -> None:
        """Warm up TTS LM, SNAC, and Vocos decoders before timed inference."""
        self._ensure_loaded()
        _ = self.synthesize("வணக்கம்", speaker=speaker)
        self.last_hit_max_new_tokens = False

    def synthesize(self, text: str, speaker: str) -> Sequence[float]:
        self._ensure_loaded()
        self.last_hit_max_new_tokens = False
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            if self._tts is not None:
                wav = self._tts(text, speaker=speaker)
                samples = _to_mono_samples(wav)
            else:
                out = self._pipeline(text)
                self.sample_rate = int(out.get("sampling_rate", 24000))
                samples = _to_mono_samples(out["audio"])

        self.last_hit_max_new_tokens = any(
            "max_new_tokens" in str(item.message) for item in caught
        )
        return samples

    def unload(self) -> None:
        self._tts = None
        self._pipeline = None


class DryRunASRStage:
    """Offline synthetic ASR + LID stage for --dry-run smoke testing."""

    def __init__(self) -> None:
        self.last_detected_lid: str | None = None
        self.last_lid_prob: float = 1.0
        self.last_lid_topk: list[tuple[str, float]] = []

    def warmup(self, work_dir: Path, lang: str = "hi") -> None:
        _ = (work_dir, lang)

    def transcribe(self, wav_path: Path, lang: str) -> str:
        if not wav_path.exists():
            raise FileNotFoundError(wav_path)
        self.last_detected_lid = lang
        self.last_lid_prob = 0.99
        self.last_lid_topk = [(lang, 0.99)]
        sample_phrases = {
            "hi": "नमस्ते दुनिया",
            "ta": "வணக்கம் உலகம்",
            "bn": "নমস্কার বিশ্ব",
            "te": "నమస్కారం ప్రపంచం",
            "mr": "नमस्कार जग",
        }
        return sample_phrases.get(lang, f"[{lang}] नमस्ते दुनिया")


class DryRunMTStage:
    """Offline synthetic MT stage producing script-valid target phrases."""

    def warmup(self, src_flores: str = "hin_Deva", tgt_flores: str = "tam_Taml") -> None:
        _ = (src_flores, tgt_flores)

    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (text, src_flores)
        target_phrases = {
            "tam_Taml": "வணக்கம் உலகம் இது சோதனை",
            "hin_Deva": "नमस्ते दुनिया यह परीक्षण है",
            "mar_Deva": "नमस्कार जग ही चाचणी आहे",
            "ben_Beng": "নমস্কার বিশ্ব এটি পরীক্ষা",
            "tel_Telu": "నమస్కారం ప్రపంచం ఇది పరీక్ష",
            "eng_Latn": "Hello world this is a test",
        }
        return target_phrases.get(tgt_flores, "नमस्ते दुनिया यह परीक्षण है")


class DryRunTTSStage:
    """Offline synthetic TTS stage producing valid-duration mono audio."""

    sample_rate: int = 24000
    last_hit_max_new_tokens: bool = False

    def warmup(self, speaker: str = "Anitha") -> None:
        _ = speaker

    def synthesize(self, text: str, speaker: str) -> Sequence[float]:
        _ = (text, speaker)
        self.last_hit_max_new_tokens = False
        return [0.05 * math.sin(2 * math.pi * 220 * i / self.sample_rate) for i in range(24000)]


def _dry_run_samples(cfg: BenchmarkConfig) -> Iterator[dict[str, Any]]:
    src_code = resolve_language(cfg.src_lang).asr_code
    phrases = {
        "hi": "नमस्ते दुनिया",
        "ta": "வணக்கம் உலகம்",
        "bn": "নমস্কার বিশ্ব",
        "te": "నమస్కారం ప్రపంచం",
        "mr": "नमस्कार जग",
    }
    text = phrases.get(src_code, "नमस्ते दुनिया")
    for idx in range(cfg.num_samples):
        yield {
            "speaker_id": f"dry_spk_{idx}",
            "audio_filepath": {"array": [0.0, 0.05, -0.05, 0.0] * 4000, "sampling_rate": 16000},
            "normalized": text,
            "duration": 1.0,
        }


def _hf_indicvoices_stream(cfg: BenchmarkConfig, token: str | None) -> Iterator[dict[str, Any]]:
    from datasets import load_dataset  # noqa: PLC0415

    src_spec = resolve_language(cfg.src_lang)
    dataset = load_dataset(
        INDICVOICES_DATASET_ID,
        src_spec.indicvoices_config,
        split=cfg.split,
        streaming=True,
        token=token,
    )
    return iter(dataset)


@dataclass
class BenchmarkConfig:
    """Execution parameters for the S2S benchmark run."""

    src_lang: str = "hindi"
    tgt_lang: str = "tamil"
    split: str = "valid"
    num_samples: int = 2
    drive_root: Path = Path("/content/drive/MyDrive/VaaniSetu_S2S")
    cache_dir: Path | None = None
    output_csv: Path = Path("benchmarks/benchmark_report.csv")
    speaker: str = "auto"
    hf_token: str | None = None
    mount_drive: bool = True
    sequential_unload: bool = True
    dry_run: bool = False
    device: str = "auto"
    temp_dir: Path | None = None
    mt_python: Path | None = None
    save_samples_dir: Path | None = None
    roundtrip_check: bool = False
    require_lid: bool = False
    strict_lid_all: bool = False


@dataclass
class BenchmarkResult:
    """Per-sample output and telemetry row written to benchmark_report.csv."""

    sample_index: int
    speaker_id: str
    src_lang: str
    tgt_lang: str
    tts_speaker: str
    reference_text: str
    asr_text: str
    detected_lid: str
    lid_prob: float
    translated_text: str
    roundtrip_asr_text: str
    roundtrip_lid: str
    asr_wer: float
    asr_cer: float
    input_duration_sec: float
    tts_duration_sec: float
    asr_ms: float
    mt_ms: float
    tts_ms: float
    total_ms: float
    status: str
    error: str


def _maybe_warmup(fn_owner: Any, method_name: str, *args: Any) -> None:
    fn = getattr(fn_owner, method_name, None)
    if callable(fn):
        fn(*args)


class S2SBenchmarkRunner:
    """Orchestrates streaming ASR -> MT -> TTS evaluation with 5 hard gates."""

    def __init__(
        self,
        config: BenchmarkConfig,
        asr_stage: ASRStage | None = None,
        mt_stage: MTStage | None = None,
        tts_stage: TTSStage | None = None,
        sample_provider: Callable[[BenchmarkConfig, str | None], Iterator[dict[str, Any]]]
        | None = None,
    ) -> None:
        self.config = config
        self.src_spec = resolve_language(config.src_lang)
        self.tgt_spec = resolve_language(config.tgt_lang)
        self.resolved_speaker = resolve_speaker(config.tgt_lang, config.speaker)

        if config.dry_run:
            self.asr_stage: ASRStage = asr_stage or DryRunASRStage()
            self.mt_stage: MTStage = mt_stage or DryRunMTStage()
            self.tts_stage: TTSStage = tts_stage or DryRunTTSStage()
            self.sample_provider = sample_provider or (
                lambda cfg, _token: _dry_run_samples(cfg)
            )
        else:
            models_dir = config.drive_root / "models" if not config.dry_run else None
            self.asr_stage = asr_stage or IndicTranscribeASRStage(
                device=config.device, models_dir=models_dir
            )
            self.mt_stage = mt_stage or IsolatedMTStage(
                mt_python=config.mt_python, device=config.device, models_dir=models_dir
            )
            self.tts_stage = tts_stage or IndicSpeakTTSStage(
                device=config.device, models_dir=models_dir
            )
            self.sample_provider = sample_provider or _hf_indicvoices_stream

    def _prepare_temp_wav(self, sample: Mapping[str, Any], wav_path: Path) -> float:
        audio_samples, sr = extract_sample_audio(sample)
        if sr != 16000:
            audio_samples = resample_linear(audio_samples, sr, 16000)
        write_wav_pcm16(wav_path, audio_samples, sample_rate=16000)
        raw_dur = sample.get("duration")
        if isinstance(raw_dur, (int, float)) and raw_dur > 0:
            return float(raw_dur)
        return len(audio_samples) / 16000.0

    def _init_row(self, idx: int, sample: Mapping[str, Any]) -> BenchmarkResult:
        return BenchmarkResult(
            sample_index=idx,
            speaker_id=str(sample.get("speaker_id", f"spk_{idx}")),
            src_lang=self.src_spec.indicvoices_config,
            tgt_lang=self.tgt_spec.indicvoices_config,
            tts_speaker=self.resolved_speaker,
            reference_text=extract_reference_text(sample),
            asr_text="",
            detected_lid="",
            lid_prob=0.0,
            translated_text="",
            roundtrip_asr_text="",
            roundtrip_lid="",
            asr_wer=1.0,
            asr_cer=1.0,
            input_duration_sec=0.0,
            tts_duration_sec=0.0,
            asr_ms=0.0,
            mt_ms=0.0,
            tts_ms=0.0,
            total_ms=0.0,
            status="ok",
            error="",
        )

    def _run_asr_step(
        self, row: BenchmarkResult, sample: Mapping[str, Any], wav_path: Path
    ) -> None:
        t0 = time.perf_counter()
        try:
            row.input_duration_sec = self._prepare_temp_wav(sample, wav_path)
            row.asr_text = self.asr_stage.transcribe(wav_path, self.src_spec.asr_code)
            row.asr_wer = compute_wer(row.reference_text, row.asr_text)
            row.asr_cer = compute_cer(row.reference_text, row.asr_text)

            detected = getattr(self.asr_stage, "last_detected_lid", None)
            topk = getattr(self.asr_stage, "last_lid_topk", None)
            row.detected_lid = str(detected or "")
            row.lid_prob = round(float(getattr(self.asr_stage, "last_lid_prob", 0.0)), 4)

            lid_ok, lid_err = validate_lid_gate(
                self.src_spec.asr_code,
                detected,
                topk=topk,
                require_lid=self.config.require_lid,
                strict_all=self.config.strict_lid_all,
            )
            if not lid_ok:
                row.status = "error"
                row.error = lid_err
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            row.status = "error"
            row.error = str(exc)
        finally:
            row.asr_ms = (time.perf_counter() - t0) * 1000.0
            wav_path.unlink(missing_ok=True)

    def _run_mt_step(self, row: BenchmarkResult) -> None:
        if row.status != "ok":
            return
        t0 = time.perf_counter()
        try:
            row.translated_text = self.mt_stage.translate(
                row.asr_text, self.src_spec.flores_code, self.tgt_spec.flores_code
            )
            script_ok, script_err = validate_target_script_gate(
                row.translated_text, self.tgt_spec
            )
            if not script_ok:
                row.status = "error"
                row.error = script_err
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            row.status = "error"
            row.error = str(exc)
        finally:
            row.mt_ms = (time.perf_counter() - t0) * 1000.0

    def _run_tts_step(
        self, row: BenchmarkResult, work_dir: Path
    ) -> Path | None:
        if row.status != "ok":
            row.total_ms = row.asr_ms + row.mt_ms + row.tts_ms
            return None
        t0 = time.perf_counter()
        saved_wav: Path | None = None
        try:
            wav = self.tts_stage.synthesize(
                row.translated_text, speaker=self.resolved_speaker
            )
            sr = max(1, int(getattr(self.tts_stage, "sample_rate", 24000)))
            row.tts_duration_sec = len(wav) / sr
            hit_max = bool(getattr(self.tts_stage, "last_hit_max_new_tokens", False))
            tts_ok, tts_err = validate_tts_gate(
                row.tts_duration_sec, row.input_duration_sec, hit_max
            )
            if not tts_ok:
                row.status = "error"
                row.error = tts_err
            elif self.config.save_samples_dir is not None or self.config.roundtrip_check:
                dest_dir = (
                    self.config.save_samples_dir
                    if self.config.save_samples_dir is not None
                    else work_dir
                )
                fname = (
                    f"{self.src_spec.asr_code}_to_{self.tgt_spec.asr_code}"
                    f"_{row.sample_index:02d}.wav"
                )
                saved_wav = dest_dir / fname
                write_wav_pcm16(saved_wav, list(map(float, wav)), sample_rate=sr)
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            row.status = "error"
            row.error = str(exc)
        finally:
            row.tts_ms = (time.perf_counter() - t0) * 1000.0
            row.total_ms = row.asr_ms + row.mt_ms + row.tts_ms
        return saved_wav

    def _run_roundtrip_step(
        self, row: BenchmarkResult, tts_wav: Path | None
    ) -> None:
        if row.status != "ok" or tts_wav is None or not tts_wav.exists():
            return
        try:
            row.roundtrip_asr_text = self.asr_stage.transcribe(
                tts_wav, self.tgt_spec.asr_code
            )
            row.roundtrip_lid = str(
                getattr(self.asr_stage, "last_detected_lid", "") or ""
            )
            rt_ok, rt_err = validate_target_script_gate(
                row.roundtrip_asr_text, self.tgt_spec
            )
            if not rt_ok:
                row.status = "error"
                row.error = f"Round-trip {rt_err}"
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            row.status = "error"
            row.error = f"Round-trip ASR error: {exc}"

    def _run_sequential(
        self, samples: list[dict[str, Any]], work_dir: Path
    ) -> list[BenchmarkResult]:
        results = [self._init_row(idx, sample) for idx, sample in enumerate(samples)]

        # Phase 1: Untimed ASR warmup + ASR/LID over streamed samples
        _maybe_warmup(self.asr_stage, "warmup", work_dir, self.src_spec.asr_code)
        for idx, (row, sample) in enumerate(zip(results, samples, strict=True)):
            self._run_asr_step(row, sample, work_dir / f"sample_{idx}.wav")
        _release_stage(self.asr_stage)

        # Phase 2: Untimed MT warmup + isolated MT + target-script Unicode gate
        _maybe_warmup(
            self.mt_stage, "warmup", self.src_spec.flores_code, self.tgt_spec.flores_code
        )
        for row in results:
            self._run_mt_step(row)
        _release_stage(self.mt_stage)

        # Phase 3: Untimed TTS warmup + TTS + runaway duration gate
        _maybe_warmup(self.tts_stage, "warmup", self.resolved_speaker)
        tts_wavs: list[Path | None] = [
            self._run_tts_step(row, work_dir) for row in results
        ]
        _release_stage(self.tts_stage)

        # Phase 4: Optional round-trip ASR-on-TTS intelligibility gate
        if self.config.roundtrip_check and any(
            row.status == "ok" and wav is not None
            for row, wav in zip(results, tts_wavs, strict=True)
        ):
            _maybe_warmup(self.asr_stage, "warmup", work_dir, self.tgt_spec.asr_code)
            for row, wav in zip(results, tts_wavs, strict=True):
                self._run_roundtrip_step(row, wav)
            _release_stage(self.asr_stage)

        return results

    def _run_pipelined(
        self, samples: list[dict[str, Any]], work_dir: Path
    ) -> list[BenchmarkResult]:
        results: list[BenchmarkResult] = []
        try:
            _maybe_warmup(self.asr_stage, "warmup", work_dir, self.src_spec.asr_code)
            _maybe_warmup(
                self.mt_stage,
                "warmup",
                self.src_spec.flores_code,
                self.tgt_spec.flores_code,
            )
            _maybe_warmup(self.tts_stage, "warmup", self.resolved_speaker)

            for idx, sample in enumerate(samples):
                row = self._init_row(idx, sample)
                self._run_asr_step(row, sample, work_dir / f"sample_{idx}.wav")
                self._run_mt_step(row)
                wav_out = self._run_tts_step(row, work_dir)
                if self.config.roundtrip_check:
                    self._run_roundtrip_step(row, wav_out)
                results.append(row)
        finally:
            _release_stage(self.asr_stage)
            _release_stage(self.mt_stage)
            _release_stage(self.tts_stage)
        return results

    def _write_csv(self, results: Sequence[BenchmarkResult]) -> None:
        write_benchmark_csv(self.config.output_csv, results)

    def run(self) -> list[BenchmarkResult]:
        """Stream samples, run ASR -> MT -> TTS stages, and write CSV report."""
        stream = self.sample_provider(self.config, self.config.hf_token)
        samples: list[dict[str, Any]] = []
        for sample in stream:
            samples.append(sample)
            if len(samples) >= self.config.num_samples:
                break

        temp_ctx = (
            None
            if self.config.temp_dir is not None
            else tempfile.TemporaryDirectory(prefix="vaanisetu_wav_")
        )
        work_dir = (
            self.config.temp_dir
            if self.config.temp_dir is not None
            else Path(temp_ctx.name)  # type: ignore[union-attr]
        )
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            if self.config.sequential_unload:
                results = self._run_sequential(samples, work_dir)
            else:
                results = self._run_pipelined(samples, work_dir)
        finally:
            if temp_ctx is not None:
                temp_ctx.cleanup()

        self._write_csv(results)
        return results


def write_benchmark_csv(out_path: Path, results: Sequence[BenchmarkResult]) -> None:
    """Persist benchmark results to CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    field_names = [f.name for f in fields(BenchmarkResult)]
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=field_names)
        writer.writeheader()
        for item in results:
            writer.writerow(asdict(item))


def parse_language_pairs(
    pairs_arg: str | None, src_lang: str, tgt_lang: str
) -> list[tuple[str, str]]:
    """Parse comma-separated src:tgt pairs or fall back to single --src-lang/--tgt-lang."""
    if not pairs_arg or not pairs_arg.strip():
        resolve_language(src_lang)
        resolve_language(tgt_lang)
        return [(src_lang, tgt_lang)]

    parsed: list[tuple[str, str]] = []
    for raw_pair in pairs_arg.split(","):
        token = raw_pair.strip()
        if not token:
            continue
        if ":" not in token:
            raise ValueError(f"Invalid --pairs entry {token!r}; expected src:tgt")
        src, tgt = (part.strip() for part in token.split(":", 1))
        resolve_language(src)
        resolve_language(tgt)
        parsed.append((src, tgt))
    if not parsed:
        raise ValueError("--pairs contained no valid language pairs")
    return parsed


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for the remote S2S benchmark runner."""
    parser = argparse.ArgumentParser(
        description="Run VaaniSetu S2S benchmark with Drive-backed HF caching."
    )
    parser.add_argument(
        "--src-lang",
        default=os.environ.get("VAANISETU_SRC_LANG")
        or os.environ.get("BHASHASETU_SRC_LANG", "hindi"),
    )
    parser.add_argument(
        "--tgt-lang",
        default=os.environ.get("VAANISETU_TGT_LANG")
        or os.environ.get("BHASHASETU_TGT_LANG", "tamil"),
    )
    parser.add_argument(
        "--pairs",
        default=None,
        help="Optional comma-separated src:tgt pairs (e.g. hi:ta,ta:hi,bn:mr,te:hi).",
    )
    parser.add_argument("--split", default="valid")
    parser.add_argument("--num-samples", type=int, default=2)
    parser.add_argument(
        "--drive-root",
        type=Path,
        default=Path(
            os.environ.get("VAANISETU_DRIVE_ROOT")
            or os.environ.get("BHASHASETU_DRIVE_ROOT", "/content/drive/MyDrive/VaaniSetu_S2S")
        ),
    )
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--output-csv", type=Path, default=Path("benchmarks/benchmark_report.csv"))
    parser.add_argument("--speaker", default="auto")
    parser.add_argument("--hf-token", default=None)
    parser.add_argument("--mt-python", type=Path, default=None)
    parser.add_argument("--save-samples-dir", type=Path, default=None)
    parser.add_argument("--no-mount-drive", action="store_true")
    parser.add_argument(
        "--keep-loaded",
        action="store_true",
        help="Keep ASR, MT, and TTS models loaded simultaneously (requires higher VRAM).",
    )
    parser.add_argument("--roundtrip-check", action="store_true")
    parser.add_argument("--require-lid", action="store_true")
    parser.add_argument("--strict-lid-all", action="store_true")
    parser.add_argument("--device", default="auto", choices=("auto", "cuda", "cpu"))
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run pipeline end-to-end with synthetic audio and stub stages (0 downloads).",
    )
    return parser


def run_benchmark_suite(
    pairs: Sequence[tuple[str, str]],
    base_config: BenchmarkConfig,
    asr_stage: ASRStage | None = None,
    mt_stage: MTStage | None = None,
    tts_stage: TTSStage | None = None,
    sample_provider: Callable[[BenchmarkConfig, str | None], Iterator[dict[str, Any]]]
    | None = None,
) -> list[BenchmarkResult]:
    """Run multi-pair S2S evaluation loading each model stage once across pairs."""
    if len(pairs) == 1:
        src, tgt = pairs[0]
        single_cfg = BenchmarkConfig(
            src_lang=src,
            tgt_lang=tgt,
            split=base_config.split,
            num_samples=base_config.num_samples,
            drive_root=base_config.drive_root,
            cache_dir=base_config.cache_dir,
            output_csv=base_config.output_csv,
            speaker=base_config.speaker,
            hf_token=base_config.hf_token,
            mount_drive=base_config.mount_drive,
            sequential_unload=base_config.sequential_unload,
            dry_run=base_config.dry_run,
            device=base_config.device,
            temp_dir=base_config.temp_dir,
            mt_python=base_config.mt_python,
            save_samples_dir=base_config.save_samples_dir,
            roundtrip_check=base_config.roundtrip_check,
            require_lid=base_config.require_lid,
            strict_lid_all=base_config.strict_lid_all,
        )
        return S2SBenchmarkRunner(
            single_cfg,
            asr_stage=asr_stage,
            mt_stage=mt_stage,
            tts_stage=tts_stage,
            sample_provider=sample_provider,
        ).run()

    if base_config.dry_run:
        active_asr: ASRStage = asr_stage or DryRunASRStage()
        active_mt: MTStage = mt_stage or DryRunMTStage()
        active_tts: TTSStage = tts_stage or DryRunTTSStage()
        provider = sample_provider or (lambda cfg, _tok: _dry_run_samples(cfg))
    else:
        models_dir = base_config.drive_root / "models"
        active_asr = asr_stage or IndicTranscribeASRStage(
            device=base_config.device, models_dir=models_dir
        )
        active_mt = mt_stage or IsolatedMTStage(
            mt_python=base_config.mt_python,
            device=base_config.device,
            models_dir=models_dir,
        )
        active_tts = tts_stage or IndicSpeakTTSStage(
            device=base_config.device, models_dir=models_dir
        )
        provider = sample_provider or _hf_indicvoices_stream

    pair_items: list[tuple[S2SBenchmarkRunner, list[dict[str, Any]], list[BenchmarkResult]]] = []
    for src, tgt in pairs:
        pair_cfg = BenchmarkConfig(
            src_lang=src,
            tgt_lang=tgt,
            split=base_config.split,
            num_samples=base_config.num_samples,
            drive_root=base_config.drive_root,
            cache_dir=base_config.cache_dir,
            output_csv=base_config.output_csv,
            speaker=base_config.speaker,
            hf_token=base_config.hf_token,
            mount_drive=base_config.mount_drive,
            sequential_unload=base_config.sequential_unload,
            dry_run=base_config.dry_run,
            device=base_config.device,
            temp_dir=base_config.temp_dir,
            mt_python=base_config.mt_python,
            save_samples_dir=base_config.save_samples_dir,
            roundtrip_check=base_config.roundtrip_check,
            require_lid=base_config.require_lid,
            strict_lid_all=base_config.strict_lid_all,
        )
        runner = S2SBenchmarkRunner(
            pair_cfg,
            asr_stage=active_asr,
            mt_stage=active_mt,
            tts_stage=active_tts,
            sample_provider=provider,
        )
        stream = provider(pair_cfg, pair_cfg.hf_token)
        samples: list[dict[str, Any]] = []
        for sample in stream:
            samples.append(sample)
            if len(samples) >= pair_cfg.num_samples:
                break
        rows = [runner._init_row(idx, s) for idx, s in enumerate(samples)]
        pair_items.append((runner, samples, rows))

    temp_ctx = (
        None
        if base_config.temp_dir is not None
        else tempfile.TemporaryDirectory(prefix="vaanisetu_wav_")
    )
    work_dir = (
        base_config.temp_dir
        if base_config.temp_dir is not None
        else Path(temp_ctx.name)  # type: ignore[union-attr]
    )
    work_dir.mkdir(parents=True, exist_ok=True)
    all_results: list[BenchmarkResult] = []
    try:
        # Phase 1: ASR across all pairs (single model load)
        if pair_items:
            _maybe_warmup(active_asr, "warmup", work_dir, pair_items[0][0].src_spec.asr_code)
        for runner, samples, rows in pair_items:
            for idx, (row, sample) in enumerate(zip(rows, samples, strict=True)):
                wav_path = work_dir / f"{runner.src_spec.asr_code}_{idx}.wav"
                runner._run_asr_step(row, sample, wav_path)
        _release_stage(active_asr)

        # Phase 2: MT across all pairs (single isolated worker load)
        if pair_items:
            _maybe_warmup(
                active_mt,
                "warmup",
                pair_items[0][0].src_spec.flores_code,
                pair_items[0][0].tgt_spec.flores_code,
            )
        for runner, _samples, rows in pair_items:
            for row in rows:
                runner._run_mt_step(row)
        _release_stage(active_mt)

        # Phase 3: TTS across all pairs (single model load)
        if pair_items:
            _maybe_warmup(active_tts, "warmup", pair_items[0][0].resolved_speaker)
        tts_wavs_by_pair: list[
            tuple[S2SBenchmarkRunner, list[BenchmarkResult], list[Path | None]]
        ] = []
        for runner, _samples, rows in pair_items:
            wavs = [runner._run_tts_step(row, work_dir) for row in rows]
            tts_wavs_by_pair.append((runner, rows, wavs))
        _release_stage(active_tts)

        # Phase 4: Optional round-trip ASR-on-TTS across all pairs (single ASR load)
        if base_config.roundtrip_check and any(
            row.status == "ok" and wav is not None
            for _runner, rows, wavs in tts_wavs_by_pair
            for row, wav in zip(rows, wavs, strict=True)
        ):
            _maybe_warmup(active_asr, "warmup", work_dir, pair_items[0][0].tgt_spec.asr_code)
            for runner, rows, wavs in tts_wavs_by_pair:
                for row, wav in zip(rows, wavs, strict=True):
                    runner._run_roundtrip_step(row, wav)
            _release_stage(active_asr)

        for _runner, rows, _wavs in tts_wavs_by_pair:
            all_results.extend(rows)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    write_benchmark_csv(base_config.output_csv, all_results)
    return all_results


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    args = build_arg_parser().parse_args(argv)
    if args.num_samples < 1:
        raise ValueError("--num-samples must be >= 1")

    pairs = parse_language_pairs(args.pairs, args.src_lang, args.tgt_lang)

    mount_drive = not args.no_mount_drive and not args.dry_run
    drive_root, cache_root = prepare_storage_paths(
        drive_root=args.drive_root,
        cache_dir=args.cache_dir,
        mount_drive=mount_drive,
    )
    # Keep symlink-using hub/datasets metadata caches off Drive FUSE; model checkpoints
    # are materialized cleanly without symlinks into <drive_root>/models/.
    use_local_hf_cache = (
        not args.dry_run
        and args.cache_dir is None
        and str(drive_root).startswith("/content/drive")
    )
    effective_hf_cache = Path("/content/hf_cache") if use_local_hf_cache else cache_root
    configure_hf_cache_env(effective_hf_cache)

    token: str | None = None
    if not args.dry_run:
        token = resolve_hf_token(explicit_token=args.hf_token)
        from huggingface_hub import login  # noqa: PLC0415

        login(token=token, add_to_git_credential=False)

    base_cfg = BenchmarkConfig(
        src_lang=pairs[0][0],
        tgt_lang=pairs[0][1],
        split=args.split,
        num_samples=args.num_samples,
        drive_root=drive_root,
        cache_dir=cache_root,
        output_csv=args.output_csv,
        speaker=args.speaker,
        hf_token=token,
        mount_drive=mount_drive,
        sequential_unload=not args.keep_loaded,
        dry_run=args.dry_run,
        device=args.device,
        mt_python=args.mt_python,
        save_samples_dir=args.save_samples_dir,
        roundtrip_check=args.roundtrip_check,
        require_lid=args.require_lid,
        strict_lid_all=args.strict_lid_all,
    )
    all_results = run_benchmark_suite(pairs, base_cfg)

    ok_rows = [r for r in all_results if r.status == "ok"]
    failed = len(all_results) - len(ok_rows)
    mean_wer = sum(r.asr_wer for r in ok_rows) / len(ok_rows) if ok_rows else 1.0
    print(
        f"Processed={len(all_results)} ok={len(ok_rows)} failed={failed} "
        f"mean_wer={mean_wer:.4f} output={args.output_csv}"
    )
    return 0 if all_results and failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
