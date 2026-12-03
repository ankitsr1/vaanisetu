"""Opt-in text-only RL preference feedback API for future DPO/GRPO fine-tuning."""

from __future__ import annotations

import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter

DEFAULT_FEEDBACK_LOG_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "feedback" / "preferences.jsonl"
)
MAX_FEEDBACK_FILE_BYTES = 5 * 1024 * 1024  # Rotate at 5 MiB

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
_AUDIO_B64_PREFIXES = ("data:audio/", "RIFF", "OggS", "fLaC")


def _reject_pii_and_audio(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if any(cleaned.startswith(prefix) for prefix in _AUDIO_B64_PREFIXES):
        raise ValueError(f"Audio payloads are forbidden in text feedback field {field_name!r}")
    if _EMAIL_RE.search(cleaned) or _PHONE_RE.search(cleaned):
        raise ValueError(
            f"PII (email or phone number) is forbidden in text feedback field {field_name!r}"
        )
    return cleaned


class PreferenceFeedbackRequest(BaseModel):
    """Strictly text-only RL preference tuple; rejects extra PII/audio fields."""

    model_config = ConfigDict(extra="forbid")

    src_lang: str = Field(..., min_length=2, max_length=16)
    tgt_lang: str = Field(..., min_length=2, max_length=16)
    asr_text: str = Field(..., min_length=1, max_length=1000)
    mt_text: str = Field(..., min_length=1, max_length=1000)
    rating: Literal["up", "down"]
    corrected_mt_text: str | None = Field(default=None, max_length=1000)
    engine_tier: str = Field(default="CLOUD_STREAMING", max_length=40)
    tone: str = Field(default="neutral", max_length=20)

    @field_validator("asr_text", "mt_text")
    @classmethod
    def _validate_texts(cls, v: str, info: Any) -> str:
        return _reject_pii_and_audio(v, str(info.field_name))

    @field_validator("corrected_mt_text")
    @classmethod
    def _validate_correction(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = _reject_pii_and_audio(v, "corrected_mt_text")
        return cleaned or None


class FeedbackStore:
    """Thread-safe rotating JSONL writer for anonymized preference tuples."""

    def __init__(
        self,
        log_path: Path | None = None,
        *,
        max_bytes: int = MAX_FEEDBACK_FILE_BYTES,
    ) -> None:
        self.log_path = log_path or DEFAULT_FEEDBACK_LOG_PATH
        self.max_bytes = max_bytes
        self._lock = threading.Lock()

    def append(self, payload: PreferenceFeedbackRequest) -> dict[str, Any]:
        """Write one validated JSONL record, rotating active file safely at max_bytes."""
        record = {
            "ts": datetime.now(tz=UTC).isoformat(),
            "src_lang": payload.src_lang.strip().lower(),
            "tgt_lang": payload.tgt_lang.strip().lower(),
            "asr_text": payload.asr_text,
            "mt_text": payload.mt_text,
            "rating": payload.rating,
            "corrected_mt_text": payload.corrected_mt_text,
            "engine_tier": payload.engine_tier.strip(),
            "tone": payload.tone.strip().lower(),
        }
        import json  # noqa: PLC0415

        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self._lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            if self.log_path.is_file() and self.log_path.stat().st_size >= self.max_bytes:
                rotated = self.log_path.with_name(
                    f"preferences-{datetime.now(tz=UTC).strftime('%Y%m%d%H%M%S')}.jsonl"
                )
                os.replace(self.log_path, rotated)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        return record


def create_feedback_router(
    *,
    store: FeedbackStore | None = None,
    security_policy: SecurityPolicy | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> APIRouter:
    """Create FastAPI router exposing POST /v1/feedback/preference."""
    router = APIRouter(prefix="/v1/feedback", tags=["feedback"])
    shared_store = store or FeedbackStore()
    shared_sec = security_policy or SecurityPolicy()
    shared_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=30, window_seconds=60.0)

    @router.post("/preference")
    async def post_preference_feedback(
        req: PreferenceFeedbackRequest,
        request: Request,
    ) -> dict[str, Any]:
        if not shared_sec.validate_http_key(request):
            raise HTTPException(status_code=401, detail="Invalid or missing S2S API key")
        client_ip = request.client.host if request.client else "unknown"
        if not shared_rl.allow(client_ip):
            raise HTTPException(status_code=429, detail="Feedback rate limit exceeded")
        saved = shared_store.append(req)
        return {
            "status": "recorded",
            "zero_audio_stored": True,
            "zero_pii": True,
            "src_lang": saved["src_lang"],
            "tgt_lang": saved["tgt_lang"],
            "rating": saved["rating"],
        }

    return router
