"""Verify & benchmark Tier 1 Vocos INT8 ONNX and Tier 2 Oomni/mithi-v1-flash on CPU."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from backend.pipeline.interfaces import validate_model_license
from edge_export.verify_edge_asr import sha256_file
from scripts.run_s2s_benchmark import configure_hf_cache_env, resolve_hf_token, write_wav_pcm16

TIER1_TTS_INT8_REPO = "adidsh/indic-speak-int8-onnx"
TIER2_MITHI_REPO = "Oomni/mithi-v1-flash"

MITHI_TEST_PROMPTS: tuple[tuple[str, str, str], ...] = (
    ("hi", "charvi", "नमस्ते, आज मौसम बहुत सुहावना है।"),
    ("ta", "charvi", "வணக்கம், இன்று வானிலை மிகவும் நன்றாக உள்ளது."),
    ("te", "charvi", "నమస్కారం, ఈ రోజు వాతావరణం చాలా బాగుంది."),
    ("bn", "charvi", "নমস্কার, আজ আবহাওয়া খুব সুন্দর।"),
    ("mr", "charvi", "नमस्कार, आज हवामान खूप छान आहे."),
    ("en", "satvik", "Hello, how can I help you reach the nearest station today?"),
)


@dataclass(frozen=True)
class EdgeTTSBenchRow:
    """CPU synthesis benchmark result for one language or component."""

    tier: str
    repo_id: str
    lang: str
    voice: str
    sample_rate: int
    audio_sec: float
    cpu_infer_ms: float
    cpu_rtf: float
    wav_file: str
    status: str
    error: str = ""


def _load_mithi_module(mithi_dir: Path) -> Any:
    init_file = mithi_dir / "mithi_tts" / "__init__.py"
    spec = importlib.util.spec_from_file_location("oomni_mithi_tts_pkg", str(init_file))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load mithi_tts package at {mithi_dir}")
    dir_str = str(mithi_dir)
    if dir_str not in sys.path:
        sys.path.insert(0, dir_str)
    import mithi_tts  # type: ignore[import-not-found]

    return mithi_tts


def benchmark_mithi_cpu(
    *,
    models_root: Path,
    samples_dir: Path,
    token: str,
) -> list[EdgeTTSBenchRow]:
    """Benchmark Apache-2.0 Oomni/mithi-v1-flash on CPU across hi, ta, te, bn, mr, en."""
    validate_model_license("Apache-2.0", TIER2_MITHI_REPO)
    from huggingface_hub import snapshot_download  # noqa: PLC0415

    mithi_dir = models_root / "mithi-v1-flash"
    if not (mithi_dir / "decoder.safetensors").is_file():
        snapshot_download(
            TIER2_MITHI_REPO,
            local_dir=str(mithi_dir),
            ignore_patterns=["assets/*", "*.mp4"],
            token=token,
        )

    mithi_mod = _load_mithi_module(mithi_dir)
    tts = mithi_mod.Mithi(str(mithi_dir), device="cpu")
    sr = int(mithi_mod.SR)
    samples_dir.mkdir(parents=True, exist_ok=True)

    # Warmup call so PyTorch CPU threads stabilize before timing.
    _ = tts.synthesize("नमस्ते।", lang="hi", voice="charvi")

    rows: list[EdgeTTSBenchRow] = []
    for idx, (lang, voice, text) in enumerate(MITHI_TEST_PROMPTS):
        t0 = time.perf_counter()
        audio = np.asarray(tts.synthesize(text, lang=lang, voice=voice), dtype=np.float32)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        dur = len(audio) / float(sr)
        rtf = (elapsed_ms / 1000.0) / max(0.001, dur)
        wav_name = ""
        if idx < 3 and dur >= 0.4:
            wav_name = f"mithi_{lang}_{voice}.wav"
            write_wav_pcm16(samples_dir / wav_name, audio.tolist(), sample_rate=sr)
        ok = dur >= 0.4 and not np.isnan(audio).any()
        rows.append(
            EdgeTTSBenchRow(
                tier="MIDRANGE_EDGE",
                repo_id=TIER2_MITHI_REPO,
                lang=lang,
                voice=voice,
                sample_rate=sr,
                audio_sec=round(dur, 3),
                cpu_infer_ms=round(elapsed_ms, 2),
                cpu_rtf=round(rtf, 4),
                wav_file=wav_name,
                status="ok" if ok else "error",
                error="" if ok else f"Invalid synthesized Mithi audio dur={dur:.2f}s",
            )
        )
    return rows


def verify_indic_speak_vocos_int8_cpu(
    *,
    models_root: Path,
    token: str,
) -> dict[str, Any]:
    """Verify adidsh/indic-speak-int8-onnx SHA-256 manifest and benchmark Vocos INT8 ONNX on CPU."""
    validate_model_license("Indic Open Model License v1.0", TIER1_TTS_INT8_REPO)
    import onnxruntime as ort  # noqa: PLC0415
    from huggingface_hub import hf_hub_download  # noqa: PLC0415

    target_dir = models_root / "indic-speak-int8-onnx"
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = Path(
        hf_hub_download(
            TIER1_TTS_INT8_REPO,
            filename="metadata/manifest.json",
            local_dir=str(target_dir),
            token=token,
        )
    )
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    files_by_path = {entry["path"]: entry for entry in manifest.get("files", [])}

    vocos_rel = "onnx/vocos_backbone_int8.onnx"
    vocos_path = Path(
        hf_hub_download(
            TIER1_TTS_INT8_REPO,
            filename=vocos_rel,
            local_dir=str(target_dir),
            token=token,
        )
    )
    actual_sha = sha256_file(vocos_path)
    expected_sha = files_by_path.get(vocos_rel, {}).get("sha256", "")
    gguf_entry = files_by_path.get("gguf/indic-speak-q5_k_m.gguf", {})

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(
        str(vocos_path), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    in_name = sess.get_inputs()[0].name
    # Simulate 2.048 seconds of SNAC latent frames (24 frames -> 49152 samples -> 2.048s @ 24 kHz)
    dummy_zq = np.random.default_rng(42).normal(0.0, 0.5, size=(1, 768, 96)).astype(np.float32)
    _ = sess.run(None, {in_name: dummy_zq})  # warmup
    t0 = time.perf_counter()
    vocos_out = sess.run(None, {in_name: dummy_zq})
    vocos_ms = (time.perf_counter() - t0) * 1000.0
    sim_audio_sec = 2.048
    vocos_rtf = (vocos_ms / 1000.0) / sim_audio_sec

    return {
        "repo_id": TIER1_TTS_INT8_REPO,
        "vocos_int8_size_mb": round(vocos_path.stat().st_size / (1024 * 1024), 2),
        "vocos_sha256_verified": bool(expected_sha and actual_sha == expected_sha),
        "vocos_cpu_ms_for_2s": round(vocos_ms, 2),
        "vocos_cpu_rtf": round(vocos_rtf, 4),
        "vocos_output_shape": list(vocos_out[0].shape) if vocos_out else [],
        "gguf_q5_k_m_size_bytes": gguf_entry.get("size_bytes", 0),
        "gguf_q5_k_m_sha256": gguf_entry.get("sha256", ""),
        "llama_cpp_mobile_binding": {
            "backbone": "llama.cpp (Q5_K_M GGUF, ARM64 NEON / Metal)",
            "snac_quantizer": "hubertsiuzdak/snac_24khz codebooks [c0, c1, c2] -> z_q [1,768,L]",
            "vocoder": "onnxruntime vocos_backbone_int8.onnx -> 24 kHz PCM",
        },
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Phase 3 Edge TTS verification."""
    parser = argparse.ArgumentParser(description="Verify Tier 1 & Tier 2 Edge TTS on CPU.")
    parser.add_argument(
        "--drive-root", type=Path, default=Path("/content/drive/MyDrive/VaaniSetu_S2S")
    )
    parser.add_argument(
        "--report-json", type=Path, default=Path("/content/phase3_tts_bench.json")
    )
    parser.add_argument(
        "--samples-dir", type=Path, default=Path("/content/phase3_samples")
    )
    args = parser.parse_args(argv)

    configure_hf_cache_env(Path("/content/hf_cache"))
    token = resolve_hf_token()
    tts_root = args.drive_root / "edge_packs" / "tts"
    tts_root.mkdir(parents=True, exist_ok=True)

    mithi_rows = benchmark_mithi_cpu(
        models_root=tts_root, samples_dir=args.samples_dir, token=token
    )
    vocos_summary = verify_indic_speak_vocos_int8_cpu(models_root=tts_root, token=token)

    all_ok = (
        all(r.status == "ok" for r in mithi_rows)
        and bool(vocos_summary.get("vocos_sha256_verified"))
    )
    payload = {
        "mithi_cpu": [asdict(r) for r in mithi_rows],
        "indic_speak_tier1": vocos_summary,
        "all_passed": all_ok,
    }
    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    args.report_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
