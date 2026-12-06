"""Live E2E verifier for VaaniSetu Google Cloud Run NVIDIA L4 deployment.

Verifies fail-closed credit-protection origin checks, sub-500ms warm /health,
single-flight /warmup GPU readiness, real Hindi/Tamil/Marathi -> Tamil/Hindi S2S
streaming turns over wss://, target-script validation, 24 kHz PCM16 output bytes,
and writes latency telemetry to benchmarks/cloudrun_l4_live_report.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np
import websockets
from dotenv import dotenv_values
from websockets.exceptions import InvalidHandshake, InvalidStatus, WebSocketException

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ORIGIN = "https://vaanisetu.pages.dev"
UNTRUSTED_ORIGIN = "https://evil.example"
DEFAULT_REPORT_PATH = ROOT_DIR / "benchmarks" / "cloudrun_l4_live_report.json"

SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "hi": (0x0900, 0x097F),  # Devanagari
    "mr": (0x0900, 0x097F),  # Devanagari
    "ta": (0x0B80, 0x0BFF),  # Tamil
    "te": (0x0C00, 0x0C7F),  # Telugu
    "kn": (0x0C80, 0x0CFF),  # Kannada
    "ml": (0x0D00, 0x0D7F),  # Malayalam
    "bn": (0x0980, 0x09FF),  # Bengali
    "gu": (0x0A80, 0x0AFF),  # Gujarati
    "pa": (0x0A00, 0x0A7F),  # Gurmukhi
    "or": (0x0B00, 0x0B7F),  # Odia
}

DEFAULT_E2E_CASES: tuple[dict[str, str], ...] = (
    {
        "name": "hi_to_ta",
        "wav_rel": "app_mobile_web/assets/demo_audio/demo_ta_to_hi.wav",
        "target_lang": "ta",
        "hometown": "Chennai",
    },
    {
        "name": "ta_to_hi",
        "wav_rel": "app_mobile_web/assets/demo_audio/demo_hi_to_ta.wav",
        "target_lang": "hi",
        "hometown": "Kanpur",
    },
    {
        "name": "mr_to_ta",
        "wav_rel": "benchmarks/phase2_samples/ws_te_to_mr.wav",
        "target_lang": "ta",
        "hometown": "Madurai",
    },
)


def has_target_script(text: str, target_lang: str) -> bool:
    """Return True if text contains characters from the expected target language script."""
    cleaned = text.strip()
    if not cleaned:
        return False
    lang = target_lang.strip().lower()
    if lang == "en":
        return any("a" <= ch.lower() <= "z" for ch in cleaned)
    bounds = SCRIPT_RANGES.get(lang)
    if bounds is None:
        return len(cleaned) > 0
    lo, hi = bounds
    return any(lo <= ord(ch) <= hi for ch in cleaned)


def resolve_api_key(explicit_key: str | None = None) -> str:
    """Resolve optional S2S_API_KEY from CLI flag, environment, or local .env file."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    env_val = os.environ.get("S2S_API_KEY", "").strip()
    if env_val:
        return env_val
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        vals = dotenv_values(env_path)
        file_val = (vals.get("S2S_API_KEY") or "").strip()
        if file_val:
            return file_val
    return ""


def build_ws_url(
    base_url: str,
    *,
    target_lang: str,
    hometown: str,
    api_key: str = "",
) -> str:
    """Convert https:// base URL into authenticated wss:// stream endpoint URL."""
    base = base_url.strip().rstrip("/")
    if base.startswith("https://"):
        ws_base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        ws_base = "ws://" + base[len("http://") :]
    else:
        ws_base = base
    query = f"target_lang={target_lang}&hometown={hometown}"
    if api_key:
        query = f"{query}&token={api_key}"
    return f"{ws_base}/v1/s2s/stream?{query}"


def load_wav_pcm16_frames(wav_path: Path, frame_bytes: int = 1024) -> list[bytes]:
    """Read a WAV file, resample to 16 kHz mono PCM16 if needed, and split into VAD chunks."""
    with wave.open(str(wav_path), "rb") as w:
        n_channels = w.getnchannels()
        sampwidth = w.getsampwidth()
        src_rate = w.getframerate()
        raw = w.readframes(w.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV in {wav_path}, got width={sampwidth}")

    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)

    if src_rate != 16000 and samples.size > 0:
        dst_count = max(1, round(samples.size * 16000 / src_rate))
        x_old = np.linspace(0.0, 1.0, num=samples.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=dst_count, endpoint=False)
        samples = np.interp(x_new, x_old, samples)

    pcm16 = np.clip(np.rint(samples), -32768, 32767).astype("<i2").tobytes()
    return [
        chunk
        for i in range(0, len(pcm16), frame_bytes)
        if (chunk := pcm16[i : i + frame_bytes])
    ]


def http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> tuple[int, dict[str, Any], float]:
    """Perform a synchronous GET request returning (status, parsed_json, elapsed_ms)."""
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(body), elapsed_ms
    except urllib.error.HTTPError as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"detail": body}
        return exc.code, parsed, elapsed_ms


async def _check_evil_ws_rejected(base_url: str, api_key: str) -> bool:
    """Confirm WebSocket handshake with an untrusted Origin fails closed."""
    ws_url = build_ws_url(base_url, target_lang="ta", hometown="Chennai", api_key=api_key)
    try:
        async with websockets.connect(
            ws_url,
            origin=UNTRUSTED_ORIGIN,  # type: ignore[arg-type]
            open_timeout=15.0,
        ) as ws:
            try:
                await asyncio.wait_for(ws.recv(), timeout=5.0)
            except (WebSocketException, TimeoutError):
                return True
            return False
    except (InvalidStatus, InvalidHandshake, WebSocketException, OSError):
        return True


async def run_ws_turn(
    base_url: str,
    *,
    wav_path: Path,
    target_lang: str,
    hometown: str,
    origin: str = DEFAULT_ORIGIN,
    api_key: str = "",
    turn_timeout: float = 90.0,
) -> dict[str, Any]:
    """Stream one real WAV clip over WebSocket and validate translated text + PCM16 audio."""
    frames = load_wav_pcm16_frames(wav_path)
    if not frames:
        raise RuntimeError(f"WAV file contained no PCM16 frames: {wav_path}")

    ws_url = build_ws_url(
        base_url,
        target_lang=target_lang,
        hometown=hometown,
        api_key=api_key,
    )
    extra_headers: dict[str, str] = {}
    if api_key:
        extra_headers["X-API-Key"] = api_key

    asr_text = ""
    mt_text = ""
    lid_lang = ""
    metrics_payload: dict[str, Any] = {}
    pcm_bytes_received = 0
    pcm_chunks = 0
    saw_audio_end = False

    async with websockets.connect(
        ws_url,
        origin=origin,  # type: ignore[arg-type]
        additional_headers=extra_headers or None,
        open_timeout=30.0,
    ) as ws:
        ready_raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
        ready_msg = json.loads(ready_raw)
        if ready_msg.get("type") != "ready":
            raise RuntimeError(f"Expected ready handshake frame, got: {ready_msg}")

        for chunk in frames:
            await ws.send(chunk)
            await asyncio.sleep(0.015)

        silence = b"\x00" * 1024
        for _ in range(18):
            await ws.send(silence)
            await asyncio.sleep(0.01)
        await ws.send(json.dumps({"type": "flush"}))

        deadline = time.monotonic() + turn_timeout
        while time.monotonic() < deadline:
            remaining = max(0.5, deadline - time.monotonic())
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            if isinstance(raw, (bytes, bytearray)):
                pcm_chunks += 1
                pcm_bytes_received += len(raw)
                continue
            msg = json.loads(raw)
            msg_type = msg.get("type")
            if msg_type == "lid":
                lid_lang = str(msg.get("language", ""))
            elif msg_type == "asr":
                asr_text = str(msg.get("text", "")).strip()
            elif msg_type == "mt":
                mt_text = str(msg.get("text", "")).strip()
            elif msg_type == "audio_end":
                saw_audio_end = True
            elif msg_type == "metrics":
                metrics_payload = {k: v for k, v in msg.items() if k != "type"}
                if saw_audio_end:
                    break
            elif msg_type == "error":
                raise RuntimeError(f"Backend pipeline error for {wav_path.name}: {msg}")

    if not saw_audio_end:
        raise RuntimeError(f"Timed out waiting for audio_end on {wav_path.name}")
    if not mt_text or not has_target_script(mt_text, target_lang):
        raise AssertionError(
            f"Expected non-empty {target_lang!r} translated text, got {mt_text!r}"
        )
    if pcm_bytes_received <= 0 or pcm_bytes_received % 2 != 0:
        raise AssertionError(
            f"Expected valid 24 kHz PCM16 audio bytes, got {pcm_bytes_received}"
        )

    rel_wav = (
        str(wav_path.relative_to(ROOT_DIR)) if wav_path.is_relative_to(ROOT_DIR) else str(wav_path)
    )
    return {
        "wav": rel_wav,
        "target_lang": target_lang,
        "hometown": hometown,
        "lid": lid_lang,
        "asr_text": asr_text,
        "mt_text": mt_text,
        "pcm_chunks": pcm_chunks,
        "pcm_bytes": pcm_bytes_received,
        "audio_sec_24khz": round(pcm_bytes_received / (24000 * 2), 3),
        "asr_ms": metrics_payload.get("asr_ms"),
        "mt_ms": metrics_payload.get("mt_ms"),
        "ttfa_ms": metrics_payload.get("ttfa_ms"),
        "tts_ms": metrics_payload.get("tts_ms"),
        "rtf": metrics_payload.get("rtf"),
        "metrics": metrics_payload,
    }


async def verify_live_cloudrun(
    base_url: str,
    *,
    origin: str = DEFAULT_ORIGIN,
    api_key: str = "",
    report_path: Path = DEFAULT_REPORT_PATH,
    max_warm_health_ms: float = 500.0,
) -> dict[str, Any]:
    """Run full HTTP security, warmup, health latency, and live L4 WebSocket S2S suite."""
    clean_url = base_url.strip().rstrip("/")
    if not clean_url.startswith(("https://", "http://")):
        raise ValueError(f"Expected http(s):// service URL, got {base_url!r}")

    evil_status, _, _ = http_get_json(
        f"{clean_url}/warmup",
        headers={"Origin": UNTRUSTED_ORIGIN},
        timeout=20.0,
    )
    if evil_status != 403:
        raise AssertionError(
            f"Expected HTTP 403 for untrusted Origin on /warmup, got {evil_status}"
        )

    evil_ws_rejected = await _check_evil_ws_rejected(clean_url, api_key)
    if not evil_ws_rejected:
        raise AssertionError("Untrusted Origin WebSocket handshake was NOT rejected")

    init_health_status, init_health_json, init_health_ms = http_get_json(
        f"{clean_url}/health",
        timeout=30.0,
    )
    if init_health_status != 200 or init_health_json.get("version") != "1.0.0":
        raise AssertionError(
            f"Unexpected initial /health response: {init_health_status} {init_health_json}"
        )

    warm_headers: dict[str, str] = {"Origin": origin}
    if api_key:
        warm_headers["X-API-Key"] = api_key
    warm_status, warm_json, warm_http_ms = http_get_json(
        f"{clean_url}/warmup",
        headers=warm_headers,
        timeout=180.0,
    )
    if warm_status != 200 or not warm_json.get("models_loaded"):
        raise AssertionError(f"/warmup failed: status={warm_status}, body={warm_json}")
    if not str(warm_json.get("gpu", "")).strip():
        raise AssertionError(f"/warmup missing GPU telemetry: {warm_json}")

    warm_health_status, warm_health_json, warm_health_ms = http_get_json(
        f"{clean_url}/health",
        timeout=10.0,
    )
    if warm_health_status != 200 or warm_health_json.get("version") != "1.0.0":
        raise AssertionError(f"Warm /health failed: {warm_health_status} {warm_health_json}")
    if warm_health_ms >= max_warm_health_ms:
        raise AssertionError(
            f"Warm /health latency {warm_health_ms}ms exceeded {max_warm_health_ms}ms budget"
        )

    turn_results: list[dict[str, Any]] = []
    for case in DEFAULT_E2E_CASES:
        wav_path = ROOT_DIR / case["wav_rel"]
        if not wav_path.exists():
            continue
        result = await run_ws_turn(
            clean_url,
            wav_path=wav_path,
            target_lang=case["target_lang"],
            hometown=case["hometown"],
            origin=origin,
            api_key=api_key,
        )
        result["case"] = case["name"]
        turn_results.append(result)

    if len(turn_results) < 2:
        raise RuntimeError(
            f"Expected at least 2 real audio turns verified, found {len(turn_results)} WAVs"
        )

    report = {
        "service_url": clean_url,
        "origin_checked": origin,
        "security_gates": {
            "evil_origin_warmup_status": evil_status,
            "evil_origin_ws_rejected": evil_ws_rejected,
        },
        "health": {
            "initial_status": init_health_status,
            "initial_ms": init_health_ms,
            "warm_status": warm_health_status,
            "warm_ms": warm_health_ms,
            "version": warm_health_json.get("version"),
        },
        "warmup": {
            "status": warm_status,
            "http_ms": warm_http_ms,
            "warm_ms": warm_json.get("warm_ms"),
            "gpu": warm_json.get("gpu"),
            "models_loaded": warm_json.get("models_loaded"),
        },
        "turns": turn_results,
    }
    def _write_report() -> None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    await asyncio.to_thread(_write_report)
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify VaaniSetu Cloud Run L4 live service E2E.")
    parser.add_argument("--url", required=True, help="Live Cloud Run HTTPS URL (https://...a.run.app)")
    parser.add_argument("--origin", default=DEFAULT_ORIGIN, help="Trusted Origin header for tests")
    parser.add_argument("--api-key", default="", help="Optional S2S_API_KEY override")
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Output JSON report path",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    key = resolve_api_key(args.api_key)
    report = asyncio.run(
        verify_live_cloudrun(
            args.url,
            origin=args.origin,
            api_key=key,
            report_path=args.report,
        )
    )
    print(
        json.dumps(
            {
                "service_url": report["service_url"],
                "gpu": report["warmup"]["gpu"],
                "warm_health_ms": report["health"]["warm_ms"],
                "turns_verified": len(report["turns"]),
                "report_path": str(args.report),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
