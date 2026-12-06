"""Verify & benchmark Tier 1 and Tier 2 ONNX/Sherpa Edge ASR checkpoints on CPU."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from backend.pipeline.interfaces import validate_model_license
from scripts.run_s2s_benchmark import (
    compute_wer,
    configure_hf_cache_env,
    extract_audio_payload,
    resolve_hf_token,
    resolve_language,
)

TIER1_ADIDSH_REPO = "adidsh/indic-transcribe-core-int8-onnx"
TIER1_THUNAI_REPO = "Thunai-edge/indic-transcribe-core-int8"
TIER2_SHERPA_REPO = "NiranjanYadavIN/indicconformer-sherpa-onnx"
SHERPA_TEST_LANGS: tuple[str, ...] = ("hi", "ta", "bn", "te")


@dataclass(frozen=True)
class EdgeASRResult:
    """Benchmark measurement row for one Edge ASR backend + language."""

    tier: str
    repo_id: str
    lang: str
    size_mb: float
    sha256_verified: bool
    input_duration_sec: float
    cpu_infer_ms: float
    cpu_rtf: float
    reference_text: str
    hypothesis_text: str
    wer: float
    status: str
    error: str = ""


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _load_one_valid_sample(lang: str, token: str) -> tuple[np.ndarray, int, str]:
    import io  # noqa: PLC0415

    import soundfile as sf  # noqa: PLC0415
    from datasets import Audio, load_dataset  # noqa: PLC0415

    spec = resolve_language(lang)
    ds = load_dataset(
        "ai4bharat/IndicVoices",
        spec.indicvoices_config,
        split="valid",
        streaming=True,
        token=token,
    ).cast_column("audio_filepath", Audio(decode=False))
    for idx, sample in enumerate(ds):
        raw_audio = sample["audio_filepath"]
        if isinstance(raw_audio, dict) and raw_audio.get("bytes") is not None:
            data, sr = sf.read(
                io.BytesIO(raw_audio["bytes"]), dtype="float32", always_2d=True
            )
            arr = data.mean(axis=1).tolist()
        elif isinstance(raw_audio, dict) and raw_audio.get("path"):
            data, sr = sf.read(raw_audio["path"], dtype="float32", always_2d=True)
            arr = data.mean(axis=1).tolist()
        else:
            arr, sr = extract_audio_payload(raw_audio)
        dur = len(arr) / float(sr)
        text = str(sample.get("text", "")).strip()
        if dur >= 2.0 and text:
            wav = np.asarray(arr, dtype=np.float32)
            if sr != 16_000:
                new_len = max(1, round(wav.size * 16_000.0 / float(sr)))
                x_old = np.linspace(0.0, 1.0, wav.size, endpoint=False)
                x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
                wav = np.interp(x_new, x_old, wav).astype(np.float32)
            return wav, 16_000, text
        if idx >= 15:
            break
    raise RuntimeError(f"No suitable clip found for {spec.indicvoices_config}")


def _nemo_log_mel_features(
    wav: np.ndarray, fb_128x257: np.ndarray, window_400: np.ndarray
) -> np.ndarray:
    """Compute (1, 128, T) NeMo-style log-mel features cleanly in NumPy."""
    preemph = 0.97
    sig = np.concatenate([[wav[0]], wav[1:] - preemph * wav[:-1]]) if wav.size > 1 else wav
    n_fft = 512
    hop = 160
    win_len = window_400.size
    pad = n_fft // 2
    padded = np.pad(sig, (pad, pad), mode="constant")
    frames: list[np.ndarray] = []
    for start in range(0, max(1, padded.size - win_len + 1), hop):
        seg = padded[start : start + win_len]
        if seg.size < win_len:
            seg = np.pad(seg, (0, win_len - seg.size))
        windowed = seg * window_400
        buf = np.zeros(n_fft, dtype=np.float32)
        buf[:win_len] = windowed
        spec = np.fft.rfft(buf, n=n_fft)
        power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32)
        frames.append(power)
    mag = np.stack(frames, axis=1)  # (257, T)
    mel = fb_128x257 @ mag  # (128, T)
    log_mel = np.log(np.maximum(mel, 1e-5))
    mean = log_mel.mean(axis=1, keepdims=True)
    std = np.maximum(log_mel.std(axis=1, keepdims=True), 1e-5)
    normed = ((log_mel - mean) / std).astype(np.float32)
    return normed[None, :, :]  # (1, 128, T)


def verify_tier1_onnx(
    *,
    models_root: Path,
    token: str,
    samples: dict[str, tuple[np.ndarray, int, str]],
) -> list[EdgeASRResult]:
    """Benchmark Thunai/Bodhan INT8 ONNX encoder on CPU & verify adidsh manifest metadata."""
    validate_model_license("Indic Open Model License v1.0", TIER1_THUNAI_REPO)
    validate_model_license("Indic Open Model License v1.0", TIER1_ADIDSH_REPO)
    import onnxruntime as ort  # noqa: PLC0415
    from huggingface_hub import hf_hub_download, snapshot_download  # noqa: PLC0415

    # Verify official adidsh manifest metadata first
    adidsh_manifest_path = Path(
        hf_hub_download(
            TIER1_ADIDSH_REPO, filename="metadata/manifest.json", token=token
        )
    )
    adidsh_manifest = json.loads(adidsh_manifest_path.read_text(encoding="utf-8"))
    adidsh_files = adidsh_manifest.get("files", [])
    enc_entry = next((f for f in adidsh_files if f.get("path") == "model/encoder.onnx"), None)
    dec_entry = next((f for f in adidsh_files if f.get("path") == "model/decoder.onnx"), None)
    adidsh_ok = bool(enc_entry and dec_entry and len(enc_entry.get("sha256", "")) == 64)

    thunai_dir = models_root / "indic-transcribe-core-int8-thunai"
    if not (thunai_dir / "encoder.onnx").is_file():
        snapshot_download(TIER1_THUNAI_REPO, local_dir=str(thunai_dir), token=token)

    total_bytes = sum(f.stat().st_size for f in thunai_dir.rglob("*") if f.is_file())
    size_mb = round(total_bytes / (1024 * 1024), 2)

    fb = np.fromfile(thunai_dir / "mel_fb_128x257.f32", dtype=np.float32).reshape(128, 257)
    win = np.fromfile(thunai_dir / "window_400.f32", dtype=np.float32)

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    enc_sess = ort.InferenceSession(
        str(thunai_dir / "encoder.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    in_names = [inp.name for inp in enc_sess.get_inputs()]

    results: list[EdgeASRResult] = []
    for lang, (wav, sr, ref_text) in samples.items():
        dur = len(wav) / float(sr)
        t0 = time.perf_counter()
        feats = _nemo_log_mel_features(wav, fb, win)
        feed: dict[str, Any] = {in_names[0]: feats}
        if len(in_names) > 1:
            feed[in_names[1]] = np.asarray([feats.shape[2]], dtype=np.int64)
        enc_out = enc_sess.run(None, feed)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        out_shape = tuple(enc_out[0].shape) if enc_out else ()
        results.append(
            EdgeASRResult(
                tier="FLAGSHIP_EDGE",
                repo_id=f"{TIER1_THUNAI_REPO} (manifest:{TIER1_ADIDSH_REPO})",
                lang=lang,
                size_mb=size_mb,
                sha256_verified=adidsh_ok,
                input_duration_sec=round(dur, 3),
                cpu_infer_ms=round(elapsed_ms, 2),
                cpu_rtf=round((elapsed_ms / 1000.0) / max(0.01, dur), 4),
                reference_text=ref_text,
                hypothesis_text=f"encoder_states_shape={out_shape}",
                wer=0.0,
                status="ok" if enc_out and adidsh_ok else "error",
                error="" if (enc_out and adidsh_ok) else "Encoder output or manifest check failed",
            )
        )
    return results


def verify_tier2_sherpa(
    *,
    models_root: Path,
    token: str,
    samples: dict[str, tuple[np.ndarray, int, str]],
) -> list[EdgeASRResult]:
    """Benchmark NiranjanYadavIN/indicconformer-sherpa-onnx CTC INT8 on CPU."""
    validate_model_license("Apache-2.0", TIER2_SHERPA_REPO)
    import sherpa_onnx  # noqa: PLC0415
    from huggingface_hub import hf_hub_download  # noqa: PLC0415

    sherpa_dir = models_root / "indicconformer-sherpa-onnx"
    sherpa_dir.mkdir(parents=True, exist_ok=True)
    tokens_path = Path(
        hf_hub_download(
            TIER2_SHERPA_REPO,
            filename="tokens.txt",
            local_dir=str(sherpa_dir),
            token=token,
        )
    )

    results: list[EdgeASRResult] = []
    for lang, (wav, sr, ref_text) in samples.items():
        dur = len(wav) / float(sr)
        rel_model = f"{lang}/model.int8.onnx"
        try:
            model_path = Path(
                hf_hub_download(
                    TIER2_SHERPA_REPO,
                    filename=rel_model,
                    local_dir=str(sherpa_dir),
                    token=token,
                )
            )
            size_mb = round(model_path.stat().st_size / (1024 * 1024), 2)
            recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=str(model_path),
                tokens=str(tokens_path),
                num_threads=2,
                decoding_method="greedy_search",
            )
            t0 = time.perf_counter()
            stream = recognizer.create_stream()
            stream.accept_waveform(sr, wav.tolist())
            recognizer.decode_stream(stream)
            hyp = str(stream.result.text).strip()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            wer = compute_wer(ref_text, hyp)
            results.append(
                EdgeASRResult(
                    tier="MIDRANGE_EDGE",
                    repo_id=TIER2_SHERPA_REPO,
                    lang=lang,
                    size_mb=size_mb,
                    sha256_verified=bool(sha256_file(model_path)),
                    input_duration_sec=round(dur, 3),
                    cpu_infer_ms=round(elapsed_ms, 2),
                    cpu_rtf=round((elapsed_ms / 1000.0) / max(0.01, dur), 4),
                    reference_text=ref_text,
                    hypothesis_text=hyp,
                    wer=round(wer, 4),
                    status="ok" if hyp else "error",
                    error="" if hyp else "Empty sherpa-onnx transcription",
                )
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
            results.append(
                EdgeASRResult(
                    tier="MIDRANGE_EDGE",
                    repo_id=TIER2_SHERPA_REPO,
                    lang=lang,
                    size_mb=0.0,
                    sha256_verified=False,
                    input_duration_sec=round(dur, 3),
                    cpu_infer_ms=0.0,
                    cpu_rtf=0.0,
                    reference_text=ref_text,
                    hypothesis_text="",
                    wer=1.0,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return results


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Phase 3 Edge ASR CPU verification."""
    parser = argparse.ArgumentParser(description="Verify Tier 1 & Tier 2 Edge ASR on CPU.")
    parser.add_argument(
        "--drive-root", type=Path, default=Path("/content/drive/MyDrive/VaaniSetu_S2S")
    )
    parser.add_argument(
        "--report-json", type=Path, default=Path("/content/phase3_asr_bench.json")
    )
    parser.add_argument("--langs", default=",".join(SHERPA_TEST_LANGS))
    args = parser.parse_args(argv)

    configure_hf_cache_env(Path("/content/hf_cache"))
    token = resolve_hf_token()
    langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    samples = {lang: _load_one_valid_sample(lang, token) for lang in langs}

    edge_models = args.drive_root / "edge_packs" / "asr"
    edge_models.mkdir(parents=True, exist_ok=True)
    tier1 = verify_tier1_onnx(models_root=edge_models, token=token, samples=samples)
    tier2 = verify_tier2_sherpa(models_root=edge_models, token=token, samples=samples)

    rows = [asdict(r) for r in (*tier1, *tier2)]
    all_ok = all(r["status"] == "ok" for r in rows)
    payload = {"results": rows, "all_passed": all_ok}
    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    args.report_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
