"""Webhook authentication for the provider-facing telephony routes."""

from __future__ import annotations

import base64
import hmac
import os
import time
from urllib.parse import parse_qsl

from fastapi import HTTPException, Request, WebSocket


def has_trusted_webhook_header(request: Request) -> bool:
    key = os.environ.get("VAANISETU_TELEPHONY_WEBHOOK_KEY", "").encode()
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
    key = os.environ.get("VAANISETU_PLIVO_AUTH_TOKEN", "").encode()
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
    canonical = origin + connection.url.path
    query = sorted(connection.query_params.items())
    if query or fields:
        canonical += "?" + "&".join(f"{name}={value}" for name, value in query)
    if fields:
        if query:
            canonical += "."
        canonical += "".join(name + value for name, value in sorted(fields.items()))
    expected = base64.b64encode(hmac.digest(key, (canonical + "." + nonce).encode(), "sha256"))
    if any(
        hmac.compare_digest(value.strip().encode(), expected) for value in signatures.split(",")
    ):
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
