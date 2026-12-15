"""Tests for VaaniSetu GPU .bat launchers (start/stop/restart) & service verifier."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime
from scripts import verify_gpu_services

ROOT_DIR = Path(__file__).resolve().parents[1]
BAT_FILES = (
    ROOT_DIR / "start_vaanisetu_gpu.bat",
    ROOT_DIR / "stop_vaanisetu_gpu.bat",
    ROOT_DIR / "restart_vaanisetu_gpu.bat",
)


@pytest.mark.parametrize("bat_path", BAT_FILES, ids=lambda p: p.name)
def test_gpu_bat_scripts_crlf_and_hardening(bat_path: Path) -> None:
    assert bat_path.is_file()
    raw = bat_path.read_bytes()
    assert b"\r\n" in raw, f"{bat_path.name} MUST contain CRLF line endings"
    stripped = raw.replace(b"\r\n", b"")
    assert b"\n" not in stripped, f"{bat_path.name} MUST NOT contain bare Unix LF"

    text = raw.decode("utf-8")
    lines = [line.rstrip("\r") for line in text.splitlines()]
    assert lines[0] == "@echo off"
    assert lines[1] == "setlocal EnableExtensions EnableDelayedExpansion"
    assert lines[2] == 'cd /d "%~dp0"'
    assert lines[3] == "chcp 65001 >nul"
    assert not any(line.lstrip().startswith("::") for line in lines), "Ban :: labels in .bat"
    assert "!ERRORLEVEL!" in text


def test_start_vaanisetu_gpu_bat_dry_run_and_help_under_cmd() -> None:
    if os.name != "nt":
        return
    start_bat = ROOT_DIR / "start_vaanisetu_gpu.bat"
    proc = subprocess.run(
        ["cmd.exe", "/d", "/c", str(start_bat), "--dry-run"],  # noqa: S603, S607
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "Dry-Run Prerequisite Check" in proc.stdout
    assert "--restart" in proc.stdout and "--stop" in proc.stdout

    help_proc = subprocess.run(
        ["cmd.exe", "/d", "/c", str(start_bat), "--help"],  # noqa: S603, S607
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert help_proc.returncode == 0
    assert "--restart" in help_proc.stdout and "--stop" in help_proc.stdout

    for script_name, args, expected_rc in (
        ("start_vaanisetu_gpu.bat", ["--definitely-invalid-flag"], 2),
        ("start_vaanisetu_gpu.bat", ["--restart", "--invalid-subflag"], 2),
        ("stop_vaanisetu_gpu.bat", ["--help"], 0),
        ("stop_vaanisetu_gpu.bat", ["--invalid-flag"], 2),
        ("restart_vaanisetu_gpu.bat", ["--help"], 0),
        ("restart_vaanisetu_gpu.bat", ["--invalid-flag"], 2),
    ):
        res = subprocess.run(
            ["cmd.exe", "/d", "/c", str(ROOT_DIR / script_name), *args],  # noqa: S603, S607
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert res.returncode == expected_rc, f"{script_name} {args}: {res.stdout} {res.stderr}"


def test_wait_for_services_fails_fast_when_launcher_pid_exits(monkeypatch) -> None:
    monkeypatch.setattr(
        verify_gpu_services,
        "_fetch_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("Connection refused")),
    )
    monkeypatch.setattr(verify_gpu_services, "_is_pid_running", lambda _pid: False)
    with pytest.raises(RuntimeError, match="Background launcher PID 999999 exited"):
        verify_gpu_services.wait_for_services_ready(
            timeout_sec=30.0,
            check_kv=False,
            launcher_pid=999999,
        )


def test_verify_gpu_services_checks_all_endpoints(monkeypatch) -> None:
    app = create_app(runtime=build_mock_runtime())

    with TestClient(app) as client:

        def _fake_fetch_json(
            url: str, *, timeout: float = 15.0, headers=None, include_origin: bool = True
        ):
            if "11434/api/tags" in url:
                assert include_origin is False
                return 200, {"models": [{"name": "glm-ocr:q8_0"}]}
            if "runtime-config.json" in url:
                return 200, {
                    "backend_ws_url": "wss://demo-host.trycloudflare.com",
                    "updated_at": datetime.now(tz=UTC).isoformat(),
                    "source": "cloudflare_kv",
                }
            if url.startswith("https://demo-host.trycloudflare.com/health"):
                return 200, {"status": "ok", "platform_version": "2.2.0"}
            path = "/" + url.split(":8000/", 1)[1]
            r = client.get(path, headers={"Origin": "https://vaanisetu.pages.dev"})
            return r.status_code, json.loads(r.text)

        monkeypatch.setattr(verify_gpu_services, "_fetch_json", _fake_fetch_json)
        report = verify_gpu_services.verify_all_gpu_services(
            base_url="http://127.0.0.1:8000",
            check_kv=True,
            check_ws=False,
            require_cuda=False,
        )
        assert report["ok"] is True
        assert report["ollama"]["reachable"] is True
        assert report["ollama"]["models"] == ["glm-ocr:q8_0"]
        assert report["endpoints"]["health_ok"] is True
        assert report["endpoints"]["languages_count"] >= 23
        assert report["endpoints"]["edge_packs"] == 17
        assert report["tunnel_health"]["status"] == "ok"


def test_accepts_route_published_while_backend_is_warming(monkeypatch) -> None:
    started = datetime.now(tz=UTC)
    current = started

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current

    def fetch(url, **kwargs):
        nonlocal current
        if url.endswith("/warmup"):
            current += timedelta(seconds=45)
        if "runtime-config" in url:
            return 200, {"backend_ws_url": "wss://example.test", "updated_at": started.isoformat()}
        return 200, {"status": "ok"}

    monkeypatch.setattr(verify_gpu_services, "datetime", Clock)
    monkeypatch.setattr(verify_gpu_services, "_fetch_json", fetch)
    assert verify_gpu_services.wait_for_services_ready()["health"]["status"] == "ok"


def test_wait_for_services_rejects_stale_kv_timestamp(monkeypatch) -> None:
    stale_ts = (datetime.now(tz=UTC) - timedelta(hours=2)).isoformat()

    def _stale_fetch(url: str, *, timeout: float = 15.0, headers=None, include_origin: bool = True):
        if url.endswith("/health"):
            return 200, {"status": "ok"}
        if url.endswith("/warmup"):
            return 200, {"status": "ready"}
        if "runtime-config.json" in url:
            return 200, {
                "backend_ws_url": "wss://old-stale.trycloudflare.com",
                "updated_at": stale_ts,
            }
        raise AssertionError(f"Should not probe stale tunnel {url}")

    monkeypatch.setattr(verify_gpu_services, "_fetch_json", _stale_fetch)
    with pytest.raises(TimeoutError, match="Cloudflare KV/Tunnel"):
        verify_gpu_services.wait_for_services_ready(timeout_sec=1.5, check_kv=True)


def test_named_tunnel_converges_without_15s_stale_kv_and_scripts_hardened(monkeypatch) -> None:
    older_ts = (datetime.now(tz=UTC) - timedelta(hours=12)).isoformat()

    def _named_fetch(url: str, *, timeout: float = 15.0, headers=None, include_origin: bool = True):
        if url.endswith(":8000/health") or url == "http://127.0.0.1:8000/health":
            return 200, {"status": "ok"}
        if url.endswith("/warmup"):
            return 200, {"status": "ready"}
        if "runtime-config.json" in url:
            return 200, {
                "backend_ws_url": "wss://api.quantummindnetwork.com",
                "updated_at": older_ts,
                "ephemeral_tunnel": False,
                "source": "cloudflare_kv",
            }
        if url == "https://api.quantummindnetwork.com/health":
            return 200, {"status": "ok", "platform_version": "2.2.0"}
        raise AssertionError(f"Unexpected URL probed: {url}")

    monkeypatch.setattr(verify_gpu_services, "_fetch_json", _named_fetch)
    res = verify_gpu_services.wait_for_services_ready(timeout_sec=2.0, check_kv=True)
    assert res["runtime_config"]["ephemeral_tunnel"] is False

    setup_ps1 = (ROOT_DIR / "scripts" / "setup_named_tunnel.ps1").read_text(encoding="utf-8")
    assert "cloudflared tunnel route dns" in setup_ps1
    assert "vaanisetu-rtx" in setup_ps1
    assert "Find-CloudflareActiveZones" in setup_ps1
    assert "-AutoZone" in setup_ps1
    if sys.platform == "win32":
        ps_res = subprocess.run(  # noqa: S603
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT_DIR / "scripts" / "setup_named_tunnel.ps1"),
                "-AutoZone",
                "-DryRun",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        assert ps_res.returncode == 0
        assert "[VaaniSetu Tunnel Setup]" in ps_res.stdout

    vc_ps1 = (ROOT_DIR / "scripts" / "start_vc_demo.ps1").read_text(encoding="utf-8")
    assert "Wait-TunnelHealthy" in vc_ps1
    assert "CLOUDFLARED_TUNNEL_TOKEN" in vc_ps1
    assert "Start-CloudflareTunnelManaged" in vc_ps1
    assert "Start-VaaniBackendPair" in vc_ps1
    assert "OLLAMA_MAX_LOADED_MODELS" in vc_ps1
    assert "-and ($null -eq $cfProc -or -not $cfProc.HasExited)" not in vc_ps1

    start_bat_txt = (ROOT_DIR / "start_vaanisetu_gpu.bat").read_text(encoding="utf-8")
    assert "--timeout 240" in start_bat_txt
    assert "11436" in start_bat_txt
    assert "OLLAMA_MAX_LOADED_MODELS=1" in start_bat_txt
    restart_bat_txt = (ROOT_DIR / "restart_vaanisetu_gpu.bat").read_text(encoding="utf-8")
    assert "--local" in restart_bat_txt
