"""Stateless RAM-only Multi-Speaker QR Bridge Rooms (POST /api/v1/rooms + WS fan-out)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownMatch, HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.audio_ingest import encode_pcm16_to_wav_bytes
from backend.pipeline.register_agent import normalize_indian_asr_text
from backend.security.guard import (
    MAX_WS_TEXT_FRAME_BYTES,
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
)
from backend.security.ip_stealth import sanitize_public_error

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_RE = re.compile(r"^VS-[A-Z2-9]{4}$")
MAX_ACTIVE_ROOMS = 256
MAX_ROOM_SEATS = 8
ROOM_TTL_SEC = 1800.0
MAX_HISTORY_TURNS = 24
MAX_TURN_CHARS = 1000
MAX_ROOM_TURN_CHARS = MAX_TURN_CHARS
MAX_PCM_BUFFER_BYTES = 2 * 1024 * 1024  # 2 MiB transient RAM buffer per spoken turn


class CreateRoomRequest(BaseModel):
    """Validated room creation payload (strict extra='forbid')."""

    model_config = ConfigDict(extra="forbid")

    host_name: str = Field(default="Host", min_length=1, max_length=48)
    host_lang: str = Field(default="hi", min_length=2, max_length=32)
    hometown: str = Field(default="", max_length=64)
    title: str = Field(default="Live Bridge Room", min_length=1, max_length=80)


@dataclass
class RoomParticipant:
    """Active connected WebSocket participant inside a RAM-only Bridge Room."""

    participant_id: str
    name: str
    lang_code: str
    lang_name: str
    native_name: str
    flores_code: str
    speaker: str
    ws: WebSocket
    joined_at: float = field(default_factory=time.monotonic)


@dataclass
class BridgeRoomState:
    """In-memory state for a single live multilingual QR Bridge Room (0 B persisted)."""

    room_code: str
    title: str
    created_monotonic: float
    last_activity_monotonic: float
    participants: dict[str, RoomParticipant] = field(default_factory=dict)
    turns: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=MAX_HISTORY_TURNS))
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        ttl_remaining = max(0.0, ROOM_TTL_SEC - (ts - self.last_activity_monotonic))
        return {
            "room_code": self.room_code,
            "title": self.title,
            "seat_count": len(self.participants),
            "max_seats": MAX_ROOM_SEATS,
            "ttl_remaining_sec": round(ttl_remaining, 1),
            "zero_disk_audio": True,
            "participants": [
                {
                    "id": p.participant_id,
                    "name": p.name,
                    "lang": p.lang_code,
                    "lang_name": p.lang_name,
                    "native_name": p.native_name,
                }
                for p in self.participants.values()
            ],
            "recent_turns_count": len(self.turns),
        }


class BridgeRoomRegistry:
    """Bounded O(1) TTL/LRU in-memory store for active Bridge Rooms."""

    def __init__(
        self,
        *,
        max_rooms: int = MAX_ACTIVE_ROOMS,
        ttl_sec: float = ROOM_TTL_SEC,
        max_seats: int = MAX_ROOM_SEATS,
    ) -> None:
        self.max_rooms = max_rooms
        self.ttl_sec = ttl_sec
        self.max_seats = max_seats
        self._rooms: OrderedDict[str, BridgeRoomState] = OrderedDict()

    @staticmethod
    def normalize_code(raw_code: str) -> str:
        clean = str(raw_code or "").strip().upper()
        if not ROOM_CODE_RE.match(clean):
            raise ValueError(f"Invalid room code {raw_code!r}")
        return clean

    def _evict_expired(self, now: float) -> None:
        expired = [
            code
            for code, room in self._rooms.items()
            if (now - room.last_activity_monotonic) > self.ttl_sec and not room.participants
        ]
        for code in expired:
            del self._rooms[code]

    def _new_code(self) -> str:
        for _ in range(32):
            suffix = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(4))
            candidate = f"VS-{suffix}"
            if candidate not in self._rooms:
                return candidate
        raise RuntimeError("Unable to allocate unique room code")

    def create_room(self, *, title: str) -> BridgeRoomState:
        now = time.monotonic()
        self._evict_expired(now)
        if len(self._rooms) >= self.max_rooms:
            # Prefer evicting an idle empty room first before popping oldest
            idle_code = next(
                (c for c, r in self._rooms.items() if not r.participants),
                None,
            )
            if idle_code is not None:
                del self._rooms[idle_code]
            else:
                raise RuntimeError(
                    "All bridge room slots currently have active participants; retry shortly."
                )
        code = self._new_code()
        room = BridgeRoomState(
            room_code=code,
            title=title.strip()[:80] or "Live Bridge Room",
            created_monotonic=now,
            last_activity_monotonic=now,
        )
        self._rooms[code] = room
        return room

    def get_room(self, raw_code: str) -> BridgeRoomState | None:
        try:
            code = self.normalize_code(raw_code)
        except ValueError:
            return None
        now = time.monotonic()
        self._evict_expired(now)
        room = self._rooms.get(code)
        if room is not None:
            self._rooms.move_to_end(code)
        return room


def _resolve_participant_match(
    resolver: HometownResolver, *, lang: str | None, hometown: str | None
) -> HometownMatch:
    query = (hometown or "").strip() or (lang or "").strip() or "hi"
    return resolver.resolve(query)


logger = logging.getLogger(__name__)


def _resolve_src_flores(
    resolver: HometownResolver, src_lang: str, fallback_match: HometownMatch
) -> tuple[str, str]:
    clean = (src_lang or "auto").strip().lower()
    if clean and clean != "auto":
        try:
            matched = resolver.resolve(clean)
            return matched.language.code, matched.language.flores_code
        except ValueError as exc:
            logger.debug("Fallback source lang used for %r: %s", clean, exc)
    return fallback_match.language.code, fallback_match.language.flores_code


def create_bridge_rooms_router(
    *,
    runtime_getter: Callable[[], Any],
    gateway: InferenceGateway,
    resolver: HometownResolver,
    security_policy: SecurityPolicy,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
    registry: BridgeRoomRegistry | None = None,
    session_guard: SessionAdmissionGuard | None = None,
) -> APIRouter:
    """Build RAM-only Multi-Speaker QR Bridge Room REST + WebSocket router."""
    router = APIRouter(tags=["bridge-rooms"])
    room_registry = registry or BridgeRoomRegistry()
    room_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=60, window_seconds=60.0)
    room_ws_guard = session_guard or SessionAdmissionGuard(
        max_sessions=128, max_per_ip=MAX_ROOM_SEATS
    )
    shared_gpu_sem = gpu_semaphore or asyncio.Semaphore(1)
    bridge_tts_concurrency = max(
        1, min(4, int(os.environ.get("VAANISETU_BRIDGE_TTS_CONCURRENCY", "2")))
    )
    tts_fanout_sem = asyncio.Semaphore(bridge_tts_concurrency)

    @router.post("/api/v1/rooms")
    async def create_room(payload: CreateRoomRequest, request: Request) -> dict[str, Any]:
        security_policy.enforce_http_guard(
            request,
            rate_limiter=room_rl,
            key_prefix="room-create",
            rate_detail="Room creation rate limit exceeded",
        )

        try:
            host_match = _resolve_participant_match(
                resolver, lang=payload.host_lang, hometown=payload.hometown
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=sanitize_public_error(exc)) from exc

        try:
            room = room_registry.create_room(title=payload.title)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=429,
                detail=sanitize_public_error(exc, "Bridge room capacity reached."),
            ) from exc
        return {
            **room.snapshot(),
            "host_name": payload.host_name.strip()[:48] or "Host",
            "host_lang": host_match.language.code,
            "host_lang_name": host_match.language.name,
            "host_native_name": host_match.language.native_name,
            "ttl_sec": int(ROOM_TTL_SEC),
            "invite_path": f"/products/speech-to-speech?room={room.room_code}",
        }

    @router.get("/api/v1/rooms/{room_code}")
    async def get_room_status(room_code: str, request: Request) -> dict[str, Any]:
        security_policy.enforce_http_guard(
            request,
            rate_limiter=room_rl,
            key_prefix="room-status",
            rate_detail="Room status rate limit exceeded",
        )
        room = room_registry.get_room(room_code)
        if room is None:
            raise HTTPException(status_code=404, detail="Bridge room not found or expired")
        return room.snapshot()

    async def _broadcast_room_state(room: BridgeRoomState) -> None:
        async with room.lock:
            members = list(room.participants.values())
            snap = room.snapshot()
        msg = json.dumps({"type": "room_state", **snap}, ensure_ascii=False)
        if members:
            await asyncio.gather(
                *(m.ws.send_text(msg) for m in members),
                return_exceptions=True,
            )

    async def _translate_and_broadcast_turn(
        room: BridgeRoomState,
        sender: RoomParticipant,
        *,
        raw_text: str,
        src_lang: str,
        speak: bool,
        cache_bypass: bool,
    ) -> None:
        clean_text = normalize_indian_asr_text((raw_text or "")[: MAX_TURN_CHARS * 2])[
            :MAX_TURN_CHARS
        ].strip()
        if not clean_text:
            return
        src_code, src_flores = _resolve_src_flores(
            resolver,
            src_lang,
            resolver.resolve(sender.lang_code),
        )
        sender_name = sender.name
        async with room.lock:
            room.last_activity_monotonic = time.monotonic()
            members = list(room.participants.values())
        if not members:
            return

        # O(1) language-group deduplication + bounded concurrent MT & TTS fan-out
        unique_targets: dict[str, RoomParticipant] = {}
        for member in members:
            unique_targets.setdefault(member.lang_code, member)

        mt_calls = 0
        tts_calls = 0
        translated_by_lang: dict[str, tuple[str, str, float, float]] = {}

        async def _synthesize_group(
            tgt_code: str, rep: RoomParticipant
        ) -> tuple[str, tuple[str, str, float, float], int, int]:
            mt_exec = 0
            tts_exec = 0
            if tgt_code == src_code or rep.flores_code == src_flores:
                translated_text, mt_ms = clean_text, 0.0
            else:
                translated_text, mt_ms = await asyncio.to_thread(
                    gateway.translate_text,
                    clean_text,
                    src_flores=src_flores,
                    tgt_flores=rep.flores_code,
                    cache_bypass=cache_bypass,
                )
                mt_exec = 1

            wav_b64 = ""
            tts_ms = 0.0
            if speak and translated_text.strip():
                async with tts_fanout_sem:
                    pcm16, sr, tts_ms = await asyncio.to_thread(
                        gateway.synthesize_pcm16,
                        translated_text,
                        tgt_lang=tgt_code,
                        speaker=rep.speaker,
                        cache_bypass=cache_bypass,
                    )
                tts_exec = 1
                if pcm16:
                    wav_bytes = await asyncio.to_thread(
                        encode_pcm16_to_wav_bytes, pcm16, sample_rate=sr
                    )
                    wav_b64 = base64.b64encode(wav_bytes).decode("ascii")

            return tgt_code, (translated_text, wav_b64, mt_ms, tts_ms), mt_exec, tts_exec

        results = await asyncio.gather(
            *(_synthesize_group(tgt_code, rep) for tgt_code, rep in unique_targets.items())
        )
        for tgt_code, group_tuple, mt_exec, tts_exec in results:
            translated_by_lang[tgt_code] = group_tuple
            mt_calls += mt_exec
            tts_calls += tts_exec

        turn_id = f"turn_{int(time.time() * 1000)}_{secrets.token_hex(2)}"
        dedup_metrics = {
            "total_listeners": len(members),
            "unique_target_langs": len(unique_targets),
            "mt_calls_executed": mt_calls,
            "tts_calls_executed": tts_calls,
            "dedup_saved_calls": max(0, (len(members) - len(unique_targets))),
        }

        async with room.lock:
            room.turns.append(
                {
                    "turn_id": turn_id,
                    "speaker_id": sender.participant_id,
                    "speaker_name": sender_name,
                    "src_lang": src_code,
                    "src_text": clean_text,
                    "unique_target_langs": len(unique_targets),
                }
            )

        payload_by_lang = {
            tgt_code: json.dumps(
                {
                    "type": "room_turn",
                    "room_code": room.room_code,
                    "turn_id": turn_id,
                    "speaker_id": sender.participant_id,
                    "speaker_name": sender_name,
                    "src_lang": src_code,
                    "src_text": clean_text,
                    "target_lang": tgt_code,
                    "translated_text": translated_text,
                    "audio_wav_b64": wav_b64,
                    "mt_ms": mt_ms,
                    "tts_ms": tts_ms,
                    "group_dedup_metrics": dedup_metrics,
                    "zero_disk_audio": True,
                },
                ensure_ascii=False,
            )
            for tgt_code, (translated_text, wav_b64, mt_ms, tts_ms) in translated_by_lang.items()
        }

        await asyncio.gather(
            *(m.ws.send_text(payload_by_lang[m.lang_code]) for m in members),
            return_exceptions=True,
        )

    @router.websocket("/api/v1/rooms/{room_code}/ws")
    async def join_bridge_room_ws(
        websocket: WebSocket,
        room_code: str,
        name: str = Query(default="Guest"),
        lang: str | None = Query(default=None),
        hometown: str | None = Query(default=None),
        speaker: str = Query(default="auto"),
    ) -> None:
        ok, sec_err = security_policy.validate_ws_handshake(websocket)
        if not ok:
            await websocket.close(code=1008, reason=sec_err[:120])
            return
        room = room_registry.get_room(room_code)
        if room is not None:
            async with room.lock:
                is_full = len(room.participants) >= room_registry.max_seats
            if is_full:
                await websocket.accept()
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "error",
                            "detail": f"Room full: maximum {room_registry.max_seats} seats reached",
                        }
                    )
                )
                await websocket.close(code=4008, reason="Room full (max 8 participants)")
                return
        client_ip = security_policy.extract_client_ip(websocket)
        if not room_ws_guard.try_acquire(client_ip):
            await websocket.close(code=1008, reason="Max concurrent room sessions per IP reached")
            return
        try:
            await _run_bridge_room_ws(websocket, room_code, name, lang, hometown, speaker)
        finally:
            room_ws_guard.release(client_ip)

    async def _run_bridge_room_ws(
        websocket: WebSocket,
        room_code: str,
        name: str,
        lang: str | None,
        hometown: str | None,
        speaker: str,
    ) -> None:

        room = room_registry.get_room(room_code)
        if room is None:
            await websocket.accept()
            await websocket.send_text(
                json.dumps({"type": "error", "detail": "Bridge room not found or expired"})
            )
            await websocket.close(code=4004, reason="Bridge room not found or expired")
            return

        try:
            match = _resolve_participant_match(resolver, lang=lang, hometown=hometown)
        except ValueError as exc:
            await websocket.accept()
            await websocket.send_text(json.dumps({"type": "error", "detail": str(exc)}))
            await websocket.close(code=1008, reason="Invalid language or hometown")
            return

        req_spk = (speaker or "auto").strip().lower()
        chosen_speaker = (
            match.language.male_voice if req_spk == "male" else match.language.female_voice
        )
        participant = RoomParticipant(
            participant_id=f"p_{secrets.token_hex(4)}",
            name=(name or "Guest").strip()[:48] or "Guest",
            lang_code=match.language.code,
            lang_name=match.language.name,
            native_name=match.language.native_name,
            flores_code=match.language.flores_code,
            speaker=chosen_speaker,
            ws=websocket,
        )

        async with room.lock:
            is_full = len(room.participants) >= room_registry.max_seats
        if is_full:
            await websocket.accept()
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "detail": f"Room full: maximum {room_registry.max_seats} seats reached",
                    }
                )
            )
            await websocket.close(code=4008, reason="Room full (max 8 participants)")
            return

        await websocket.accept()
        async with room.lock:
            if len(room.participants) >= room_registry.max_seats:
                race_full = True
            else:
                race_full = False
                room.participants[participant.participant_id] = participant
                room.last_activity_monotonic = time.monotonic()
        if race_full:
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "detail": f"Room full: maximum {room_registry.max_seats} seats reached",
                    }
                )
            )
            await websocket.close(code=4008, reason="Room full (max 8 participants)")
            return

        await websocket.send_text(
            json.dumps(
                {
                    "type": "room_ready",
                    "participant_id": participant.participant_id,
                    "you": {
                        "id": participant.participant_id,
                        "name": participant.name,
                        "lang": participant.lang_code,
                        "lang_name": participant.lang_name,
                        "native_name": participant.native_name,
                    },
                    **room.snapshot(),
                },
                ensure_ascii=False,
            )
        )
        await _broadcast_room_state(room)

        pcm_buf = bytearray()
        ws_started = time.monotonic()
        try:
            while True:
                elapsed_s = time.monotonic() - ws_started
                if elapsed_s >= security_policy.ws_max_session_sec:
                    await websocket.close(code=1000, reason="Bridge session duration limit reached")
                    return
                recv_timeout = max(
                    0.05,
                    min(
                        security_policy.ws_idle_timeout_sec,
                        security_policy.ws_max_session_sec - elapsed_s,
                    ),
                )
                msg = await asyncio.wait_for(websocket.receive(), timeout=recv_timeout)
                if msg.get("type") == "websocket.disconnect":
                    break
                raw_bytes = msg.get("bytes")
                raw_text = msg.get("text")
                if raw_bytes is not None:
                    if len(raw_bytes) > security_policy.max_binary_frame_bytes:
                        await websocket.send_text(
                            json.dumps({"type": "error", "detail": "Binary audio frame too large"})
                        )
                        await websocket.close(code=1009, reason="Frame exceeds 256 KiB cap")
                        return
                    if len(pcm_buf) + len(raw_bytes) <= MAX_PCM_BUFFER_BYTES:
                        pcm_buf.extend(raw_bytes)
                    continue

                if raw_text is not None:
                    if len(raw_text.encode("utf-8")) > MAX_WS_TEXT_FRAME_BYTES:
                        await websocket.send_text(
                            json.dumps({"type": "error", "detail": "Text control frame too large"})
                        )
                        continue
                    try:
                        ctrl = json.loads(raw_text)
                    except json.JSONDecodeError:
                        await websocket.send_text(
                            json.dumps({"type": "error", "detail": "Malformed JSON frame"})
                        )
                        continue
                    if not isinstance(ctrl, dict):
                        continue
                    ctype = str(ctrl.get("type") or "").strip().lower()
                    if ctype == "ping":
                        await websocket.send_text(json.dumps({"type": "pong"}))
                    elif ctype == "set_lang":
                        try:
                            upd = _resolve_participant_match(
                                resolver,
                                lang=ctrl.get("lang"),
                                hometown=ctrl.get("hometown"),
                            )
                        except ValueError as exc:
                            await websocket.send_text(
                                json.dumps({"type": "error", "detail": str(exc)})
                            )
                            continue
                        async with room.lock:
                            participant.lang_code = upd.language.code
                            participant.lang_name = upd.language.name
                            participant.native_name = upd.language.native_name
                            participant.flores_code = upd.language.flores_code
                            participant.speaker = upd.language.female_voice
                        await _broadcast_room_state(room)
                    elif ctype == "text":
                        await _translate_and_broadcast_turn(
                            room,
                            participant,
                            raw_text=str(ctrl.get("text") or ""),
                            src_lang=str(ctrl.get("src_lang") or "auto"),
                            speak=bool(ctrl.get("speak", True)),
                            cache_bypass=bool(ctrl.get("cache_bypass", False)),
                        )
                    elif ctype == "flush":
                        captured = bytes(pcm_buf)
                        pcm_buf.clear()
                        if captured:
                            rt = runtime_getter()
                            src_hint = str(ctrl.get("src_lang") or "auto")
                            speak_flag = bool(ctrl.get("speak", True))
                            bypass_flag = bool(ctrl.get("cache_bypass", False))

                            def _asr_flush(
                                audio_bytes: bytes = captured,
                                runtime_obj: Any = rt,
                                lang_hint_val: str = src_hint,
                            ) -> tuple[str, str]:
                                hint_arg = None if lang_hint_val == "auto" else lang_hint_val
                                res = runtime_obj.asr.transcribe_pcm16(
                                    audio_bytes,
                                    sample_rate=16_000,
                                    lang=hint_arg,
                                )
                                return res.text, res.lang

                            async with shared_gpu_sem:
                                asr_txt, det_lang = await asyncio.to_thread(_asr_flush)
                            await _translate_and_broadcast_turn(
                                room,
                                participant,
                                raw_text=asr_txt,
                                src_lang=det_lang or src_hint,
                                speak=speak_flag,
                                cache_bypass=bypass_flag,
                            )
        except (TimeoutError, WebSocketDisconnect) as exc:
            logger.debug("Bridge Room WS closed (%s): %s", room.room_code, type(exc).__name__)
        finally:
            pcm_buf.clear()
            async with room.lock:
                room.participants.pop(participant.participant_id, None)
            await _broadcast_room_state(room)

    return router
