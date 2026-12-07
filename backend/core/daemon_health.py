"""O(1) non-blocking daemon telemetry and Ollama VLM keep-alive supervisor."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from backend.security.guard import is_safe_outbound_http_url


def should_enable_ollama_keepalive() -> bool:
    """Return True only when background Ollama keep-alive is requested outside mock mode."""
    return (
        os.environ.get("VAANISETU_ENABLE_OLLAMA_KEEPALIVE", "0").strip() == "1"
        and os.environ.get("VAANISETU_PROFILE", "cloud_l4").strip() != "mock"
    )


def build_o1_health_payload(
    *,
    daemon_supervisor: DaemonHealthSupervisor,
    persistence: dict[str, Any],
    languages: int,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Build O(1) /health JSON body and response headers including Server-Timing."""
    t0 = time.perf_counter()
    daemon_snap = daemon_supervisor.get_o1_snapshot()
    payload = {
        "status": "ok",
        "version": "1.0.0",
        "platform_version": "2.2.0",
        "brand": "VaaniSetu (वाणीसेतु · वाणीसेतुः)",
        "canonical_url": "https://vaanisetu.pages.dev",
        "organization": "Quantum Mind Network",
        "website": "https://www.quantummindnetwork.com",
        "author": "Ankit Srivastava",
        "email": "ankit.srivastava@quantummindnetwork.com",
        "copyright": "© 2026 Quantum Mind Network",
        "languages": languages,
        "zero_disk_audio": True,
        "cc_by_nc_blocked": True,
        "profile": os.environ.get("VAANISETU_PROFILE", "cloud_l4"),
        "license_mode": os.environ.get("VAANISETU_LICENSE_MODE", "open"),
        "persistence": persistence,
        "ollama_warm": daemon_snap["ollama_warm"],
        "daemon": daemon_snap,
    }
    proc_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    headers = {
        "Server-Timing": f"app;dur={proc_ms}",
        "Access-Control-Expose-Headers": "Server-Timing",
        "Cache-Control": "no-store, max-age=0",
    }
    return payload, headers


def _resolve_ollama_base_url(explicit_url: str | None = None) -> str:
    """Resolve the local Ollama daemon root URL without any /v1 suffix."""
    raw = (
        explicit_url
        or os.environ.get("VAANISETU_OLLAMA_URL", "").strip()
        or os.environ.get("VAANISETU_GLM_OCR_URL", "").strip()
        or "http://127.0.0.1:11434"
    )
    cleaned = raw.strip().rstrip("/")
    if cleaned.endswith("/v1"):
        cleaned = cleaned[:-3].rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Unsupported Ollama base URL: {raw!r}")
    if not is_safe_outbound_http_url(cleaned):
        raise ValueError(f"Unsafe or blocked Ollama base URL: {raw!r}")
    return cleaned


class DaemonHealthSupervisor:
    """Keeps glm-ocr:q8_0 warm in VRAM and serves O(1) in-memory health state."""

    def __init__(
        self,
        *,
        ollama_url: str | None = None,
        model: str | None = None,
        keep_alive: str | None = None,
        interval_sec: float = 240.0,
    ) -> None:
        self.ollama_url = _resolve_ollama_base_url(ollama_url)
        self.model = (
            model or os.environ.get("VAANISETU_GLM_OCR_MODEL", "").strip() or "glm-ocr:q8_0"
        )
        self.keep_alive = (
            keep_alive or os.environ.get("OLLAMA_KEEP_ALIVE", "").strip() or "30m"
        )
        self.interval_sec = max(1.0, float(interval_sec))
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._started_monotonic = time.monotonic()
        self._last_ping_ok: bool | None = None
        self._last_ping_monotonic: float | None = None
        self._last_ping_ms: float | None = None
        self._last_error: str | None = None
        self._keepalive_count = 0

    def warm_ollama_once(self, *, timeout_sec: float = 4.0) -> dict[str, Any]:
        """Pin the configured VLM in Ollama VRAM using keep_alive without generating text."""
        endpoint = f"{self.ollama_url}/api/generate"
        payload = json.dumps(
            {
                "model": self.model,
                "prompt": "",
                "keep_alive": self.keep_alive,
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.perf_counter()
        ok = False
        err_msg: str | None = None
        try:
            with urllib.request.urlopen(req, timeout=max(0.2, float(timeout_sec))) as resp:  # noqa: S310
                _ = resp.read()
                ok = 200 <= int(getattr(resp, "status", 200)) < 300
        except (OSError, TimeoutError, urllib.error.URLError, ValueError) as exc:
            err_msg = str(exc)
        ping_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        now_m = time.monotonic()
        with self._lock:
            self._last_ping_ok = ok
            self._last_ping_monotonic = now_m
            self._last_ping_ms = ping_ms
            self._last_error = err_msg
            self._keepalive_count += 1
        return self.get_o1_snapshot()

    def _run_loop(self, warm_immediately: bool) -> None:
        if warm_immediately and not self._stop_event.is_set():
            self.warm_ollama_once()
        while not self._stop_event.wait(timeout=self.interval_sec):
            self.warm_ollama_once()

    def start_background_keepalive(self, *, warm_immediately: bool = True) -> bool:
        """Start an idempotent background daemon thread to refresh Ollama keep_alive."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            worker = threading.Thread(
                target=self._run_loop,
                args=(warm_immediately,),
                name="vaanisetu-ollama-keepalive",
                daemon=True,
            )
            self._thread = worker
            worker.start()
            return True

    def stop(self, *, timeout_sec: float = 2.0) -> None:
        """Signal the keep-alive loop to stop and wait briefly for thread shutdown."""
        self._stop_event.set()
        with self._lock:
            worker = self._thread
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.1, float(timeout_sec)))
        with self._lock:
            self._thread = None

    def get_o1_snapshot(self) -> dict[str, Any]:
        """Return strictly O(1) in-memory daemon status with zero network or disk I/O."""
        now_m = time.monotonic()
        with self._lock:
            age_sec = (
                round(max(0.0, now_m - self._last_ping_monotonic), 2)
                if self._last_ping_monotonic is not None
                else None
            )
            ollama_warm = bool(
                self._last_ping_ok is True and age_sec is not None and age_sec < 1800.0
            )
            return {
                "ollama_warm": ollama_warm,
                "model": self.model,
                "keep_alive": self.keep_alive,
                "last_ping_ok": self._last_ping_ok,
                "last_ping_ms": self._last_ping_ms,
                "last_ping_age_sec": age_sec,
                "keepalive_pings": self._keepalive_count,
                "last_error": self._last_error,
                "background_active": bool(self._thread is not None and self._thread.is_alive()),
                "uptime_sec": round(max(0.0, now_m - self._started_monotonic), 2),
            }
