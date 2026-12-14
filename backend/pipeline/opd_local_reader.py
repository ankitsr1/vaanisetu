"""Optional authenticated loopback GPU reader."""

import os

import httpx

from backend.pipeline.opd_zero_row_rescue import profile
from backend.security.guard import is_safe_outbound_http_url

BASE = "http://127.0.0.1:11436"


def try_local_read(
    client: httpx.Client,
    encoded: str,
    prompt: str,
    budget: float,
    structured: bool,
    *,
    retry: bool = False,
) -> str | None:
    key = os.getenv("VAANISETU_OPD_READER_KEY")
    identity = os.getenv("VAANISETU_OPD_READER_ID")
    endpoint = BASE + "/v1/chat/completions"
    if not key or not identity or not is_safe_outbound_http_url(endpoint):
        return None
    auth = {"Authorization": "Bearer " + key}
    try:
        models = client.get(BASE + "/v1/models", headers=auth, timeout=min(1, budget))
        models.raise_for_status()
        if identity not in {m["id"] for m in models.json()["data"]}:
            return None
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None
    content = [{"type": "text", "text": prompt}]
    if encoded:
        content.insert(
            0, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}}
        )
    payload = {
        "model": identity,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "seed": 42,
        "max_tokens": 512 if retry else 420 if structured else 320,
    }
    if structured:
        payload["response_format"] = {"type": "json_object"}
    response = client.post(endpoint, json=payload, timeout=budget, headers=auth)
    response.raise_for_status()
    data = response.json()
    choices = data.get("choices", [])
    if stats := profile.get():
        stats.record(data)
        stats.truncated = bool(choices and choices[0].get("finish_reason") == "length")
    if not choices or choices[0].get("finish_reason") == "length":
        return ""
    answer = choices[0].get("message", {}).get("content")
    return answer[:32000] if isinstance(answer, str) else ""
