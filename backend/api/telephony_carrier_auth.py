"""Webhook authentication for the provider-facing telephony routes."""

from __future__ import annotations

import base64
import hmac
import os
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from fastapi import HTTPException, Request, WebSocket

_DOTENV_LOCK = threading.Lock()
_DOTENV_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "values": {}}


def _parse_dotenv_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip()
        if (
            len(clean_val) >= 2
            and clean_val[0] == clean_val[-1]
            and clean_val[0] in {"'", '"'}
        ):
            clean_val = clean_val[1:-1]
        if clean_key:
            parsed[clean_key] = clean_val
    return parsed


def get_runtime_env(name: str, default: str = "") -> str:
    """Read telephony env var with O(1) mtime-cached .env reload in local server mode."""
    if os.environ.get("VAANISETU_ALLOW_DOTENV_RELOAD") == "1":
        dotenv_target = Path(os.environ.get("VAANISETU_DOTENV_PATH", ".env"))
        try:
            st = dotenv_target.stat()
            with _DOTENV_LOCK:
                if (
                    str(dotenv_target) != _DOTENV_CACHE["path"]
                    or st.st_mtime != _DOTENV_CACHE["mtime"]
                ):
                    _DOTENV_CACHE["path"] = str(dotenv_target)
                    _DOTENV_CACHE["mtime"] = st.st_mtime
                    _DOTENV_CACHE["values"] = _parse_dotenv_file(dotenv_target)
                val = _DOTENV_CACHE["values"].get(name)
                if val is not None:
                    return str(val).strip()
        except OSError:
            pass
    return os.environ.get(name, default)


def has_trusted_webhook_header(request: Request) -> bool:
    key = get_runtime_env("VAANISETU_TELEPHONY_WEBHOOK_KEY", "").encode()
    if not key:
        return False
    supplied = request.headers.get("authorization", "").encode()
    basic = b"Basic " + base64.b64encode(b"vaanisetu:" + key)
    return hmac.compare_digest(supplied, b"Bearer " + key) or hmac.compare_digest(supplied, basic)


def verify_plivo_signature(
    connection: Request | WebSocket,
    origin: str,
    fields: dict[str, str] | None = None,
    *,
    max_skew_s: int = 300,
) -> str:
    tok = (
        get_runtime_env("VAANISETU_PLIVO_AUTH_TOKEN") or get_runtime_env("PLIVO_AUTH_TOKEN")
    ).strip()
    key = tok.encode()
    nonce = connection.headers.get("X-Plivo-Signature-V3-Nonce", "")
    ts_raw = connection.headers.get("X-Plivo-Signature-V3-Timestamp", "").strip()
    signatures = connection.headers.get("X-Plivo-Signature-V3", "")
    if not key or not 1 <= len(nonce) <= 128 or not 1 <= len(signatures) <= 512:
        return ""
    if ts_raw:
        try:
            ts_val = float(ts_raw)
        except ValueError:
            return ""
        if ts_val > 1e12:
            ts_val /= 1000.0
        if abs(time.time() - ts_val) > max_skew_s:
            return ""
    elif nonce.isdigit() and len(nonce) in (10, 13):
        nonce_ts = float(nonce) / (1000.0 if len(nonce) == 13 else 1.0)
        if abs(time.time() - nonce_ts) > max_skew_s:
            return ""

    origins = [origin]
    if isinstance(connection, WebSocket):
        if origin.startswith("wss://"):
            origins.append("https://" + origin[6:])
        elif origin.startswith("https://"):
            origins.append("wss://" + origin[8:])

    query = sorted(connection.query_params.items())
    query_str = "&".join(f"{name}={value}" for name, value in query)
    sorted_fields = (
        "".join(name + value for name, value in sorted(fields.items())) if fields else ""
    )

    candidate_inputs: list[str] = []
    for base_origin in origins:
        base_url = base_origin + connection.url.path
        full_url = f"{base_url}?{query_str}" if query else base_url
        if fields:
            candidate_inputs.append(f"{full_url}.{sorted_fields}.{nonce}")
            if not query:
                candidate_inputs.append(f"{base_url}?{sorted_fields}.{nonce}")
        else:
            candidate_inputs.append(f"{full_url}.{nonce}")

    expected_sigs = [
        base64.b64encode(hmac.digest(key, msg.encode(), "sha256")) for msg in candidate_inputs
    ]
    for supplied in signatures.split(","):
        sup_bytes = supplied.strip().encode()
        if any(hmac.compare_digest(sup_bytes, exp) for exp in expected_sigs):
            return nonce
    return ""


async def read_carrier_form(request: Request) -> dict[str, str]:
    if request.method != "POST":
        return {}
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 8192:
            raise HTTPException(413, "Carrier form exceeds 8 KiB")
        payload.extend(chunk)
    if not payload:
        return {}
    if (
        request.headers.get("content-type", "").split(";", 1)[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415, "Carrier form must be URL encoded")
    try:
        pairs = parse_qsl(payload.decode(), keep_blank_values=True, max_num_fields=64)
    except ValueError as exc:
        raise HTTPException(400, "Invalid carrier form") from exc
    if len(pairs) != len(dict(pairs)):
        raise HTTPException(400, "Duplicate carrier form parameter")
    return dict(pairs)
