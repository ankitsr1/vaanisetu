"""Secure Plivo Live Call Transfer & HMAC Call-Scoped Live Transcript Tokens."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from xml.sax.saxutils import escape

import httpx

from backend.api.telephony_carrier_auth import get_runtime_env

_INDIAN_E164_RE = re.compile(r"^\+91[6-9]\d{9}$|^\+91\d{10}$")


def _token_secret() -> bytes:
    secret = (
        get_runtime_env("VAANISETU_TELEPHONY_TOKEN_SECRET")
        or get_runtime_env("VAANISETU_PLIVO_AUTH_TOKEN")
        or get_runtime_env("PLIVO_AUTH_TOKEN")
        or get_runtime_env("VAANISETU_TELEPHONY_WEBHOOK_KEY")
        or "local-dev"
    )
    return secret.encode("utf-8")


def issue_call_transcript_token(call_id: str, ttl_s: int = 900) -> str:
    """O(1) HMAC-SHA256 token scoped strictly to one call_id with short expiry."""
    exp = int(time.time()) + ttl_s
    msg = f"{call_id}:{exp}".encode()
    sig = hmac.new(_token_secret(), msg, hashlib.sha256).hexdigest()[:32]
    return f"{exp}.{sig}"


def verify_call_transcript_token(call_id: str, token: str) -> bool:
    """O(1) constant-time verification preventing IDOR transcript eavesdropping."""
    if not token or "." not in token or not call_id:
        return False
    exp_s, sig = token.split(".", 1)
    if not exp_s.isdigit() or int(exp_s) < int(time.time()):
        return False
    expected = hmac.new(
        _token_secret(), f"{call_id}:{exp_s}".encode(), hashlib.sha256
    ).hexdigest()[:32]
    return hmac.compare_digest(sig, expected)


def build_safe_plivo_transfer_xml() -> str:
    """Build Plivo XML transferring active call ONLY to server-allowlisted human agent.

    NEVER accepts destination numbers from client/LLM input (prevents CWE-20 toll fraud).
    """
    caller_id = get_runtime_env("PLIVO_FROM_NUMBER", "+918064342356").strip()
    human_agent = get_runtime_env("VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER", "").strip()
    if not _INDIAN_E164_RE.match(human_agent):
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Speak>All specialist agents are currently busy. "
            "Our team will call you back shortly.</Speak></Response>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Response><Dial callerId="{escape(caller_id)}" timeout="25">'
        f"<Number>{escape(human_agent)}</Number>"
        "</Dial></Response>"
    )


async def trigger_plivo_live_transfer(call_uuid: str, transfer_xml_url: str) -> bool:
    """Redirect an in-progress Plivo call directly to the human agent transfer XML."""
    auth_id = get_runtime_env("PLIVO_AUTH_ID", "").strip()
    auth_token = (
        get_runtime_env("VAANISETU_PLIVO_AUTH_TOKEN") or get_runtime_env("PLIVO_AUTH_TOKEN") or ""
    ).strip()
    if not auth_id or not auth_token or not call_uuid:
        return False
    url = f"https://api.plivo.com/v1/Account/{auth_id}/Call/{call_uuid}/"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                url,
                auth=(auth_id, auth_token),
                json={"legs": "aleg", "aleg_url": transfer_xml_url, "aleg_method": "POST"},
            )
        return resp.status_code in (200, 201, 202)
    except httpx.HTTPError:
        return False
