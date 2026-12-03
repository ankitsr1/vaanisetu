"""Orchestrates all Phase 3 Colab CPU export, benchmark, and manifest steps."""

from __future__ import annotations

import argparse
import csv
import json
import os
import queue
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path
from typing import Any


def _stream_cmd(cmd: list[str], cwd: Path) -> int:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONPATH"] = str(cwd)
    py_exe = Path(cmd[0])
    if py_exe.parent.name in {"bin", "Scripts"}:
        venv_root = str(py_exe.parent.parent)
        env["VIRTUAL_ENV"] = venv_root
        env["PATH"] = f"{py_exe.parent}{os.pathsep}{env.get('PATH', '')}"
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    q: queue.Queue[str | None] = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            q.put(line)
        q.put(None)

    threading.Thread(target=_reader, daemon=True).start()
    start = time.monotonic()
    while True:
        try:
            item = q.get(timeout=15.0)
            if item is None:
                break
            print(item, end="", flush=True)
        except queue.Empty:
            print(f"[heartbeat {time.monotonic() - start:.0f}s elapsed]", flush=True)
    return proc.wait()


def aggregate_phase3_csv(
    *,
    mt_json: Path,
    asr_json: Path,
    tts_json: Path,
    out_csv: Path,
) -> list[dict[str, Any]]:
    """Combine MT parity, Edge ASR, and Edge TTS CPU results into phase3_edge_report.csv."""
    rows: list[dict[str, Any]] = []
    if mt_json.is_file():
        mt_data = json.loads(mt_json.read_text(encoding="utf-8"))
        for p in mt_data.get("parity", []):
            rows.append(
                {
                    "stage": "mt_ct2_int8",
                    "tier": "MIDRANGE_EDGE",
                    "model_or_repo": p["model_id"],
                    "pair_or_lang": f"{p['src_lang']}->{p['tgt_lang']}",
                    "metric_name": "chrf_pp",
                    "metric_value": p["chrf_pp"],
                    "latency_ms": p["int8_ms"],
                    "rtf_or_drop": p["rel_drop"],
                    "status": "ok" if p["passed"] else "error",
                    "detail": p.get("error", ""),
                }
            )
    if asr_json.is_file():
        asr_data = json.loads(asr_json.read_text(encoding="utf-8"))
        for r in asr_data.get("results", []):
            rows.append(
                {
                    "stage": "edge_asr",
                    "tier": r["tier"],
                    "model_or_repo": r["repo_id"],
                    "pair_or_lang": r["lang"],
                    "metric_name": "wer",
                    "metric_value": r["wer"],
                    "latency_ms": r["cpu_infer_ms"],
                    "rtf_or_drop": r["cpu_rtf"],
                    "status": r["status"],
                    "detail": r.get("error", "") or r.get("hypothesis_text", ""),
                }
            )
    if tts_json.is_file():
        tts_data = json.loads(tts_json.read_text(encoding="utf-8"))
        for r in tts_data.get("mithi_cpu", []):
            rows.append(
                {
                    "stage": "edge_tts_mithi",
                    "tier": r["tier"],
                    "model_or_repo": r["repo_id"],
                    "pair_or_lang": r["lang"],
                    "metric_name": "audio_sec",
                    "metric_value": r["audio_sec"],
                    "latency_ms": r["cpu_infer_ms"],
                    "rtf_or_drop": r["cpu_rtf"],
                    "status": r["status"],
                    "detail": r.get("wav_file", ""),
                }
            )
        t1 = tts_data.get("indic_speak_tier1", {})
        if t1:
            vocos_mb = t1.get("vocos_int8_size_mb")
            rows.append(
                {
                    "stage": "edge_tts_vocos_int8",
                    "tier": "FLAGSHIP_EDGE",
                    "model_or_repo": t1.get("repo_id", ""),
                    "pair_or_lang": "all23",
                    "metric_name": "vocos_sha256_ok",
                    "metric_value": 1.0 if t1.get("vocos_sha256_verified") else 0.0,
                    "latency_ms": t1.get("vocos_cpu_ms_for_2s", 0.0),
                    "rtf_or_drop": t1.get("vocos_cpu_rtf", 0.0),
                    "status": "ok" if t1.get("vocos_sha256_verified") else "error",
                    "detail": f"vocos_mb={vocos_mb}",
                }
            )

    fields = [
        "stage",
        "tier",
        "model_or_repo",
        "pair_or_lang",
        "metric_name",
        "metric_value",
        "latency_ms",
        "rtf_or_drop",
        "status",
        "detail",
    ]
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    """Run Phase 3 Colab CPU suite sequentially and bundle outputs."""
    parser = argparse.ArgumentParser(description="Run Phase 3 Edge CPU verification suite.")
    parser.add_argument(
        "--drive-root", type=Path, default=Path("/content/drive/MyDrive/VaaniSetu_S2S")
    )
    parser.add_argument("--mt-python", type=Path, default=Path("/opt/venvs/mt_it2/bin/python"))
    parser.add_argument(
        "--edge-python", type=Path, default=Path("/opt/venvs/edge_py311/bin/python")
    )
    parser.add_argument("--out-dir", type=Path, default=Path("/content"))
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    samples_dir = args.out_dir / "phase3_samples"
    shutil.rmtree(samples_dir, ignore_errors=True)
    samples_dir.mkdir(parents=True, exist_ok=True)

    mt_json = args.out_dir / "phase3_mt_export.json"
    asr_json = args.out_dir / "phase3_asr_bench.json"
    tts_json = args.out_dir / "phase3_tts_bench.json"
    manifest_json = args.out_dir / "phase3_pack_manifest.json"
    out_csv = args.out_dir / "phase3_edge_report.csv"

    edge_py = str(args.edge_python if args.edge_python.is_file() else Path(sys.executable))
    print(f"DRIVE_MOUNTED={args.drive_root.exists()} EDGE_PYTHON={edge_py}", flush=True)

    steps = [
        (
            "MT CT2 INT8 Export + Parity",
            [
                str(args.mt_python),
                "-u",
                "-m",
                "edge_export.export_mt_ct2",
                "--drive-root",
                str(args.drive_root),
                "--report-json",
                str(mt_json),
            ],
        ),
        (
            "Edge ASR CPU Verification",
            [
                edge_py,
                "-u",
                "-m",
                "edge_export.verify_edge_asr",
                "--drive-root",
                str(args.drive_root),
                "--report-json",
                str(asr_json),
                "--langs",
                "hi,ta,bn,te",
            ],
        ),
        (
            "Edge TTS CPU Verification",
            [
                edge_py,
                "-u",
                "-m",
                "edge_export.verify_edge_tts",
                "--drive-root",
                str(args.drive_root),
                "--report-json",
                str(tts_json),
                "--samples-dir",
                str(samples_dir),
            ],
        ),
        (
            "Pack Manifest Builder",
            [
                edge_py,
                "-u",
                "-m",
                "edge_export.build_pack_manifest",
                "--drive-root",
                str(args.drive_root),
                "--output-manifest",
                str(manifest_json),
            ],
        ),
    ]

    step_rcs: dict[str, int] = {}
    for label, cmd in steps:
        print(f"\n=== Running: {label} ===", flush=True)
        rc = _stream_cmd(cmd, repo_root)
        step_rcs[label] = rc
        print(f"=== {label} EXIT={rc} ===", flush=True)

    rows = aggregate_phase3_csv(
        mt_json=mt_json, asr_json=asr_json, tts_json=tts_json, out_csv=out_csv
    )
    wavs = sorted(samples_dir.glob("*.wav"))
    tar_path = args.out_dir / "phase3_samples.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        for w in wavs:
            tf.add(w, arcname=w.name)

    print(
        f"PHASE3_SUMMARY steps={step_rcs} csv_rows={len(rows)} wavs={len(wavs)}",
        flush=True,
    )
    return 1 if any(v != 0 for v in step_rcs.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
