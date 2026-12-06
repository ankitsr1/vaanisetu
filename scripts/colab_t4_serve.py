"""One-command Google Colab Free T4 GPU backup launcher for VaaniSetu.

Usage inside a Colab T4 notebook cell (paired interactively or via colab-proxy-mcp):
  !git clone --depth 1 https://github.com/ankitsr1/vaanisetu.git /content/vaanisetu
  !python /content/vaanisetu/scripts/colab_t4_serve.py

Optional automatic Cloudflare KV sync (keeps https://vaanisetu.pages.dev/ pointed at Colab
without editing any URL manually):
  Store CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in Colab Secrets (`google.colab.userdata`)
  or environment variables before running.

Note: Google Colab Free T4 runtimes have 16 GB VRAM and disconnect automatically after
browser inactivity (~60-90 min) or 12h max runtime; use Modal (`deploy/modal_app.py`) for
unattended 24/7 cloud hosting.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

CLOUDFLARE_KV_NAMESPACE_ID = "3221229a1b084f6eb2fe9ca437fc77d3"
DEFAULT_CACHE_ROOT = Path("/content/drive/MyDrive/VaaniSetu_S2S/cache")
FALLBACK_CACHE_ROOT = Path("/content/vaanisetu_cache")
TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)


def _get_secret(key: str) -> str:
    env_val = os.environ.get(key, "").strip()
    if env_val:
        return env_val
    try:
        from google.colab import userdata  # type: ignore[import-not-found]

        val = userdata.get(key)
        return str(val).strip() if val else ""
    except Exception:  # noqa: BLE001
        return ""


def mount_drive_cache_dir() -> Path:
    """Mount Google Drive inside Colab when available and return persistent cache root."""
    drive_root = Path("/content/drive/MyDrive")
    if not drive_root.exists():
        try:
            from google.colab import drive  # type: ignore[import-not-found]

            drive.mount("/content/drive")
        except Exception:  # noqa: BLE001
            FALLBACK_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
            return FALLBACK_CACHE_ROOT
    target = DEFAULT_CACHE_ROOT if drive_root.exists() else FALLBACK_CACHE_ROOT
    target.mkdir(parents=True, exist_ok=True)
    return target


def publish_kv_backend_url(
    ws_url: str,
    *,
    account_id: str,
    api_token: str,
    namespace_id: str = CLOUDFLARE_KV_NAMESPACE_ID,
) -> bool:
    """Publish active WebSocket URL directly into Cloudflare KV via REST API."""
    if not account_id.strip() or not api_token.strip():
        return False
    base = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id.strip()}"
        f"/storage/kv/namespaces/{namespace_id.strip()}/values"
    )
    entries = {
        "active_backend_ws": ws_url.strip(),
        "active_backend_updated_at": datetime.now(UTC).isoformat(),
    }
    for key, value in entries.items():
        req = urllib.request.Request(
            f"{base}/{key}",
            data=value.encode("utf-8"),
            method="PUT",
            headers={
                "Authorization": f"Bearer {api_token.strip()}",
                "Content-Type": "text/plain; charset=utf-8",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            if not payload.get("success", False):
                return False
    return True


def _ensure_cloudflared_binary() -> str:
    existing = shutil.which("cloudflared")
    if existing:
        return existing
    target = Path("/usr/local/bin/cloudflared")
    url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
    urllib.request.urlretrieve(url, target)
    target.chmod(0o755)
    return str(target)


def main() -> int:
    cache_dir = mount_drive_cache_dir()
    os.environ["HF_HOME"] = str(cache_dir / "hf_cache")
    os.environ["HF_HUB_CACHE"] = str(cache_dir / "hf_cache" / "hub")
    os.environ["HF_DATASETS_CACHE"] = str(cache_dir / "hf_cache" / "datasets")
    os.environ["TORCH_HOME"] = str(cache_dir / "torch")
    os.environ["VAANISETU_CACHE_DIR"] = str(cache_dir)
    os.environ["VAANISETU_PROFILE"] = "local_rtx_8gb"
    os.environ["VAANISETU_LICENSE_MODE"] = "commercial_clean"
    os.environ["VAANISETU_DEVICE"] = "cuda"
    hf_token = _get_secret("HF_TOKEN")
    if hf_token:
        os.environ["HF_TOKEN"] = hf_token

    repo_root = Path(__file__).resolve().parents[1]
    cloudflared = _ensure_cloudflared_binary()
    log_path = Path("/tmp/vaanisetu_colab_tunnel.log")
    log_path.unlink(missing_ok=True)

    uvicorn_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(repo_root),
        stdin=subprocess.DEVNULL,
    )
    tunnel_file = log_path.open("wb")
    cf_proc = subprocess.Popen(
        [cloudflared, "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000"],
        stdin=subprocess.DEVNULL,
        stdout=tunnel_file,
        stderr=subprocess.STDOUT,
    )

    try:
        public_https = ""
        for _ in range(90):
            if log_path.is_file():
                text = log_path.read_text(encoding="utf-8", errors="ignore")
                match = TRYCLOUDFLARE_RE.search(text)
                if match:
                    public_https = match.group(0).rstrip("/")
                    break
            time.sleep(0.5)
        if not public_https:
            raise RuntimeError("Timed out obtaining trycloudflare.com URL in Colab")

        ws_url = re.sub(r"^https://", "wss://", public_https, flags=re.IGNORECASE)
        synced = publish_kv_backend_url(
            ws_url,
            account_id=_get_secret("CLOUDFLARE_ACCOUNT_ID"),
            api_token=_get_secret("CLOUDFLARE_API_TOKEN"),
        )
        print(f"VaaniSetu Colab T4 Backend : {public_https}")
        print(f"Permanent Investor Site    : https://vaanisetu.pages.dev/ (KV synced={synced})")
        print(f"Direct Fallback Link       : https://vaanisetu.pages.dev/?backend={ws_url}")
        while uvicorn_proc.poll() is None and cf_proc.poll() is None:
            time.sleep(2)
    finally:
        tunnel_file.close()
        for proc in (cf_proc, uvicorn_proc):
            if proc.poll() is None:
                proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
