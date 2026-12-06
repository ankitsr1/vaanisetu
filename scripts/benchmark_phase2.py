"""Phase 2 Colab GPU benchmark: TTS speed/streaming + Live WebSocket E2E suite."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import socket
import struct
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from backend.api.ws_stream import PipelineRuntime, create_app
from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.asr_lid import IndicTranscribeASR
from backend.pipeline.punctuator import CadencePunctuator
from backend.pipeline.translator import IsolatedIndicTrans2MT
from backend.pipeline.tts_stream import IndicSpeakStreamingTTS
from backend.pipeline.vad_endpointing import SileroVADEndpointing, VADConfig
from scripts.run_s2s_benchmark import (
    compute_cer,
    configure_hf_cache_env,
    extract_audio_payload,
    resolve_hf_token,
    resolve_language,
    validate_lid_gate,
    validate_target_script_gate,
    validate_tts_gate,
    write_wav_pcm16,
)


@dataclass
class Phase2WSRow:
    """Single pair result from the live WebSocket E2E test."""

    pair: str
    hometown_query: str
    src_lang: str
    tgt_lang: str
    tts_speaker: str
    asr_text: str
    detected_lid: str
    lid_confidence: float
    translated_text: str
    roundtrip_asr_text: str
    roundtrip_lid: str
    roundtrip_cer: float
    input_duration_sec: float
    tts_duration_sec: float
    asr_ms: float
    mt_ms: float
    ttfa_ms: float
    tts_ms: float
    rtf: float
    wav_chunks: int
    sample_wav_file: str
    status: str
    error: str


def _resample_to_16k_pcm16(samples: list[float], orig_sr: int) -> tuple[bytes, float]:
    arr = np.asarray(samples, dtype=np.float32)
    if orig_sr != 16_000 and arr.size > 0:
        new_len = max(1, round(arr.size * 16_000.0 / float(orig_sr)))
        x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)
    duration_sec = len(arr) / 16_000.0
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    return pcm, duration_sec


def _load_real_clip(
    src_lang: str, token: str, runtime_tts: IndicSpeakStreamingTTS | None = None
) -> tuple[bytes, float]:
    """Fetch one genuine speech sample (IndicVoices for Indic; LibriSpeech dummy for English)."""
    from datasets import load_dataset  # noqa: PLC0415

    if src_lang == "en":
        ds = load_dataset(
            "hf-internal-testing/librispeech_asr_dummy",
            "clean",
            split="validation",
            token=token,
        )
        for sample in ds:
            arr, sr = extract_audio_payload(sample["audio"])
            dur = len(arr) / float(sr)
            if 2.0 <= dur <= 12.0:
                return _resample_to_16k_pcm16(arr, sr)
        arr, sr = extract_audio_payload(ds[0]["audio"])
        return _resample_to_16k_pcm16(arr, sr)

    spec = resolve_language(src_lang)
    ds = load_dataset(
        "ai4bharat/IndicVoices",
        spec.indicvoices_config,
        split="valid",
        streaming=True,
        token=token,
    )
    fallback_arr: list[float] | None = None
    fallback_sr = 16_000
    for idx, sample in enumerate(ds):
        arr, sr = extract_audio_payload(sample["audio_filepath"])
        dur = len(arr) / float(sr)
        if fallback_arr is None:
            fallback_arr, fallback_sr = arr, sr
        if dur >= 2.2:
            return _resample_to_16k_pcm16(arr, sr)
        if idx >= 15:
            break
    if fallback_arr is None:
        raise RuntimeError(f"No samples returned for IndicVoices/{spec.indicvoices_config}")
    return _resample_to_16k_pcm16(fallback_arr, fallback_sr)


def run_tts_speed_benchmark(
    models_dir: Path, device: str = "auto"
) -> dict[str, Any]:
    """Compare Phase 1 unstreamed BF16 baseline vs Phase 2 dtype-optimized + streaming TTS."""
    import torch  # noqa: PLC0415

    probe_text = (
        "होज़ंगाबाद जिले के लिए स्थानीय कला रूप या शिल्प अनोखे हैं, "
        "और इनकी कारीगरी पूरे देश में प्रसिद्ध है।"
    )
    tts_dir = models_dir / "indic-speak"
    results: dict[str, Any] = {
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "compute_capability": (
            list(torch.cuda.get_device_capability(0)) if torch.cuda.is_available() else [0, 0]
        ),
    }

    # Mode 1: Optimized dtype unstreamed vs streamed using IndicSpeakStreamingTTS
    stream_tts = IndicSpeakStreamingTTS(
        device=device, models_dir=models_dir, token_streaming=True
    )
    stream_tts.warmup(speaker="Kavya")
    t0 = time.perf_counter()
    ttfa_ms = 0.0
    total_bytes = 0
    chunk_count = 0
    for chunk in stream_tts.synthesize_stream(probe_text, tgt_lang="hi", speaker="Kavya"):
        if chunk_count == 0:
            ttfa_ms = (time.perf_counter() - t0) * 1000.0
        total_bytes += len(chunk.pcm16_bytes)
        chunk_count += 1
    tts_total_ms = (time.perf_counter() - t0) * 1000.0
    audio_sec = (total_bytes / 2) / 24_000.0
    results["optimized_dtype"] = stream_tts.loaded_dtype_name
    results["streaming_ttfa_ms"] = round(ttfa_ms, 2)
    results["streaming_total_ms"] = round(tts_total_ms, 2)
    results["streaming_audio_sec"] = round(audio_sec, 3)
    results["streaming_rtf"] = round((tts_total_ms / 1000.0) / max(0.001, audio_sec), 4)
    results["streaming_chunks"] = chunk_count

    # Unstreamed on same optimized dtype
    stream_tts.token_streaming = False
    t1 = time.perf_counter()
    unstreamed_bytes = sum(
        len(c.pcm16_bytes)
        for c in stream_tts.synthesize_stream(probe_text, tgt_lang="hi", speaker="Kavya")
    )
    unstreamed_ms = (time.perf_counter() - t1) * 1000.0
    unstreamed_sec = (unstreamed_bytes / 2) / 24_000.0
    results["unstreamed_opt_ms"] = round(unstreamed_ms, 2)
    results["unstreamed_opt_audio_sec"] = round(unstreamed_sec, 3)
    results["unstreamed_opt_rtf"] = round(
        (unstreamed_ms / 1000.0) / max(0.001, unstreamed_sec), 4
    )

    # Phase 1 BF16 comparison if currently on T4 (SM < 8.0) and unstreamed checkpoint available
    if torch.cuda.is_available() and results["compute_capability"][0] < 8:
        stream_tts._tts.lm = stream_tts._tts.lm.to(dtype=torch.bfloat16)
        _ = stream_tts._tts("नमस्ते", speaker="Kavya")
        t2 = time.perf_counter()
        bf16_wav = stream_tts._tts(probe_text, speaker="Kavya")
        bf16_ms = (time.perf_counter() - t2) * 1000.0
        bf16_sec = len(bf16_wav) / 24_000.0
        results["baseline_bf16_ms"] = round(bf16_ms, 2)
        results["baseline_bf16_audio_sec"] = round(bf16_sec, 3)
        results["baseline_bf16_rtf"] = round((bf16_ms / 1000.0) / max(0.001, bf16_sec), 4)
        stream_tts._tts.lm = stream_tts._tts.lm.to(dtype=torch.float16)

    # Free TTS if needed by releasing explicitly before WebSocket test loads all stages
    del stream_tts
    if tts_dir.exists() and torch.cuda.is_available():
        torch.cuda.empty_cache()
    return results


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _run_single_ws_pair(
    ws_base: str,
    *,
    pair: str,
    hometown_query: str,
    src_lang: str,
    tgt_lang: str,
    pcm16_in: bytes,
    in_dur_sec: float,
    asr_stage: IndicTranscribeASR,
    samples_dir: Path,
) -> Phase2WSRow:
    import websockets  # noqa: PLC0415

    uri = f"{ws_base}/v1/s2s/stream?hometown={hometown_query}"
    lid_event: dict[str, Any] = {}
    asr_event: dict[str, Any] = {}
    mt_event: dict[str, Any] = {}
    metrics_event: dict[str, Any] = {}
    err_event: dict[str, Any] = {}
    audio_chunks: list[bytes] = []

    async with websockets.connect(uri, max_size=16 * 1024 * 1024) as ws:
        ready = json.loads(await ws.recv())
        speaker = str(ready.get("speaker", "auto"))

        # Stream in 64 ms binary PCM16 frames (2048 bytes) just like browser mic capture.
        frame_size = 2048
        for offset in range(0, len(pcm16_in), frame_size):
            await ws.send(pcm16_in[offset : offset + frame_size])
            await asyncio.sleep(0.001)
        await ws.send(json.dumps({"type": "flush"}))

        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=180.0)
            if isinstance(raw, bytes):
                audio_chunks.append(raw)
                continue
            ev = json.loads(raw)
            kind = ev.get("type")
            if kind == "lid":
                lid_event = ev
            elif kind == "asr":
                asr_event = ev
            elif kind == "mt":
                mt_event = ev
            elif kind == "metrics":
                metrics_event = ev
                break
            elif kind == "error":
                err_event = ev
                break

    if err_event:
        return Phase2WSRow(
            pair=pair,
            hometown_query=hometown_query,
            src_lang=src_lang,
            tgt_lang=tgt_lang,
            tts_speaker=speaker,
            asr_text=str(asr_event.get("text", "")),
            detected_lid=str(lid_event.get("lang", "")),
            lid_confidence=float(lid_event.get("confidence", 0.0)),
            translated_text=str(mt_event.get("text", "")),
            roundtrip_asr_text="",
            roundtrip_lid="",
            roundtrip_cer=1.0,
            input_duration_sec=round(in_dur_sec, 3),
            tts_duration_sec=0.0,
            asr_ms=float(metrics_event.get("asr_ms", 0.0)),
            mt_ms=float(metrics_event.get("mt_ms", 0.0)),
            ttfa_ms=0.0,
            tts_ms=0.0,
            rtf=0.0,
            wav_chunks=len(audio_chunks),
            sample_wav_file="",
            status="error",
            error=str(err_event.get("detail", "Unknown WebSocket error")),
        )

    out_pcm = b"".join(audio_chunks)
    out_dur_sec = (len(out_pcm) / 2) / 24_000.0
    sample_wav_path = samples_dir / f"ws_{src_lang}_to_{tgt_lang}.wav"
    await asyncio.to_thread(samples_dir.mkdir, parents=True, exist_ok=True)
    wav_samples = np.frombuffer(out_pcm, dtype="<i2").astype(np.float32) / 32768.0
    await asyncio.to_thread(
        write_wav_pcm16, sample_wav_path, wav_samples.tolist(), sample_rate=24_000
    )

    # Enforce hard validation gates
    gate_failures: list[str] = []
    lid_ok, lid_err = validate_lid_gate(
        src_lang,
        str(lid_event.get("lang", "")),
        require_lid=True,
    )
    if not lid_ok:
        gate_failures.append(lid_err)

    translated_text = str(mt_event.get("text", ""))
    tgt_spec = resolve_language(tgt_lang)
    script_ok, script_err = validate_target_script_gate(translated_text, tgt_spec)
    if not script_ok:
        gate_failures.append(script_err)

    tts_ok, tts_err = validate_tts_gate(
        out_dur_sec, in_dur_sec, hit_max_new_tokens=False
    )
    if not tts_ok:
        gate_failures.append(tts_err)

    # Round-trip ASR-on-TTS (downsample 24 kHz -> 16 kHz cleanly in memory)
    arr_24k = wav_samples.tolist()
    rt_pcm16, _ = _resample_to_16k_pcm16(arr_24k, 24_000)
    asr_stage.reset_session()
    rt_res = asr_stage.transcribe_pcm16(rt_pcm16, sample_rate=16_000)
    rt_cer = compute_cer(translated_text.lower(), rt_res.text.lower())
    if not rt_res.text.strip():
        gate_failures.append("Round-trip ASR produced empty transcript")
    if rt_cer > 0.65:
        gate_failures.append(f"Round-trip CER too high ({rt_cer:.2f} > 0.65)")

    status = "ok" if not gate_failures else "error"
    return Phase2WSRow(
        pair=pair,
        hometown_query=hometown_query,
        src_lang=src_lang,
        tgt_lang=tgt_lang,
        tts_speaker=speaker,
        asr_text=str(asr_event.get("text", "")),
        detected_lid=str(lid_event.get("lang", "")),
        lid_confidence=float(lid_event.get("confidence", 0.0)),
        translated_text=translated_text,
        roundtrip_asr_text=rt_res.text,
        roundtrip_lid=rt_res.lang,
        roundtrip_cer=round(rt_cer, 4),
        input_duration_sec=round(in_dur_sec, 3),
        tts_duration_sec=round(out_dur_sec, 3),
        asr_ms=float(metrics_event.get("asr_ms", 0.0)),
        mt_ms=float(metrics_event.get("mt_ms", 0.0)),
        ttfa_ms=float(metrics_event.get("ttfa_ms", 0.0)),
        tts_ms=float(metrics_event.get("tts_ms", 0.0)),
        rtf=float(metrics_event.get("rtf", 0.0)),
        wav_chunks=len(audio_chunks),
        sample_wav_file=sample_wav_path.name,
        status=status,
        error="; ".join(gate_failures),
    )


def run_live_websocket_benchmark(
    *,
    models_dir: Path,
    mt_python: Path,
    token: str,
    samples_dir: Path,
    output_csv: Path,
    device: str = "auto",
) -> list[Phase2WSRow]:
    """Launch real FastAPI uvicorn server and test 4 S2S routes over WebSocket."""
    import uvicorn  # noqa: PLC0415

    resolver = HometownResolver()
    asr = IndicTranscribeASR(device=device, models_dir=models_dir)
    mt = IsolatedIndicTrans2MT(mt_python=mt_python, device=device, models_dir=models_dir)
    tts = IndicSpeakStreamingTTS(
        device=device,
        models_dir=models_dir,
        token_streaming=True,
        resolver=resolver,
    )
    asr.warmup()
    mt.warmup("hin_Deva", "tam_Taml")
    tts.warmup("Anitha")

    runtime = PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(
            config=VADConfig(base_silence_ms=10_000, max_chunk_sec=25.0),
            prefer_silero=False,
        ),
        asr=asr,
        punctuator=CadencePunctuator(enabled=False),
        mt=mt,
        tts=tts,
    )
    app = create_app(runtime=runtime, resolver=resolver)
    port = _find_free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        ws="websockets-sansio",
    )
    server = uvicorn.Server(config)
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    deadline = time.monotonic() + 15.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)

    test_cases = [
        ("hi->ta", "Madurai", "hi", "ta"),
        ("en->hi", "Kanpur", "en", "hi"),
        ("hi->en", "Shillong", "hi", "en"),
        ("te->mr", "Pune", "te", "mr"),
    ]

    rows: list[Phase2WSRow] = []
    try:
        for pair, hometown_q, src_lang, tgt_lang in test_cases:
            asr.reset_session()
            pcm_in, in_dur = _load_real_clip(src_lang, token, runtime_tts=tts)
            row = asyncio.run(
                _run_single_ws_pair(
                    f"ws://127.0.0.1:{port}",
                    pair=pair,
                    hometown_query=hometown_q,
                    src_lang=src_lang,
                    tgt_lang=tgt_lang,
                    pcm16_in=pcm_in,
                    in_dur_sec=in_dur,
                    asr_stage=asr,
                    samples_dir=samples_dir,
                )
            )
            rows.append(row)
    finally:
        server.should_exit = True
        srv_thread.join(timeout=10.0)
        mt.unload()

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    field_names = [f.name for f in Phase2WSRow.__dataclass_fields__.values()]
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=field_names)
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))

    # Verify expected PCM struct packing helper works seamlessly
    _ = struct.pack("<h", 0)
    return rows


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Phase 2 Colab GPU validation."""
    parser = argparse.ArgumentParser(description="VaaniSetu Phase 2 Colab GPU Benchmark")
    parser.add_argument(
        "--drive-root",
        type=Path,
        default=Path("/content/drive/MyDrive/VaaniSetu_S2S"),
    )
    parser.add_argument("--mt-python", type=Path, default=Path("/opt/venvs/mt_it2/bin/python"))
    parser.add_argument(
        "--output-csv", type=Path, default=Path("/content/phase2_ws_report.csv")
    )
    parser.add_argument(
        "--tts-json", type=Path, default=Path("/content/phase2_tts_bench.json")
    )
    parser.add_argument(
        "--samples-dir", type=Path, default=Path("/content/phase2_samples")
    )
    parser.add_argument("--device", default="auto")
    parser.add_argument(
        "--skip-tts-bench",
        action="store_true",
        help="Skip TTS speed bench and run only the WebSocket E2E benchmark.",
    )
    args = parser.parse_args(argv)

    os.environ["PYTHONUNBUFFERED"] = "1"
    configure_hf_cache_env(Path("/content/hf_cache"))
    token = resolve_hf_token()
    from huggingface_hub import login, snapshot_download  # noqa: PLC0415

    login(token=token, add_to_git_credential=False)
    models_dir = args.drive_root / "models"

    for repo_id in (
        "ai4bharat/indictrans2-en-indic-dist-200M",
        "ai4bharat/indictrans2-indic-en-dist-200M",
    ):
        target_dir = models_dir / repo_id.split("/", 1)[-1]
        has_weights = (
            (target_dir / "config.json").is_file()
            and (target_dir / "model.safetensors").is_file()
        )
        if not has_weights:
            snapshot_download(
                repo_id,
                local_dir=str(target_dir),
                ignore_patterns=["pytorch_model.bin", "*.png"],
                token=token,
            )

    if not args.skip_tts_bench:
        print("=== [Phase 2] Running TTS Speed & Streaming Benchmark ===", flush=True)
        tts_metrics = run_tts_speed_benchmark(models_dir=models_dir, device=args.device)
        args.tts_json.write_text(json.dumps(tts_metrics, indent=2), encoding="utf-8")
        print("TTS_BENCH_JSON=" + json.dumps(tts_metrics), flush=True)

    print("=== [Phase 2] Running Live WebSocket E2E Benchmark ===", flush=True)
    rows = run_live_websocket_benchmark(
        models_dir=models_dir,
        mt_python=args.mt_python,
        token=token,
        samples_dir=args.samples_dir,
        output_csv=args.output_csv,
        device=args.device,
    )
    ok_count = sum(1 for r in rows if r.status == "ok")
    print(f"PHASE2_WS Processed={len(rows)} ok={ok_count} failed={len(rows) - ok_count}")
    return 0 if ok_count == len(rows) and rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
