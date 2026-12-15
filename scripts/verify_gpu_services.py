"""End-to-end health, GPU readiness, Cloudflare KV & WebSocket verifier for VaaniSetu."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import websockets

TRUSTED_ORIGIN = "https://vaanisetu.pages.dev"
USER_AGENT = "VaaniSetu-Service-Verifier/2.2"


def _is_pid_running(pid: int) -> bool:
    """Return True if process ``pid`` is currently alive (cross-platform)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        process_query_limited_info = 0x1000
        still_active = 259
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_info, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) == 0:
                return False
            return int(exit_code.value) == still_active
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _is_loopback_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").strip().lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _doh_record_ready(hostname: str, timeout: float = 3.0) -> bool:
    """Query Cloudflare DoH before calling urllib on fresh *.trycloudflare.com hosts."""
    if not hostname or not hostname.lower().endswith(".trycloudflare.com"):
        return True
    try:
        _, doh = _fetch_json(
            f"https://cloudflare-dns.com/dns-query?name={hostname}&type=A",
            timeout=timeout,
            headers={"Accept": "application/dns-json"},
            include_origin=False,
        )
        if not isinstance(doh, dict) or ("Status" not in doh and "Answer" not in doh):
            return True
        answers = doh.get("Answer")
        return doh.get("Status") == 0 and isinstance(answers, list) and len(answers) > 0
    except Exception:  # noqa: BLE001
        return True


def _fetch_json(
    url: str,
    *,
    timeout: float = 15.0,
    headers: dict[str, str] | None = None,
    include_origin: bool = True,
) -> tuple[int, dict[str, Any]]:
    req_headers = {"User-Agent": USER_AGENT}
    if include_origin:
        req_headers["Origin"] = TRUSTED_ORIGIN
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if _is_loopback_url(url)
        else urllib.request.build_opener()
    )
    with opener.open(req, timeout=timeout) as resp:
        return int(resp.status), json.loads(resp.read().decode("utf-8"))


async def _check_s2s_websocket(ws_base_url: str) -> dict[str, Any]:
    uri = f"{ws_base_url.rstrip('/')}/v1/s2s/stream?target_lang=ta&asr_mode=translate"
    ws_kwargs: dict[str, Any] = {
        "additional_headers": {"Origin": TRUSTED_ORIGIN},
        "open_timeout": 15.0,
        "close_timeout": 5.0,
    }
    if _is_loopback_url(ws_base_url):
        ws_kwargs["proxy"] = None
    async with websockets.connect(uri, **ws_kwargs) as ws:
        raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
        ready = json.loads(raw)
        if ready.get("type") != "ready":
            raise RuntimeError(f"Expected WebSocket 'ready' frame, got {ready!r}")
        return {
            "ok": True,
            "target": ready.get("target", {}).get("language", {}).get("code"),
            "speaker": ready.get("speaker"),
            "asr_mode": ready.get("asr_mode"),
        }


def wait_for_services_ready(
    *,
    base_url: str = "http://127.0.0.1:8000",
    live_web_url: str = TRUSTED_ORIGIN,
    timeout_sec: float = 120.0,
    check_kv: bool = True,
    launcher_pid: int | None = None,
) -> dict[str, Any]:
    """Poll local FastAPI /health, /warmup, and live Cloudflare KV until ready."""
    wait_started_utc = datetime.now(tz=UTC) - timedelta(seconds=15)
    deadline = time.monotonic() + timeout_sec
    last_err = ""
    local_base = base_url.rstrip("/")
    health_body: dict[str, Any] = {}

    while time.monotonic() < deadline:
        try:
            code, health_body = _fetch_json(f"{local_base}/health", timeout=3.0)
            if code == 200 and health_body.get("status") == "ok":
                break
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
        if launcher_pid is not None and not _is_pid_running(launcher_pid):
            detail = last_err or "early exit"
            raise RuntimeError(
                f"Background launcher PID {launcher_pid} exited before "
                f"{local_base}/health became ready ({detail})"
            )
        time.sleep(1.5)
    else:
        raise TimeoutError(f"Timed out waiting for {local_base}/health: {last_err}")

    # Trigger GPU warmup so ASR/MT/TTS checkpoints are hot before traffic arrives
    _, warmup_body = _fetch_json(f"{local_base}/warmup", timeout=90.0)

    kv_body: dict[str, Any] = {}
    if check_kv:
        propagation_budget = (
            max(120.0, timeout_sec * 0.6) if launcher_pid is not None else min(30.0, timeout_sec)
        )
        kv_deadline = max(time.monotonic() + propagation_budget, deadline)
        kv_delay = 1.0
        kv_converged = False
        while time.monotonic() < kv_deadline:
            try:
                code, kv_body = _fetch_json(
                    f"{live_web_url.rstrip('/')}/runtime-config.json?_={int(time.time())}",
                    timeout=10.0,
                    headers={"Cache-Control": "no-cache"},
                )
                ws_url = str(kv_body.get("backend_ws_url", ""))
                raw_ts = str(kv_body.get("updated_at") or "").strip()
                ts_fresh = False
                if raw_ts:
                    try:
                        parsed_ts = datetime.fromisoformat(raw_ts)
                        if parsed_ts.tzinfo is None:
                            parsed_ts = parsed_ts.replace(tzinfo=UTC)
                        ts_fresh = parsed_ts >= wait_started_utc
                    except ValueError:
                        ts_fresh = False
                if code == 200 and ws_url.startswith("wss://"):
                    is_named_tunnel = (
                        kv_body.get("ephemeral_tunnel") is False
                        and not ws_url.lower().endswith(".trycloudflare.com")
                    )
                    if ts_fresh or is_named_tunnel:
                        tunnel_http = "https://" + ws_url[len("wss://") :]
                        tunnel_host = urlsplit(tunnel_http).hostname or ""
                        if not _doh_record_ready(tunnel_host):
                            last_err = f"Waiting for Cloudflare DNS propagation ({tunnel_host})"
                        else:
                            t_code, t_health = _fetch_json(f"{tunnel_http}/health", timeout=6.0)
                            if t_code == 200 and t_health.get("status") == "ok":
                                kv_converged = True
                                break
                            last_err = f"Tunnel health HTTP {t_code}: {t_health!r}"
                    else:
                        last_err = f"KV timestamp stale ({raw_ts or 'missing'})"
                else:
                    last_err = f"Invalid runtime-config.json ({code}): {kv_body!r}"
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
            remaining = kv_deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(kv_delay, remaining))
            kv_delay = min(4.0, kv_delay * 1.5)
        if not kv_converged:
            raise TimeoutError(
                f"Cloudflare KV/Tunnel did not converge cleanly ({kv_body!r}): {last_err}"
            )

    return {"health": health_body, "warmup": warmup_body, "runtime_config": kv_body}


def verify_all_gpu_services(
    *,
    base_url: str = "http://127.0.0.1:8000",
    live_web_url: str = TRUSTED_ORIGIN,
    ollama_url: str = "http://127.0.0.1:11434",
    check_kv: bool = True,
    check_ws: bool = True,
    require_cuda: bool = False,
) -> dict[str, Any]:
    """Verify Ollama VLM, RTX GPU FastAPI endpoints, S2S WebSocket, and live Pages KV."""
    local_base = base_url.rstrip("/")
    report: dict[str, Any] = {
        "ok": False,
        "local_base": local_base,
        "endpoints": {},
        "ollama": {"reachable": False, "models": []},
        "cloudflare_kv": None,
        "tunnel_health": None,
        "websocket": None,
    }

    # 1. Optional local Ollama VLM daemon (powers blurry OCR + VLM enhancement)
    try:
        o_code, o_body = _fetch_json(
            f"{ollama_url.rstrip('/')}/api/tags", timeout=3.0, include_origin=False
        )
        models = [str(m.get("name", "")) for m in o_body.get("models", [])]
        report["ollama"] = {"reachable": o_code == 200, "models": models}
    except Exception as exc:  # noqa: BLE001
        report["ollama"] = {"reachable": False, "models": [], "note": str(exc)}

    # 2. All core FastAPI endpoints backing https://vaanisetu.pages.dev/
    _, warmup = _fetch_json(f"{local_base}/warmup", timeout=90.0)
    _, telemetry = _fetch_json(f"{local_base}/api/v1/models/telemetry", timeout=10.0)
    _, health = _fetch_json(f"{local_base}/health", timeout=10.0)
    _, langs = _fetch_json(f"{local_base}/v1/languages", timeout=10.0)
    _, doc_caps = _fetch_json(f"{local_base}/v1/documents/capabilities", timeout=10.0)
    _, agents = _fetch_json(f"{local_base}/api/v1/agents", timeout=10.0)
    _, voices = _fetch_json(f"{local_base}/api/v1/studio/voices", timeout=10.0)
    _, edge = _fetch_json(f"{local_base}/v1/edge/packs", timeout=10.0)
    _, prefs = _fetch_json(f"{local_base}/api/v1/user/speech-preferences", timeout=10.0)

    vram = telemetry.get("vram", {})
    if require_cuda and not vram.get("cuda_available"):
        raise RuntimeError(f"Expected CUDA GPU active in telemetry, got {vram!r}")
    if telemetry.get("third_party_ai_proxies") != 0:
        raise RuntimeError(f"Expected 0 third-party proxies, got {telemetry!r}")

    report["endpoints"] = {
        "health_ok": health.get("status") == "ok",
        "platform_version": health.get("platform_version"),
        "warmup_ready": warmup.get("status") == "ready",
        "warm_ms": warmup.get("warm_ms"),
        "doc_ocr": warmup.get("doc_ocr", {}),
        "cuda_available": bool(vram.get("cuda_available")),
        "device_name": vram.get("device_name"),
        "vram_used_gb": vram.get("used_gb"),
        "vram_total_gb": vram.get("total_gb"),
        "languages_count": langs.get("count"),
        "doc_formats": len(doc_caps.get("supported_formats", [])),
        "agents_count": agents.get("count"),
        "studio_personas": len(voices.get("personas", [])),
        "edge_packs": len(edge.get("packs", [])),
        "prefs_lang": prefs.get("preferences", prefs).get("default_output_lang"),
    }

    # 3. Live WebSocket handshake (/v1/s2s/stream)
    if check_ws:
        ws_local = "ws://" + local_base.split("://", 1)[1]
        report["websocket"] = asyncio.run(_check_s2s_websocket(ws_local))

    # 4. Live Cloudflare KV + Public TryCloudflare Tunnel roundtrip
    if check_kv:
        kv_code, kv_body = _fetch_json(
            f"{live_web_url.rstrip('/')}/runtime-config.json",
            timeout=15.0,
        )
        ws_url = str(kv_body.get("backend_ws_url", ""))
        if kv_code != 200 or not ws_url.startswith("wss://"):
            raise RuntimeError(f"Invalid runtime-config.json payload: {kv_body!r}")
        tunnel_http = "https://" + ws_url[len("wss://") :]
        t_code = 0
        t_health: dict[str, Any] = {}
        last_t_err: Exception | None = None
        tunnel_deadline = time.monotonic() + 45.0
        retry_delay = 0.5
        tunnel_host = urlsplit(tunnel_http).hostname or ""
        while True:
            if not _doh_record_ready(tunnel_host):
                last_t_err = TimeoutError(f"Waiting for Cloudflare DNS propagation ({tunnel_host})")
            else:
                try:
                    t_code, t_health = _fetch_json(f"{tunnel_http}/health", timeout=8.0)
                    if t_code == 200 and t_health.get("status") == "ok":
                        last_t_err = None
                        break
                    last_t_err = RuntimeError(
                        f"Unexpected tunnel health HTTP {t_code}: {t_health!r}"
                    )
                except urllib.error.HTTPError as exc:
                    last_t_err = exc
                    if exc.code not in {502, 503, 530}:
                        raise
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    last_t_err = exc
            remaining = tunnel_deadline - time.monotonic()
            if remaining <= 0:
                if last_t_err is not None:
                    raise last_t_err
                raise TimeoutError(f"Timed out waiting for tunnel health at {tunnel_http}/health")
            time.sleep(min(retry_delay, remaining))
            retry_delay = min(5.0, retry_delay * 2.0)
        if last_t_err is not None:
            raise last_t_err
        if t_code != 200 or t_health.get("status") != "ok":
            raise RuntimeError(f"Public tunnel health failed ({t_code}): {t_health!r}")
        report["cloudflare_kv"] = kv_body
        report["tunnel_health"] = {
            "url": tunnel_http,
            "status": t_health.get("status"),
            "platform_version": t_health.get("platform_version"),
        }

    report["ok"] = True
    return report


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify VaaniSetu GPU backend, Ollama VLM, Cloudflare KV & WebSocket services."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--live-web-url", default=TRUSTED_ORIGIN)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--wait-ready", action="store_true")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--launcher-pid", type=int, default=None)
    parser.add_argument("--skip-kv", action="store_true")
    parser.add_argument("--skip-ws", action="store_true")
    parser.add_argument("--require-cuda", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_cli_parser().parse_args(argv)
    try:
        if args.wait_ready:
            wait_for_services_ready(
                base_url=args.base_url,
                live_web_url=args.live_web_url,
                timeout_sec=args.timeout,
                check_kv=not args.skip_kv,
                launcher_pid=args.launcher_pid,
            )
        report = verify_all_gpu_services(
            base_url=args.base_url,
            live_web_url=args.live_web_url,
            ollama_url=args.ollama_url,
            check_kv=not args.skip_kv,
            check_ws=not args.skip_ws,
            require_cuda=args.require_cuda,
        )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
