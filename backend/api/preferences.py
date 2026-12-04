"""Persistent per-client speech & 3D UI preferences (/api/v1/user/speech-preferences)."""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.register_agent import ASRMode, RegisterToneAdapter
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter
from backend.storage.sqlite_store import VaaniStateStore

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
ALLOWED_PERSONAS = frozenset({"auto", "charvi", "satvik", "arjun", "meera", "dev"})


class SpeechPreferencesPayload(BaseModel):
    """Strict schema for user speech & Web UI preferences (mobile-ready v1 contract)."""

    model_config = ConfigDict(extra="forbid")

    default_output_lang: str = Field(default="hi", min_length=2, max_length=24)
    hometown_label: str = Field(default="Kanpur", max_length=64)
    voice_persona: str = Field(default="auto", max_length=32)
    pitch: float = Field(default=0.0, ge=-0.5, le=0.5)
    pace: float = Field(default=1.0, ge=0.75, le=1.35)
    asr_mode: str = Field(default="translate", max_length=24)
    domain: str = Field(default="general", max_length=24)
    tone: str = Field(default="neutral", max_length=24)
    visuals_3d_mode: str = Field(default="on", max_length=16)
    prefs_schema_version: int = Field(default=2, ge=1, le=10)


class PreferencesStore:
    """Thread-safe ephemeral + client-scoped preference store (0 audio stored)."""

    def __init__(
        self,
        *,
        resolver: HometownResolver | None = None,
        state_store: VaaniStateStore | None = None,
    ) -> None:
        self._resolver = resolver or HometownResolver()
        self._tone = RegisterToneAdapter()
        self._lock = threading.Lock()
        self._state_store = state_store
        self._items: dict[str, dict[str, Any]] = {}

    @staticmethod
    def default_prefs() -> dict[str, Any]:
        return {
            "default_output_lang": "hi",
            "hometown_label": "Kanpur",
            "voice_persona": "auto",
            "pitch": 0.0,
            "pace": 1.0,
            "asr_mode": ASRMode.TRANSLATE.value,
            "domain": "general",
            "tone": "neutral",
            "visuals_3d_mode": "on",
            "prefs_schema_version": 2,
            "updated_at": datetime.now(UTC).isoformat(),
            "zero_disk_audio": True,
        }

    @staticmethod
    def _migrate_v1_record(record: dict[str, Any]) -> dict[str, Any]:
        migrated = dict(record)
        ver = int(migrated.get("prefs_schema_version") or 1)
        if ver < 2:
            if migrated.get("asr_mode") == ASRMode.TRANSCRIBE.value:
                migrated["asr_mode"] = ASRMode.TRANSLATE.value
            migrated["prefs_schema_version"] = 2
        return migrated

    def get(self, client_id: str) -> dict[str, Any]:
        with self._lock:
            existing = self._items.get(client_id)
            if existing is not None:
                return self._migrate_v1_record(existing)
        if self._state_store is not None:
            persisted = self._state_store.get_preference(client_id)
            if persisted is not None:
                migrated = self._migrate_v1_record(persisted)
                with self._lock:
                    self._items[client_id] = migrated
                return dict(migrated)
        return self.default_prefs()

    def update(self, client_id: str, payload: SpeechPreferencesPayload) -> dict[str, Any]:
        match = self._resolver.resolve(payload.default_output_lang)
        persona = payload.voice_persona.strip().lower()
        if persona not in ALLOWED_PERSONAS:
            raise ValueError(
                f"Unsupported voice_persona {payload.voice_persona!r}; "
                f"expected one of {sorted(ALLOWED_PERSONAS)}"
            )
        asr_mode = self._tone.parse_asr_mode(payload.asr_mode).value
        domain = self._tone.parse_domain(payload.domain).value
        tone = self._tone.parse_tone(payload.tone).value
        visuals = payload.visuals_3d_mode.strip().lower()
        if visuals not in {"on", "lite"}:
            raise ValueError("visuals_3d_mode must be 'on' or 'lite'")

        clean = {
            "client_id": client_id,
            "default_output_lang": match.language.code,
            "default_output_lang_name": match.language.name,
            "hometown_label": payload.hometown_label.strip() or match.language.name,
            "voice_persona": persona,
            "pitch": round(float(payload.pitch), 2),
            "pace": round(float(payload.pace), 2),
            "asr_mode": asr_mode,
            "domain": domain,
            "tone": tone,
            "visuals_3d_mode": visuals,
            "prefs_schema_version": 2,
            "updated_at": datetime.now(UTC).isoformat(),
            "zero_disk_audio": True,
        }
        with self._lock:
            self._items[client_id] = clean
        if self._state_store is not None:
            self._state_store.put_preference(client_id, clean)
        return dict(clean)


def create_preferences_router(
    *,
    store: PreferencesStore | None = None,
    resolver: HometownResolver | None = None,
    security_policy: SecurityPolicy | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> APIRouter:
    """Create FastAPI router exposing /api/v1/user/speech-preferences."""
    shared_resolver = resolver or HometownResolver()
    shared_store = store or PreferencesStore(resolver=shared_resolver)
    shared_sec = security_policy or SecurityPolicy()
    pref_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)

    router = APIRouter(prefix="/api/v1/user", tags=["user-preferences"])

    def _client_key(request: Request) -> str:
        origin = request.headers.get("origin")
        if origin and not shared_sec.is_origin_allowed(origin):
            raise HTTPException(status_code=403, detail=f"Forbidden HTTP Origin: {origin!r}")
        if not shared_sec.validate_http_key(request):
            raise HTTPException(status_code=401, detail="Invalid or missing S2S API key")
        client_ip = shared_sec.extract_client_ip(request)
        if not pref_rl.allow(f"pref:{client_ip}"):
            raise HTTPException(status_code=429, detail="Preferences rate limit exceeded")
        raw_cid = request.headers.get("X-VaaniSetu-Client-Id", "default").strip()
        if not _CLIENT_ID_RE.fullmatch(raw_cid):
            return "default"
        return raw_cid

    @router.get("/speech-preferences")
    async def get_speech_preferences(request: Request) -> dict[str, Any]:
        cid = _client_key(request)
        out = shared_store.get(cid)
        out["client_id"] = cid
        return out

    @router.put("/speech-preferences")
    async def put_speech_preferences(
        request: Request, payload: SpeechPreferencesPayload
    ) -> dict[str, Any]:
        cid = _client_key(request)
        try:
            return shared_store.update(cid, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router
