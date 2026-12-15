"""Authenticated Exotel and Plivo media streams using the local voice pipeline."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlsplit
from xml.etree.ElementTree import Element, SubElement, tostring

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.websockets import WebSocketState

from backend.agents.agent_store import AgentStore
from backend.agents.compliance import (
    GuardrailsConfig,
    check_trai_calling_window,
    current_ist,
    evaluate_turn_guardrails,
    is_dnd_number,
    recovery_opening_disclosure,
)
from backend.agents.graph_engine import AgentGraphRunner
from backend.agents.live_call_orchestrator import (
    BoundedCallEventHub,
    CallSessionState,
    build_post_call_summary,
    get_domain_kb_for_agent,
    mask_phone_dpdp,
    normalize_text_for_tts,
    resolve_customer_query,
    resolve_opening_disclosure,
    split_streaming_clauses,
)
from backend.agents.monitoring_and_workflows import AgentMonitoringService
from backend.agents.telephony import CampaignManager
from backend.api.telephony_carrier_auth import (
    get_runtime_env,
    has_trusted_webhook_header,
    read_carrier_form,
    verify_plivo_signature,
)
from backend.api.telephony_transfer import (
    build_safe_plivo_transfer_xml,
    issue_call_transcript_token,
    trigger_plivo_live_transfer,
    verify_call_transcript_token,
)
from backend.api.ws_session import PipelineRuntime
from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.interfaces import VADSegment
from backend.security.guard import SecurityPolicy, SessionAdmissionGuard, SlidingWindowRateLimiter
from backend.security.ip_stealth import sanitize_public_error, sanitize_public_payload
from backend.storage.sqlite_store import VaaniStateStore

logger = logging.getLogger(__name__)
Provider = Literal["exotel", "plivo"]
PCM = "audio/x-l16"
MULAW = "audio/x-mulaw"
MAX_MESSAGE = 150_000
MAX_CONCURRENT_PSTN_CALLS = 10
DEDUPE_CALL_UUID_MAX = 2048
MIN_TELEPHONY_ASR_CONFIDENCE = 0.35
EXOTEL_MIN_CHUNK_BYTES = 3200
EXOTEL_CHUNK_STEP_BYTES = 320
EXOTEL_MAX_CHUNK_BYTES = 99_840
MAX_TTS_PCM_BYTES = 24_000 * 2 * 30
TOKEN_TTL = 90
MARK = "vaanisetu-turn-"


def resample_pcm16_linear(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono PCM16 with windowed-sinc low-pass anti-aliasing when downsampling."""
    if src_rate <= 0 or dst_rate <= 0:
        raise ValueError("Sample rates must be positive")
    aligned = pcm_bytes[: len(pcm_bytes) - len(pcm_bytes) % 2]
    if src_rate == dst_rate or not aligned:
        return aligned
    samples = np.frombuffer(aligned, dtype="<i2").astype(np.float64)
    if dst_rate < src_rate and samples.size >= 32:
        cutoff = 0.42 * (dst_rate / src_rate)
        taps = np.arange(-14, 15, dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            sinc = np.where(
                taps == 0,
                2.0 * cutoff,
                np.sin(2.0 * np.pi * cutoff * taps) / (np.pi * taps),
            )
        kernel = sinc * np.hamming(taps.size)
        kernel_sum = float(np.sum(kernel))
        if kernel_sum > 0:
            samples = np.convolve(samples, kernel / kernel_sum, mode="same")
    length = max(1, round(samples.size * dst_rate / src_rate))
    offsets = np.arange(length, dtype=np.float64) * (src_rate / dst_rate)
    output = np.interp(offsets, np.arange(samples.size), samples)
    return np.rint(np.clip(output, -32768.0, 32767.0)).astype("<i2").tobytes()


def _normalize_telephony_pcm(pcm: bytes, target_rms: float = 0.14) -> bytes:
    """Lift quiet neural TTS (~-26 dBFS) to audible PSTN levels (-17 dBFS) without clipping."""
    aligned = pcm[: len(pcm) - len(pcm) % 2]
    if len(aligned) < 640:
        return aligned
    samples = np.frombuffer(aligned, dtype="<i2").astype(np.float64)
    rms = float(np.sqrt(np.mean(samples * samples))) / 32768.0
    if rms < 0.008 or rms >= target_rms:
        return aligned
    peak = float(np.max(np.abs(samples))) / 32768.0
    max_safe_gain = 0.85 / peak if peak > 0 else 1.0
    gain = min(4.2, target_rms / rms, max_safe_gain)
    if gain <= 1.05:
        return aligned
    boosted = np.clip(samples * gain, -32767.0, 32767.0)
    return np.rint(boosted).astype("<i2").tobytes()


def slice_exotel_pcm_frames(pcm: bytes) -> list[bytes]:
    return [
        chunk.ljust(
            max(EXOTEL_MIN_CHUNK_BYTES, len(chunk) + (-len(chunk) % EXOTEL_CHUNK_STEP_BYTES)), b"\0"
        )
        for offset in range(0, len(pcm), EXOTEL_MAX_CHUNK_BYTES)
        if (chunk := pcm[offset : offset + EXOTEL_MAX_CHUNK_BYTES])
    ]


def _decode_mulaw(raw: bytes) -> bytes:
    values = np.bitwise_not(np.frombuffer(raw, dtype=np.uint8)).astype(np.int32)
    magnitude = (((values & 15) * 8 + 132) << ((values >> 4) & 7)) - 132
    return np.where(values & 128, -magnitude, magnitude).astype("<i2").tobytes()


def _encode_mulaw(pcm: bytes) -> bytes:
    values = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
    magnitude = np.minimum(np.abs(values), 32635) + 132
    exponent = np.searchsorted([256, 512, 1024, 2048, 4096, 8192, 16384], magnitude, side="right")
    encoded = np.where(values < 0, 128, 0) | (exponent << 4) | ((magnitude >> (exponent + 3)) & 15)
    return np.bitwise_not(encoded.astype(np.uint8)).tobytes()


class CarrierEvent(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    event: str = Field(max_length=30)
    stream_sid: str = Field(default="", max_length=128)
    streamId: str = Field(default="", max_length=128)
    digit: str = Field(default="", max_length=16)
    reason: str = Field(default="", max_length=80)
    start: dict[str, Any] = Field(default_factory=dict)
    media: dict[str, Any] = Field(default_factory=dict)
    dtmf: dict[str, Any] = Field(default_factory=dict)
    mark: dict[str, str] = Field(default_factory=dict)
    name: str = Field(default="", max_length=80)


class DemoRingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str = Field(..., min_length=10, max_length=24)
    provider: Literal["plivo", "exotel"] = "plivo"
    agent_id: str | None = Field(default=None, min_length=2, max_length=80)
    self_requested_consent: bool = False


def _normalize_e164_phone(raw: str) -> str:
    cleaned = re.sub(r"[\s().-]+", "", (raw or "").strip())
    if re.fullmatch(r"\d{10}", cleaned):
        cleaned = f"+91{cleaned}"
    elif re.fullmatch(r"91\d{10}", cleaned):
        cleaned = f"+{cleaned}"
    elif not cleaned.startswith("+") and re.fullmatch(r"[1-9]\d{9,14}", cleaned):
        cleaned = f"+{cleaned}"
    if not re.fullmatch(r"\+[1-9]\d{9,14}", cleaned):
        return ""
    return cleaned


def _parse_demo_allowlist() -> list[str]:
    raw = get_runtime_env("VAANISETU_DEMO_ALLOWED_NUMBERS", "").strip()
    if not raw:
        return []
    out: list[str] = []
    for item in raw.split(","):
        norm = _normalize_e164_phone(item)
        if norm and norm not in out:
            out.append(norm)
    return out


def _resolve_demo_carrier_creds(provider: Provider) -> dict[str, str]:
    if provider == "plivo":
        auth_id = get_runtime_env("PLIVO_AUTH_ID", "").strip()
        auth_token = (
            get_runtime_env("VAANISETU_PLIVO_AUTH_TOKEN")
            or get_runtime_env("PLIVO_AUTH_TOKEN")
            or ""
        ).strip()
        from_num = _normalize_e164_phone(get_runtime_env("PLIVO_FROM_NUMBER", ""))
        if (
            re.fullmatch(r"[A-Za-z0-9]{10,64}", auth_id)
            and len(auth_token) >= 12
            and from_num
        ):
            return {"auth_id": auth_id, "auth_token": auth_token, "from_number": from_num}
        return {}
    sid = get_runtime_env("EXOTEL_ACCOUNT_SID", "").strip()
    api_key = get_runtime_env("EXOTEL_API_KEY", "").strip()
    api_token = get_runtime_env("EXOTEL_API_TOKEN", "").strip()
    exophone = _normalize_e164_phone(get_runtime_env("EXOTEL_EXOPHONE", ""))
    subdomain = (get_runtime_env("EXOTEL_SUBDOMAIN", "api.exotel.com").strip() or "api.exotel.com")
    if subdomain not in {"api.exotel.com", "api.in.exotel.com"}:
        return {}
    if re.fullmatch(r"[A-Za-z0-9_-]{2,64}", sid) and api_key and api_token and exophone:
        return {
            "sid": sid,
            "api_key": api_key,
            "api_token": api_token,
            "exophone": exophone,
            "subdomain": subdomain,
        }
    return {}


def dispatch_demo_ring_call(
    *,
    provider: Provider,
    creds: dict[str, str],
    target_e164: str,
    https_base: str,
) -> str:
    """Invoke Plivo or Exotel outbound call API for a pre-verified sandbox number."""
    if provider == "plivo":
        url = f"https://api.plivo.com/v1/Account/{creds['auth_id']}/Call/"
        auth_b64 = base64.b64encode(
            f"{creds['auth_id']}:{creds['auth_token']}".encode()
        ).decode("ascii")
        agent_param = str(creds.get("agent_id") or "").strip()
        agent_q = (
            f"&agent_id={quote(agent_param)}"
            if re.fullmatch(r"[A-Za-z0-9_-]{2,80}", agent_param)
            else ""
        )
        body = json.dumps(
            {
                "from": creds["from_number"],
                "to": target_e164,
                "answer_url": f"{https_base}/api/v1/telephony/plivo/answer?codec=mulaw{agent_q}",
                "answer_method": "POST",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Basic {auth_b64}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return str(parsed.get("request_uuid") or parsed.get("api_id") or secrets.token_hex(8))

    url = f"https://{creds['subdomain']}/v1/Accounts/{creds['sid']}/Calls/connect.json"
    auth_b64 = base64.b64encode(f"{creds['api_key']}:{creds['api_token']}".encode()).decode("ascii")
    app_url = os.environ.get("EXOTEL_APP_URL", "").strip() or (
        f"{https_base}/api/v1/telephony/exotel/wss-url"
    )
    form_body = urlencode(
        {"From": target_e164, "CallerId": creds["exophone"], "Url": app_url}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=form_body,
        method="POST",
        headers={
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=12.0) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw) if raw.strip() else {}
        call_info = parsed.get("Call") if isinstance(parsed.get("Call"), dict) else {}
        return str(call_info.get("Sid") or secrets.token_hex(8))


@dataclass(frozen=True, slots=True)
class Ticket:
    provider: Provider
    rate: int
    codec: str
    agent_id: str
    borrower: str
    call_id: str
    expires: float


def _public_base() -> str:
    raw = get_runtime_env("VAANISETU_PUBLIC_TELEPHONY_WSS", "").strip().rstrip("/")
    try:
        base = urlsplit(raw)
    except ValueError as exc:
        raise HTTPException(503, "Telephony gateway is unavailable") from exc
    host = base.hostname or ""
    if (
        base.scheme != "wss"
        or not re.fullmatch(r"[a-z](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9-]+)+", host)
        or host.endswith((".trycloudflare.com", ".local", ".internal", ".localhost"))
        or base.netloc != host
        or base.path
        or base.query
        or base.fragment
    ):
        raise HTTPException(503, "Telephony gateway is unavailable")
    return raw


def _carrier_clear(provider: Provider, stream_id: str) -> dict[str, str]:
    if provider == "exotel":
        return {"event": "clear", "stream_sid": stream_id}
    return {"event": "clearAudio", "streamId": stream_id}


def _carrier_audio(ticket: Ticket, stream_id: str, pcm: bytes) -> list[dict[str, object]]:
    if ticket.provider == "exotel":
        return [
            {
                "event": "media",
                "stream_sid": stream_id,
                "media": {"payload": base64.b64encode(frame).decode("ascii")},
            }
            for frame in slice_exotel_pcm_frames(pcm)
        ]
    audio = _encode_mulaw(pcm) if ticket.codec == MULAW else pcm
    # Plivo playAudio spec recommends 20-160 ms chunks; 80 ms frames (640 B u-law / 1280 B PCM16)
    step = (1 if ticket.codec == MULAW else 2) * max(1, (ticket.rate * 80) // 1000)
    return [
        {
            "event": "playAudio",
            "media": {
                "sampleRate": ticket.rate,
                "contentType": ticket.codec,
                "payload": base64.b64encode(audio[i : i + step]).decode("ascii"),
            },
        }
        for i in range(0, len(audio), step)
    ]


def _carrier_mark(provider: Provider, stream_id: str, name: str) -> dict[str, object]:
    if provider == "exotel":
        return {"event": "mark", "stream_sid": stream_id, "mark": {"name": name}}
    return {"event": "checkpoint", "streamId": stream_id, "name": name}


def _synthesize(
    rt: PipelineRuntime, text: str, language: str, rate: int, cancel: threading.Event
) -> bytes:
    result = bytearray()
    spoken = normalize_text_for_tts(text, language) or text
    clauses = split_streaming_clauses(spoken) or [spoken]
    for clause in clauses:
        if cancel.is_set() or len(result) >= MAX_TTS_PCM_BYTES:
            break
        for chunk in rt.tts.synthesize_stream(clause, tgt_lang=language, cancel_event=cancel):
            if cancel.is_set() or len(result) >= MAX_TTS_PCM_BYTES:
                break
            remaining = MAX_TTS_PCM_BYTES - len(result)
            audio = resample_pcm16_linear(chunk.pcm16_bytes, chunk.sample_rate, rate)
            result.extend(audio[:remaining])
    return _normalize_telephony_pcm(bytes(result))


async def _stream_tts_clauses(
    rt: PipelineRuntime,
    text: str,
    language: str,
    rate: int,
    cancel: threading.Event,
    on_clause_audio: Callable[[bytes], Any],
) -> int:
    """Synthesize normalized clauses and forward each finished clause to Plivo immediately."""
    spoken = normalize_text_for_tts(text, language) or text
    clauses = split_streaming_clauses(spoken) or [spoken]
    total_bytes = 0
    for clause in clauses:
        if cancel.is_set() or total_bytes >= MAX_TTS_PCM_BYTES:
            break

        def _synth_one(cl: str = clause) -> bytes:
            buf = bytearray()
            for chunk in rt.tts.synthesize_stream(cl, tgt_lang=language, cancel_event=cancel):
                if cancel.is_set() or len(buf) >= MAX_TTS_PCM_BYTES:
                    break
                audio = resample_pcm16_linear(chunk.pcm16_bytes, chunk.sample_rate, rate)
                buf.extend(audio)
            return _normalize_telephony_pcm(bytes(buf))

        clause_pcm = await asyncio.to_thread(_synth_one)
        if cancel.is_set() or not clause_pcm:
            continue
        remaining = MAX_TTS_PCM_BYTES - total_bytes
        trimmed = clause_pcm[:remaining]
        total_bytes += len(trimmed)
        await on_clause_audio(trimmed)
    return total_bytes


async def _serve_call(
    ws: WebSocket,
    ticket: Ticket,
    rt: PipelineRuntime,
    agent: dict[str, Any],
    semaphore: asyncio.Semaphore,
    campaigns: CampaignManager,
    monitoring: AgentMonitoringService | None,
    resolver: HometownResolver,
    transfer_requested: Callable[[], None],
    *,
    call_hub: BoundedCallEventHub | None = None,
    https_base: str = "",
) -> None:
    vad = rt.vad_factory()
    graph = AgentGraphRunner(agent["graph"])
    config = GuardrailsConfig.model_validate(agent.get("guardrails") or {})
    language = str(agent.get("default_language") or "hi")
    recovery = config.compliance_mode == "rbi_recovery_2027"
    opening_pending = recovery
    cancel = threading.Event()
    task: asyncio.Task[None] | None = None
    stream_id = ""
    active_mark = ""
    last_turn = False
    transfer_triggered = False
    unresolved_turns = 0
    count = 0
    call_key = ticket.call_id or ticket.agent_id
    domain_kb = get_domain_kb_for_agent(ticket.agent_id)
    session_state = CallSessionState(agent_id=ticket.agent_id)
    call_started_mono = time.monotonic()
    caller_queries: list[str] = []
    agent_actions: list[str] = []
    turn_latencies_ms: list[float] = []
    outcome_status = "completed"
    last_transfer_reason = ""
    barge_streak = 0

    def _emit_hub(event: dict[str, Any]) -> None:
        if call_hub is not None and ticket.call_id:
            call_hub.publish(ticket.call_id, event)

    _emit_hub(
        {
            "type": "call_connected",
            "call_id": call_key,
            "provider": ticket.provider,
            "masked_phone": mask_phone_dpdp(ticket.borrower),
            "agent_id": ticket.agent_id,
        }
    )

    async def send_turn(
        segment: VADSegment | None = None, *, override_text: str = ""
    ) -> None:
        nonlocal active_mark, count, last_turn, transfer_triggered, unresolved_turns
        nonlocal outcome_status, last_transfer_reason
        turn_t0 = time.perf_counter()
        asr_ms = 0.0
        orchestrator_ms = 0.0
        tts_ttfa_ms = 0.0
        decision_source = "opening_disclosure"
        decision_conf = 1.0
        decision_action = "answer"
        caller = ""

        async with semaphore:
            if cancel.is_set():
                return
            if override_text:
                caller = override_text.strip()
                caller_queries.append(caller)
                _emit_hub(
                    {
                        "type": "caller_turn",
                        "call_id": call_key,
                        "text": caller,
                        "confidence": 1.0,
                        "asr_ms": 0.1,
                    }
                )
            elif segment is not None:
                result = await asyncio.to_thread(
                    rt.asr.transcribe_pcm16,
                    segment.pcm16_bytes,
                    sample_rate=segment.sample_rate,
                    voiced_duration_sec=segment.voiced_duration_sec,
                    lang=language,
                )
                asr_ms = round(float(getattr(result, "asr_ms", 0.0)), 2)
                conf = float(getattr(result, "confidence", 0.0))
                caller = result.text[:1000].strip()
                if not caller or conf < MIN_TELEPHONY_ASR_CONFIDENCE or cancel.is_set():
                    return
                caller_queries.append(caller)
                _emit_hub(
                    {
                        "type": "caller_turn",
                        "call_id": call_key,
                        "text": caller,
                        "confidence": round(conf, 3),
                        "asr_ms": asr_ms,
                    }
                )
            if recovery and segment is None and not caller:
                raw_rec = recovery_opening_disclosure(config)
                await asyncio.to_thread(graph.step)
                if language == "hi":
                    reply = resolve_opening_disclosure(ticket.agent_id, raw_rec, language)
                    if reply == raw_rec:
                        target = resolver.resolve(language).language.flores_code
                        reply = await asyncio.to_thread(
                            rt.mt.translate, raw_rec, "eng_Latn", target
                        )
                elif language != "en":
                    target = resolver.resolve(language).language.flores_code
                    reply = await asyncio.to_thread(rt.mt.translate, raw_rec, "eng_Latn", target)
                else:
                    reply = raw_rec
                if not reply.strip():
                    raise RuntimeError("Recovery opening speech unavailable")
                session_state.append_history("assistant", reply)
            elif segment is None and not caller:
                step = graph.step("")
                guarded_reply, _ = evaluate_turn_guardrails(
                    step.reply_text, config, turn_index=step.turn_count
                )
                reply = resolve_opening_disclosure(ticket.agent_id, guarded_reply, language)
                if reply == guarded_reply and language not in {"en", "hi"}:
                    target = resolver.resolve(language).language.flores_code
                    translated = await asyncio.to_thread(
                        rt.mt.translate, guarded_reply, "eng_Latn", target
                    )
                    if translated.strip():
                        reply = translated
                session_state.append_history("assistant", reply)
                last_turn = step.should_end or step.turn_count >= config.max_turns
            else:
                if recovery and (
                    flags := AgentMonitoringService.recovery_turn_flags("", caller)
                ):
                    transfer_requested()
                    transfer_triggered = True
                    outcome_status = "escalated_to_human"
                    last_transfer_reason = ", ".join(flags)
                    if monitoring is not None:
                        await asyncio.to_thread(
                            monitoring.record_call_anomaly,
                            agent_id=ticket.agent_id,
                            agent_name=str(agent.get("name", "Recovery agent")),
                            root_cause=last_transfer_reason,
                            severity="high",
                        )
                    reply = "I will connect you with a human specialist right now."
                    if language != "en":
                        target = resolver.resolve(language).language.flores_code
                        reply = await asyncio.to_thread(rt.mt.translate, reply, "eng_Latn", target)
                    last_turn = True
                    decision_source = "compliance_guard"
                    decision_conf = 1.0
                    decision_action = "transfer_human"
                else:
                    decision = await asyncio.to_thread(
                        resolve_customer_query,
                        caller,
                        domain_kb,
                        language_hint=language,
                        unresolved_turns=unresolved_turns,
                        session_state=session_state,
                    )
                    orchestrator_ms = decision.latency_ms
                    decision_source = decision.source
                    decision_conf = decision.confidence
                    decision_action = decision.action
                    unresolved_turns = unresolved_turns + 1 if decision.action == "clarify" else 0
                    reply, _ = evaluate_turn_guardrails(
                        decision.reply_text, config, turn_index=count + 1
                    )
                    if decision.action == "dnd_opt_out":
                        outcome_status = "dnd_opted_out"
                        if ticket.borrower:
                            await asyncio.to_thread(campaigns.opt_out, ticket.borrower)
                        last_turn = True
                    elif decision.action == "transfer_human":
                        transfer_requested()
                        transfer_triggered = True
                        outcome_status = "escalated_to_human"
                        last_transfer_reason = decision.transfer_reason or "auto_transfer"
                        last_turn = True
                        _emit_hub(
                            {
                                "type": "handoff_summary",
                                "call_id": call_key,
                                "reason": last_transfer_reason,
                                "last_caller_query": caller,
                                "masked_phone": mask_phone_dpdp(ticket.borrower),
                            }
                        )
            agent_actions.append(decision_source)
            tts_t0 = time.perf_counter()
            first_clause_sent = False
            next_mark = f"{MARK}{count + 1}"

            async def _push_clause_audio(clause_pcm: bytes) -> None:
                nonlocal active_mark, first_clause_sent, tts_ttfa_ms
                if not first_clause_sent:
                    first_clause_sent = True
                    active_mark = next_mark
                    tts_ttfa_ms = round((time.perf_counter() - tts_t0) * 1000.0, 2)
                    tt_ms = round(max(tts_ttfa_ms, (time.perf_counter() - turn_t0) * 1000.0), 2)
                    turn_latencies_ms.append(tt_ms)
                    _emit_hub(
                        {
                            "type": "agent_turn",
                            "call_id": call_key,
                            "text": reply,
                            "action": decision_action,
                            "confidence": decision_conf,
                            "source": decision_source,
                            "asr_ms": asr_ms,
                            "orchestrator_ms": orchestrator_ms,
                            "tts_ttfa_ms": tts_ttfa_ms,
                            "total_turn_ms": tt_ms,
                        }
                    )
                for frame in _carrier_audio(ticket, stream_id, clause_pcm):
                    if cancel.is_set():
                        return
                    await ws.send_json(frame)

            total_audio_bytes = await _stream_tts_clauses(
                rt, reply, language, ticket.rate, cancel, _push_clause_audio
            )
        if cancel.is_set():
            last_turn = False
            return
        if total_audio_bytes <= 0:
            raise RuntimeError("Carrier audio unavailable")
        count += 1
        active_mark = f"{MARK}{count}"
        if not cancel.is_set():
            await ws.send_json(_carrier_mark(ticket.provider, stream_id, active_mark))
        if transfer_triggered and ticket.provider == "plivo" and ticket.call_id and https_base:
            await trigger_plivo_live_transfer(
                ticket.call_id, f"{https_base}/api/v1/telephony/plivo/transfer-xml"
            )

    try:
        while True:
            if task is not None and task.done():
                task.result()
                task = None
            receive = asyncio.create_task(ws.receive_text())
            try:
                while task is not None and not receive.done():
                    done, _ = await asyncio.wait(
                        (receive, task), return_when=asyncio.FIRST_COMPLETED, timeout=30
                    )
                    if not done:
                        return
                    if task in done:
                        task.result()
                        task = None
                raw = await asyncio.wait_for(receive, timeout=30)
            finally:
                if not receive.done():
                    receive.cancel()
            if len(raw) > MAX_MESSAGE:
                await ws.close(code=1009)
                return
            event = CarrierEvent.model_validate_json(raw)
            kind = event.event.lower()
            if kind == "start" and not stream_id:
                rate_key = "sample_rate" if ticket.provider == "exotel" else "sampleRate"
                media_format = event.start.get("media_format") or event.start.get("mediaFormat")
                if isinstance(media_format, dict):
                    if str(media_format.get(rate_key, ticket.rate)) != str(ticket.rate):
                        raise ValueError("Unexpected carrier sample rate")
                    enc_raw = (
                        str(media_format.get("encoding", ticket.codec))
                        .split(";", 1)[0]
                        .strip()
                        .lower()
                    )
                    valid_encodings = (
                        {PCM, "l16", "pcm", "linear16", "raw"}
                        if ticket.codec == PCM
                        else {MULAW, "mulaw", "pcmu"}
                    )
                    if ticket.provider == "plivo" and enc_raw not in valid_encodings:
                        raise ValueError(f"Unexpected carrier codec: {enc_raw}")
                sid = (
                    event.start.get("stream_sid")
                    or event.start.get("streamId")
                    or event.stream_sid
                    or event.streamId
                )
                if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z\d_-]{1,128}", sid):
                    return
                stream_id = sid
                task = asyncio.create_task(send_turn())
            elif kind == "stop":
                return
            elif not stream_id:
                if kind != "connected":
                    return
            elif kind in {"mark", "playedstream"}:
                if active_mark and (event.mark.get("name") or event.name) == active_mark:
                    active_mark = ""
                    opening_pending = False
                    if last_turn:
                        return
            elif kind in {"clear", "clearedaudio"}:
                if not opening_pending:
                    cancel.set()
                    vad.reset()
                    active_mark = ""
            elif kind == "dtmf":
                dtmf_digit = str(event.dtmf.get("digit") or event.digit or "").strip()
                if dtmf_digit in ("0", "9"):
                    cancel.set()
                    opted_out = False
                    if dtmf_digit == "9" and ticket.borrower:
                        outcome_status = "dnd_opted_out"
                        opted_out = await asyncio.to_thread(campaigns.opt_out, ticket.borrower)
                    if dtmf_digit == "0":
                        outcome_status = "escalated_to_human"
                        last_transfer_reason = "dtmf_0_transfer"
                        transfer_requested()
                        _emit_hub(
                            {
                                "type": "handoff_summary",
                                "call_id": call_key,
                                "reason": "dtmf_0_transfer",
                                "last_caller_query": "Caller pressed DTMF 0",
                                "masked_phone": mask_phone_dpdp(ticket.borrower),
                            }
                        )
                    await ws.send_json(_carrier_clear(ticket.provider, stream_id))
                    if dtmf_digit == "0":
                        if ticket.provider == "plivo" and ticket.call_id and https_base:
                            await trigger_plivo_live_transfer(
                                ticket.call_id, f"{https_base}/api/v1/telephony/plivo/transfer-xml"
                            )
                        await ws.close(code=1000, reason="human_transfer")
                    elif opted_out:
                        await ws.close(code=1000, reason="opt_out")
                    else:
                        await ws.close(code=1011, reason="opt_out_not_recorded")
                    return
                elif dtmf_digit in {"1", "3"} and not last_turn:
                    synthetic_text = "Haan ji confirm" if dtmf_digit == "1" else "Kal baat karna"
                    if task is None:
                        cancel = threading.Event()
                        task = asyncio.create_task(send_turn(override_text=synthetic_text))
            elif kind == "media" and not opening_pending:
                encoded = event.media.get("payload", "")
                if not isinstance(encoded, str) or not encoded or len(encoded) > 96_000:
                    continue
                payload = base64.b64decode(encoded, validate=True)
                pcm = _decode_mulaw(payload) if ticket.codec == MULAW else payload
                pcm = resample_pcm16_linear(pcm, ticket.rate, 16_000)
                if active_mark and not last_turn and pcm:
                    samples = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
                    if float(np.mean(np.abs(samples))) > 2600:
                        barge_streak += 1
                        if barge_streak < 3:
                            continue
                        barge_streak = 0
                        cancel.set()
                        active_mark = ""
                        await ws.send_json(_carrier_clear(ticket.provider, stream_id))
                    else:
                        barge_streak = 0
                        continue
                barge_streak = 0
                for segment in vad.process_frame(pcm):
                    if task is None and not last_turn:
                        cancel = threading.Event()
                        task = asyncio.create_task(send_turn(segment))
    finally:
        cancel.set()
        vad.reset()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        _emit_hub(
            build_post_call_summary(
                call_id=call_key,
                provider=ticket.provider,
                direction="carrier_stream",
                masked_phone=mask_phone_dpdp(ticket.borrower),
                agent_id=ticket.agent_id,
                duration_sec=time.monotonic() - call_started_mono,
                turn_count=count,
                outcome_status=outcome_status,
                session_state=session_state,
                caller_queries=caller_queries,
                agent_actions=agent_actions,
                turn_latencies_ms=turn_latencies_ms,
                transfer_reason=last_transfer_reason,
            )
        )


def create_telephony_ws_router(
    *,
    runtime_getter: Callable[[], PipelineRuntime] | None = None,
    agents: AgentStore | None = None,
    campaigns: CampaignManager | None = None,
    monitoring: AgentMonitoringService | None = None,
    semaphore: asyncio.Semaphore | None = None,
    security: SecurityPolicy | None = None,
    resolver: HometownResolver | None = None,
    state_store: VaaniStateStore | None = None,
    call_hub: BoundedCallEventHub | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/telephony", tags=["telephony-bridge"])
    limit = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)
    demo_ring_global_rl = SlidingWindowRateLimiter(max_requests=3, window_seconds=3600)
    demo_ring_ip_rl = SlidingWindowRateLimiter(max_requests=3, window_seconds=3600)
    demo_auth_rl = SlidingWindowRateLimiter(max_requests=30, window_seconds=3600)
    guard = SessionAdmissionGuard(max_sessions=MAX_CONCURRENT_PSTN_CALLS, max_per_ip=4)
    security = security or SecurityPolicy()
    semaphore = semaphore or asyncio.Semaphore(1)
    resolver = resolver or HometownResolver()
    hub = call_hub or BoundedCallEventHub()
    tickets: OrderedDict[str, Ticket] = OrderedDict()
    nonces: OrderedDict[str, float] = OrderedDict()
    transfers: OrderedDict[str, float] = OrderedDict()
    seen_call_uuids: OrderedDict[str, float] = OrderedDict()

    def accept_plivo_nonce(nonce: str) -> bool:
        now = time.monotonic()
        while nonces and next(iter(nonces.values())) <= now:
            nonces.popitem(last=False)
        if not nonce or nonce in nonces or len(nonces) >= 4096:
            return False
        nonces[nonce] = now + 3600
        return True

    def accept_call_uuid(call_uuid: str) -> bool:
        if not call_uuid:
            return True
        now = time.monotonic()
        while seen_call_uuids and next(iter(seen_call_uuids.values())) <= now:
            seen_call_uuids.popitem(last=False)
        if call_uuid in seen_call_uuids:
            return False
        if len(seen_call_uuids) >= DEDUPE_CALL_UUID_MAX:
            seen_call_uuids.popitem(last=False)
        seen_call_uuids[call_uuid] = now + 3600
        return True

    def record_transfer(key: str) -> None:
        now = time.monotonic()
        while transfers and (next(iter(transfers.values())) <= now or len(transfers) >= 512):
            transfers.popitem(last=False)
        transfers.pop(key, None)
        transfers[key] = now + 300

    def pop_transfer(key: str) -> bool:
        return transfers.pop(key, 0) > time.monotonic()

    async def plivo_auth(request: Request) -> dict[str, str]:
        fields = await read_carrier_form(request)
        if not has_trusted_webhook_header(request):
            nonce = verify_plivo_signature(request, "https" + _public_base()[3:], fields)
            if not accept_plivo_nonce(nonce):
                raise HTTPException(403, "Carrier authentication required")
        return fields or dict(request.query_params)

    def issue(
        request: Request,
        provider: Provider,
        rate: int,
        codec: str,
        borrower: str,
        call_id: str,
        agent_override: str = "",
    ) -> tuple[str, str]:
        if not limit.allow(security.extract_client_ip(request)):
            raise HTTPException(429, "Carrier lookup rate limit exceeded")
        base = _public_base()
        cand_agent = agent_override.strip() if agent_override.strip() else ""
        agent_id = cand_agent or get_runtime_env("VAANISETU_TELEPHONY_AGENT_ID", "agent_bfsi_trai")
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,80}", agent_id):
            raise HTTPException(503, "Carrier agent is unavailable")
        if borrower and not re.fullmatch(r"\+?\d{10,15}", borrower):
            raise HTTPException(400, "Invalid carrier contact")
        now = time.monotonic()
        while tickets and next(iter(tickets.values())).expires <= now:
            tickets.popitem(last=False)
        if len(tickets) >= 512:
            raise HTTPException(503, "Carrier ticket capacity reached")
        token = secrets.token_urlsafe(24)
        tickets[token] = Ticket(
            provider, rate, codec, agent_id, borrower, call_id[:128], now + TOKEN_TTL
        )
        return f"{base}/api/v1/telephony/ws/{provider}?" + urlencode({"ticket": token}), token

    @router.get("/exotel/wss-url")
    async def exotel(request: Request) -> PlainTextResponse:
        if not has_trusted_webhook_header(request):
            raise HTTPException(403, "Carrier authentication required")
        direction = request.query_params.get("Direction", "").lower()
        contact = request.query_params.get("To" if direction.startswith("outbound") else "From", "")
        borrower = request.headers.get("X-VaaniSetu-Contact", "") or re.sub(r"[^+0-9]", "", contact)
        url, _ = issue(
            request, "exotel", 8000, PCM, borrower, request.query_params.get("CallSid", "")
        )
        return PlainTextResponse(url, headers={"Cache-Control": "no-store"})

    @router.get("/exotel/disposition")
    async def exotel_disposition(request: Request, CallSid: str = "") -> dict[str, bool]:
        if not has_trusted_webhook_header(request):
            raise HTTPException(403, "Carrier authentication required")
        return {"escalate": bool(CallSid) and pop_transfer("exotel:" + CallSid)}

    @router.api_route("/plivo/answer", methods=["GET", "POST"])
    async def plivo(
        request: Request,
        codec: Literal["pcm8", "pcm16", "mulaw"] = "pcm8",
        agent_id: str = "",
    ) -> PlainTextResponse:
        fields = await plivo_auth(request)
        call_uuid = fields.get("CallUUID", "").strip()
        if not accept_call_uuid(call_uuid):
            raise HTTPException(403, "Duplicate carrier CallUUID rejected")
        direction = fields.get("Direction", "").lower() or "inbound"
        contact = fields.get("To" if direction == "outbound" else "From", "")
        borrower = (
            request.headers.get("X-VaaniSetu-Contact", "")
            if has_trusted_webhook_header(request)
            else ""
        )
        borrower = borrower or re.sub(r"[^+0-9]", "", contact)
        rate, encoding = {"pcm8": (8000, PCM), "pcm16": (16000, PCM), "mulaw": (8000, MULAW)}[codec]
        safe_agent_override = (
            agent_id.strip()
            if agent_id and re.fullmatch(r"[A-Za-z0-9_-]{2,80}", agent_id.strip())
            else ""
        )
        url, token = issue(
            request, "plivo", rate, encoding, borrower, call_uuid, safe_agent_override
        )
        resolved_plivo_agent = safe_agent_override or get_runtime_env(
            "VAANISETU_TELEPHONY_AGENT_ID", "agent_bfsi_trai"
        )
        tracked_id = call_uuid or token
        hub.register_call(
            tracked_id,
            {
                "call_id": tracked_id,
                "provider": "plivo",
                "direction": direction,
                "masked_phone": mask_phone_dpdp(borrower),
                "agent_id": resolved_plivo_agent,
                "status": "ringing",
                "started_at": time.time(),
            },
        )
        hub.publish(
            tracked_id,
            {
                "type": "call_ringing",
                "call_id": tracked_id,
                "direction": direction,
                "masked_phone": mask_phone_dpdp(borrower),
            },
        )
        response = Element("Response")
        stream = SubElement(
            response,
            "Stream",
            bidirectional="true",
            keepCallAlive="true",
            contentType=f"{encoding};rate={rate}",
        )
        stream.text = url
        redirect = SubElement(response, "Redirect", method="POST")
        redirect.text = "https" + _public_base()[3:] + "/api/v1/telephony/plivo/after?ref=" + token
        return PlainTextResponse(
            tostring(response, encoding="utf-8"),
            media_type="application/xml",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/plivo/transfer-xml")
    async def plivo_transfer_xml(request: Request) -> PlainTextResponse:
        await plivo_auth(request)
        return PlainTextResponse(
            build_safe_plivo_transfer_xml(),
            media_type="application/xml",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/plivo/after")
    async def plivo_after(request: Request, ref: str = "") -> PlainTextResponse:
        await plivo_auth(request)
        response = Element("Response")
        number = (
            get_runtime_env("VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER")
            or get_runtime_env("VAANISETU_PLIVO_HANDOFF_NUMBER")
            or ""
        ).strip()
        if pop_transfer("plivo:" + ref) and re.fullmatch(r"\+\d{10,15}", number):
            SubElement(SubElement(response, "Dial"), "Number").text = number
        else:
            SubElement(response, "Hangup")
        return PlainTextResponse(
            tostring(response, encoding="utf-8"),
            media_type="application/xml",
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/demo-ring/status")
    async def demo_ring_status(request: Request) -> dict[str, Any]:
        security.enforce_http_guard(request)
        pin_ok = len(get_runtime_env("VAANISETU_DEMO_CALL_PIN", "").strip()) >= 8
        allowlist = _parse_demo_allowlist()
        plivo_creds = _resolve_demo_carrier_creds("plivo")
        exotel_creds = _resolve_demo_carrier_creds("exotel")
        recording_ready = get_runtime_env("VAANISETU_TELEPHONY_CARRIER_RECORDING") == "1"
        from_num = plivo_creds.get("from_number", "")
        transfer_num = (
            get_runtime_env("VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER")
            or get_runtime_env("VAANISETU_PLIVO_HANDOFF_NUMBER")
            or ""
        ).strip()
        transfer_ready = bool(re.fullmatch(r"\+91\d{10}", transfer_num))
        return sanitize_public_payload(
            {
                "pin_configured": pin_ok,
                "allowlist_configured": bool(allowlist),
                "allowlist_count": len(allowlist),
                "plivo_configured": bool(plivo_creds),
                "exotel_configured": bool(exotel_creds),
                "carrier_recording_ready": recording_ready,
                "human_transfer_ready": transfer_ready,
                "plivo_from_masked": f"***{from_num[-4:]}" if len(from_num) >= 4 else "",
                "live_did_masked": mask_phone_dpdp(from_num) if from_num else "",
                "ready": pin_ok and bool(allowlist) and bool(plivo_creds or exotel_creds),
            }
        )

    async def _handle_live_or_demo_ring(
        request: Request, payload: DemoRingRequest
    ) -> dict[str, Any]:
        client_ip = security.enforce_http_guard(request)
        if not demo_auth_rl.allow(client_ip):
            raise HTTPException(429, "Too many sandbox verification attempts")

        expected_pin = get_runtime_env("VAANISETU_DEMO_CALL_PIN", "").strip()
        if len(expected_pin) < 8:
            raise HTTPException(403, "Sandbox demo-ring is disabled")

        allowed_numbers = _parse_demo_allowlist()
        if not allowed_numbers:
            raise HTTPException(403, "Sandbox demo-ring allowlist is not configured")

        creds = _resolve_demo_carrier_creds(payload.provider)
        if not creds:
            raise HTTPException(403, "Carrier sandbox credentials are not configured")

        supplied_pin = request.headers.get("X-Demo-Pin", "").strip()
        if not supplied_pin or not hmac.compare_digest(
            supplied_pin.encode("utf-8"), expected_pin.encode("utf-8")
        ):
            raise HTTPException(403, "Invalid or missing demo PIN")

        target_e164 = _normalize_e164_phone(payload.phone)
        if not target_e164 or not any(
            hmac.compare_digest(target_e164, allowed) for allowed in allowed_numbers
        ):
            raise HTTPException(403, "Phone number is not in the sandbox allowlist")

        resolved_agent_id = (
            payload.agent_id
            or get_runtime_env("VAANISETU_TELEPHONY_AGENT_ID", "agent_bfsi_trai").strip()
        )
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,80}", resolved_agent_id):
            raise HTTPException(400, "Invalid carrier agent identifier")

        config = GuardrailsConfig()
        if agents is not None:
            try:
                agent = await asyncio.to_thread(agents.get_agent, resolved_agent_id)
            except KeyError as exc:
                raise HTTPException(404, f"Unknown agent {resolved_agent_id}") from exc
            config = GuardrailsConfig.model_validate(agent.get("guardrails") or {})

        dnd_blocked, dnd_reason = is_dnd_number(target_e164)
        if dnd_blocked:
            raise HTTPException(403, sanitize_public_error(dnd_reason, "Blocked by DND check"))

        if (
            campaigns is not None
            and (campaigns._contact_key or campaigns._recovery_store.is_memory)
            and campaigns._recovery_store.has_telephony_opt_out(
                campaigns._borrower_key(target_e164)
            )
        ):
            raise HTTPException(403, "Contact opted out of calls via DND")

        now_ist = current_ist()
        if not payload.self_requested_consent:
            if config.compliance_mode == "rbi_recovery_2027":
                minute = now_ist.hour * 60 + now_ist.minute
                if not (480 <= minute < 1140):
                    raise HTTPException(
                        403, "Blocked outside RBI recovery calling window (08:00-19:00 IST)"
                    )
            elif config.trai_dnd_enabled:
                win_ok, win_reason = check_trai_calling_window(
                    now_ist,
                    start_hour=config.calling_window_start_ist,
                    end_hour=config.calling_window_end_ist,
                )
                if not win_ok:
                    raise HTTPException(403, sanitize_public_error(win_reason))

        if state_store is not None:
            ok_global = await asyncio.to_thread(
                state_store.consume_rate_limit,
                "live_call:global",
                max_requests=3,
                window_seconds=3600.0,
            )
            ok_ip = await asyncio.to_thread(
                state_store.consume_rate_limit,
                f"live_call:{client_ip}",
                max_requests=3,
                window_seconds=3600.0,
            )
            allowed_rate = ok_global and ok_ip
        else:
            allowed_rate = demo_ring_global_rl.allow("global") and demo_ring_ip_rl.allow(
                client_ip
            )
        if not allowed_rate:
            raise HTTPException(429, "Sandbox demo ring rate limit exceeded (max 3 per hour)")

        dispatch_creds = (
            {**creds, "agent_id": resolved_agent_id}
            if payload.provider == "plivo"
            else creds
        )
        https_base = "https" + _public_base()[3:]
        try:
            call_uuid = await asyncio.to_thread(
                dispatch_demo_ring_call,
                provider=payload.provider,
                creds=dispatch_creds,
                target_e164=target_e164,
                https_base=https_base,
            )
        except urllib.error.HTTPError as exc:
            raise HTTPException(
                502, sanitize_public_error(f"Carrier sandbox rejected call ({exc.code})")
            ) from exc
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(
                502, sanitize_public_error(exc, "Carrier sandbox call failed")
            ) from exc

        masked_target = mask_phone_dpdp(target_e164)
        transcript_token = issue_call_transcript_token(call_uuid)
        hub.register_call(
            call_uuid,
            {
                "call_id": call_uuid,
                "provider": payload.provider,
                "direction": "outbound",
                "masked_phone": masked_target,
                "agent_id": resolved_agent_id,
                "compliance_mode": config.compliance_mode,
                "self_requested_consent": bool(payload.self_requested_consent),
                "status": "ringing",
                "started_at": time.time(),
            },
        )
        hub.publish(
            call_uuid,
            {
                "type": "call_initiated",
                "call_id": call_uuid,
                "masked_phone": masked_target,
                "provider": payload.provider,
                "consent_logged": bool(payload.self_requested_consent),
            },
        )
        return sanitize_public_payload(
            {
                "status": "ringing",
                "provider": payload.provider,
                "call_id": call_uuid,
                "recipient_masked": f"***{target_e164[-4:]}",
                "masked_to": masked_target,
                "transcript_token": transcript_token,
                "agent_id": resolved_agent_id,
                "compliance_mode": config.compliance_mode,
                "consent_logged": bool(payload.self_requested_consent),
                "bytes_stored_on_disk": 0,
            }
        )

    @router.post("/demo-ring")
    async def demo_ring(request: Request, payload: DemoRingRequest) -> dict[str, Any]:
        return await _handle_live_or_demo_ring(request, payload)

    @router.post("/live-call")
    async def live_call(request: Request, payload: DemoRingRequest) -> dict[str, Any]:
        return await _handle_live_or_demo_ring(request, payload)

    @router.get("/calls/recent")
    async def recent_calls(request: Request) -> dict[str, Any]:
        client_ip = security.enforce_http_guard(request)
        if not demo_auth_rl.allow(client_ip):
            raise HTTPException(429, "Too many verification attempts")
        expected_pin = get_runtime_env("VAANISETU_DEMO_CALL_PIN", "").strip()
        supplied_pin = request.headers.get("X-Demo-Pin", "").strip()
        if (
            len(expected_pin) < 8
            or not supplied_pin
            or not hmac.compare_digest(supplied_pin.encode(), expected_pin.encode())
        ):
            raise HTTPException(403, "Demo PIN required to list recent carrier calls")
        items = []
        for entry in hub.recent_calls(limit=15):
            cid = str(entry.get("call_id") or "")
            if cid:
                items.append({**entry, "transcript_token": issue_call_transcript_token(cid)})
        return sanitize_public_payload({"count": len(items), "calls": items})

    @router.get("/calls/{call_id}/events")
    async def stream_call_events(
        request: Request,
        call_id: str,
        token: str = Query(default=""),
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        security.enforce_http_guard(request)
        if not verify_call_transcript_token(call_id, token):
            raise HTTPException(403, "Invalid or expired live transcript token")

        async def _event_stream() -> Any:
            cursor = 0
            for item in hub.snapshot(call_id, cursor):
                cursor += 1
                yield f"data: {json.dumps(sanitize_public_payload(item), ensure_ascii=False)}\n\n"
            if once:
                return
            deadline = time.monotonic() + 120.0
            while time.monotonic() < deadline:
                if await request.is_disconnected():
                    break
                await hub.wait_for_updates(timeout_s=2.0)
                updates = hub.snapshot(call_id, cursor)
                for item in updates:
                    cursor += 1
                    safe = json.dumps(sanitize_public_payload(item), ensure_ascii=False)
                    yield f"data: {safe}\n\n"

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @router.get("/calls/{call_id}/summary")
    async def get_call_summary(
        request: Request, call_id: str, token: str = Query(default="")
    ) -> dict[str, Any]:
        security.enforce_http_guard(request)
        if not verify_call_transcript_token(call_id, token):
            raise HTTPException(403, "Invalid or expired live transcript token")
        summary = hub.get_summary(call_id)
        if summary is None:
            return sanitize_public_payload({"available": False, "call_id": call_id})
        return sanitize_public_payload({"available": True, "summary": summary})

    @router.websocket("/ws/{provider}")
    async def websocket(ws: WebSocket, provider: Provider, ticket: str = "") -> None:
        admission = tickets.get(ticket) if len(ticket) == 32 else None
        if (
            admission is None
            or admission.expires <= time.monotonic()
            or admission.provider != provider
            or agents is None
            or runtime_getter is None
            or campaigns is None
        ):
            await ws.close(code=1008)
            return
        if (
            provider == "plivo"
            and (
                get_runtime_env("VAANISETU_PLIVO_AUTH_TOKEN")
                or get_runtime_env("PLIVO_AUTH_TOKEN")
            )
        ):
            if not accept_plivo_nonce(verify_plivo_signature(ws, _public_base())):
                logger.warning("Plivo WebSocket upgrade failed signature verification")
                await ws.close(code=1008)
                return
        ip = security.extract_client_ip(ws)
        if not guard.try_acquire(ip):
            await ws.close(code=1013)
            return
        tickets.pop(ticket)
        try:
            agent = await asyncio.to_thread(agents.get_agent, admission.agent_id)
            if not agent["validation"]["valid"]:
                await ws.close(code=1008)
                return
            config = GuardrailsConfig.model_validate(agent.get("guardrails") or {})
            if config.compliance_mode == "rbi_recovery_2027" and (
                not admission.borrower
                or get_runtime_env("VAANISETU_TELEPHONY_CARRIER_RECORDING") != "1"
            ):
                await ws.close(code=1008)
                return
            rt = await asyncio.to_thread(runtime_getter)
            await ws.accept()
            transfer_key = (
                "plivo:" + ticket if provider == "plivo" else "exotel:" + admission.call_id
            )
            async with asyncio.timeout(3600):
                await _serve_call(
                    ws,
                    admission,
                    rt,
                    agent,
                    semaphore,
                    campaigns,
                    monitoring,
                    resolver,
                    lambda: record_transfer(transfer_key),
                    call_hub=hub,
                    https_base="https" + _public_base()[3:],
                )
            if ws.application_state == WebSocketState.CONNECTED:
                await ws.close(code=1000)
        except WebSocketDisconnect:
            logger.debug("Carrier disconnected")
        except (TimeoutError, KeyError, ValidationError, binascii.Error, ValueError) as exc:
            logger.warning(
                "Carrier stream closed with policy/validation error: %s", type(exc).__name__
            )
            await ws.close(code=1008)
        except RuntimeError:
            logger.exception("Carrier stream failed")
            await ws.close(code=1011)
        finally:
            guard.release(ip)

    return router
