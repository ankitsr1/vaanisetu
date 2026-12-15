"""WebSocket streaming S2S session handler & ASGI body-size DoS middleware."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from backend.core.hometown_resolver import HometownMatch, HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.asr_lid import IndicTranscribeASR
from backend.pipeline.clause_chunker import split_mt_streaming_clauses
from backend.pipeline.interfaces import (
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    BaseVAD,
    PipelineTurnMetrics,
    TTSChunk,
    VADSegment,
    synthesize_stream_resilient,
)
from backend.pipeline.punctuator import CadencePunctuator
from backend.pipeline.register_agent import RegisterToneAdapter, normalize_indian_asr_text
from backend.pipeline.translator import IsolatedIndicTrans2MT
from backend.pipeline.tts_stream import IndicSpeakStreamingTTS
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from backend.security.guard import (
    DEFAULT_WS_MAX_SESSION_SEC,
    MAX_JSON_BODY_BYTES,
    MAX_UPLOAD_BODY_BYTES,
    MAX_WS_BINARY_FRAME_BYTES,
    MAX_WS_TEXT_FRAME_BYTES,
)

DEFAULT_WS_IDLE_TIMEOUT_SEC = float(os.environ.get("WS_IDLE_TIMEOUT_SEC", "90.0"))


@dataclass
class PipelineRuntime:
    """Shared pipeline stage instances used across sessions."""

    vad_factory: Callable[[], BaseVAD]
    asr: BaseASR
    punctuator: BasePunctuator
    mt: BaseMT
    tts: BaseTTS


PipelineFactory = Callable[[], PipelineRuntime]


def build_default_runtime(
    *,
    models_dir: Path | None = None,
    mt_python: Path | None = None,
    device: str = "auto",
    enable_punctuator: bool = False,
    token_streaming: bool = True,
    resolver: HometownResolver | None = None,
) -> PipelineRuntime:
    """Construct concrete GPU-backed S2S pipeline stages for Colab/server deployment."""
    return PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=True),
        asr=IndicTranscribeASR(device=device, models_dir=models_dir),
        punctuator=CadencePunctuator(
            enabled=enable_punctuator, device=device, models_dir=models_dir
        ),
        mt=IsolatedIndicTrans2MT(
            mt_python=mt_python, device=device, models_dir=models_dir
        ),
        tts=IndicSpeakStreamingTTS(
            device=device,
            models_dir=models_dir,
            token_streaming=token_streaming,
            resolver=resolver,
        ),
    )


def _resolve_target(
    resolver: HometownResolver,
    *,
    hometown: str | None,
    target_lang: str | None,
    speaker: str | None,
) -> tuple[HometownMatch, str]:
    query = (hometown or "").strip() or (target_lang or "").strip() or "hi"
    match = resolver.resolve(query)
    req_speaker = (speaker or "auto").strip().lower()
    if req_speaker in {"", "auto", "female"}:
        resolved_speaker = match.language.female_voice
    elif req_speaker == "male":
        resolved_speaker = match.language.male_voice
    else:
        valid = {
            v.lower(): v
            for lang in resolver.list_languages()
            for v in (lang.female_voice, lang.male_voice)
        }
        canonical = valid.get(req_speaker)
        if canonical is None:
            raise ValueError(f"Unverified speaker {speaker!r}")
        resolved_speaker = canonical
    return match, resolved_speaker


class S2SSessionHandler:
    """Per-WebSocket full-duplex speech translation controller with barge-in."""

    def __init__(
        self,
        websocket: WebSocket,
        runtime: PipelineRuntime,
        resolver: HometownResolver,
        *,
        initial_match: HometownMatch,
        initial_speaker: str,
        initial_tone: str = "neutral",
        initial_domain: str = "general",
        initial_asr_mode: str = "transcribe",
        initial_cache_bypass: bool = False,
        tone_adapter: RegisterToneAdapter | None = None,
        gateway: InferenceGateway | None = None,
        max_binary_frame_bytes: int = MAX_WS_BINARY_FRAME_BYTES,
        max_text_frame_bytes: int = MAX_WS_TEXT_FRAME_BYTES,
        idle_timeout_sec: float | None = None,
        max_session_sec: float | None = None,
        gpu_semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        self.ws = websocket
        self.runtime = runtime
        self.resolver = resolver
        self.vad = runtime.vad_factory()
        self.target_match = initial_match
        self.speaker = initial_speaker
        self.tone_adapter = tone_adapter or RegisterToneAdapter()
        self.tone = self.tone_adapter.parse_tone(initial_tone).value
        self.domain = self.tone_adapter.parse_domain(initial_domain).value
        self.asr_mode = self.tone_adapter.parse_asr_mode(initial_asr_mode).value
        self.cache_bypass = bool(initial_cache_bypass)
        self.gateway = gateway
        self.max_binary_frame_bytes = max_binary_frame_bytes
        self.max_text_frame_bytes = max_text_frame_bytes
        self.idle_timeout_sec = (
            DEFAULT_WS_IDLE_TIMEOUT_SEC if idle_timeout_sec is None else idle_timeout_sec
        )
        self.max_session_sec = (
            DEFAULT_WS_MAX_SESSION_SEC if max_session_sec is None else max_session_sec
        )
        self._gpu_semaphore = gpu_semaphore or asyncio.Semaphore(
            max(1, int(os.environ.get("VAANISETU_GPU_CONCURRENCY", "1")))
        )
        self._send_lock = asyncio.Lock()
        self._turn_queue: asyncio.Queue[VADSegment | None] = asyncio.Queue()
        self._active_cancel: threading.Event | None = None

    async def _send_json(self, payload: dict[str, Any]) -> None:
        async with self._send_lock:
            await self.ws.send_text(json.dumps(payload, ensure_ascii=False))

    async def _send_bytes(self, payload: bytes) -> None:
        async with self._send_lock:
            await self.ws.send_bytes(payload)

    def trigger_barge_in(self) -> None:
        """Cancel any active synthesis turn and drop queued unstarted turns."""
        if self._active_cancel is not None:
            self._active_cancel.set()
        self.vad.reset()
        while True:
            try:
                queued = self._turn_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if queued is None:
                self._turn_queue.put_nowait(None)
                break
            self._turn_queue.task_done()

    async def _process_turn(self, segment: VADSegment) -> None:
        turn_start = time.perf_counter()
        cancel_event = threading.Event()
        self._active_cancel = cancel_event

        try:
            asr_t0 = time.perf_counter()
            vad_ms = round(max(0.0, (asr_t0 - turn_start) * 1000.0), 2)
            asr_res = await asyncio.to_thread(
                self.runtime.asr.transcribe_pcm16,
                segment.pcm16_bytes,
                sample_rate=segment.sample_rate,
                voiced_duration_sec=segment.voiced_duration_sec,
            )
            if self.gateway is not None:
                self.gateway.registry.record_call("asr_indicconformer", asr_res.asr_ms)
            await self._send_json(
                {
                    "type": "lid",
                    "lang": asr_res.lang,
                    "confidence": round(asr_res.confidence, 4),
                    "hysteresis_held": asr_res.hysteresis_held,
                    "skipped_short_clip": asr_res.lid_skipped_short_clip,
                }
            )
            if cancel_event.is_set() or not asr_res.text.strip():
                return

            clean_asr_text = normalize_indian_asr_text(
                asr_res.text,
                detected_lang=asr_res.lang,
                domain=self.domain,
            )
            asr_display_text = self.tone_adapter.apply_asr_mode(
                clean_asr_text, mode=self.asr_mode, domain=self.domain
            )
            await self._send_json(
                {
                    "type": "asr",
                    "text": asr_display_text,
                    "lang": asr_res.lang,
                    "asr_mode": self.asr_mode,
                    "asr_ms": asr_res.asr_ms,
                }
            )
            if cancel_event.is_set():
                return

            if self.asr_mode == "verbatim":
                punctuated_text = clean_asr_text.strip()
            else:
                punctuated_text = await asyncio.to_thread(
                    self.runtime.punctuator.restore, clean_asr_text, asr_res.lang
                )
            mt_input = self.tone_adapter.prepare_for_mt(
                punctuated_text, tone=self.tone, domain=self.domain
            )
            src_info = self.resolver.get_language(asr_res.lang)
            tgt_info = self.target_match.language

            mt_t0 = time.perf_counter()
            mt_sig = inspect.signature(self.runtime.mt.translate)
            supports_bypass = "cache_bypass" in mt_sig.parameters

            def _run_mt(src_text: str) -> str:
                if supports_bypass:
                    return self.runtime.mt.translate(
                        src_text,
                        src_info.flores_code,
                        tgt_info.flores_code,
                        cache_bypass=self.cache_bypass,
                    )
                return self.runtime.mt.translate(
                    src_text,
                    src_info.flores_code,
                    tgt_info.flores_code,
                )

            src_clauses = split_mt_streaming_clauses(mt_input, min_clause_chars=10)
            loop = asyncio.get_running_loop()
            chunk_queue: asyncio.Queue[TTSChunk | BaseException | None] = asyncio.Queue()

            mt_ms = 0.0
            rest_mt_task: asyncio.Task[None] | None = None

            if len(src_clauses) >= 2 and len(mt_input.strip()) >= 20:
                import queue as std_queue  # noqa: PLC0415

                translated_clauses_q: std_queue.Queue[str | None] = std_queue.Queue()
                raw_tr0 = await asyncio.to_thread(_run_mt, src_clauses[0])
                tr0 = self.tone_adapter.post_process_mt(
                    raw_tr0, tgt_lang=tgt_info.code, tone=self.tone
                )
                mt_clause1_ms = round((time.perf_counter() - mt_t0) * 1000.0, 2)
                tts_t0 = time.perf_counter()
                if tr0.strip():
                    translated_clauses_q.put(tr0.strip())
                    await self._send_json(
                        {
                            "type": "mt_partial",
                            "text": tr0.strip(),
                            "src_flores": src_info.flores_code,
                            "tgt_flores": tgt_info.flores_code,
                            "mt_clause1_ms": mt_clause1_ms,
                        }
                    )

                def _tts_stream_clauses_producer() -> None:
                    try:
                        while True:
                            clause_str = translated_clauses_q.get()
                            if clause_str is None or cancel_event.is_set():
                                break
                            for chunk in synthesize_stream_resilient(
                                self.runtime.tts,
                                clause_str,
                                tgt_lang=tgt_info.code,
                                speaker=self.speaker,
                                cancel_event=cancel_event,
                                cache_bypass=self.cache_bypass,
                            ):
                                loop.call_soon_threadsafe(chunk_queue.put_nowait, chunk)
                                if cancel_event.is_set():
                                    break
                    except Exception as exc:  # noqa: BLE001 - forward worker exception across queue
                        loop.call_soon_threadsafe(chunk_queue.put_nowait, exc)
                    finally:
                        loop.call_soon_threadsafe(chunk_queue.put_nowait, None)

                async def _translate_remaining_clauses() -> None:
                    nonlocal mt_ms
                    rest_pieces: list[str] = []
                    try:
                        tail_clauses = src_clauses[1:]
                        for tail_chunk in tail_clauses:
                            if cancel_event.is_set():
                                break
                            clean_tail = tail_chunk.strip()
                            if not clean_tail:
                                continue
                            raw_part = await asyncio.to_thread(_run_mt, clean_tail)
                            tr_part = (
                                self.tone_adapter.post_process_mt(
                                    raw_part, tgt_lang=tgt_info.code, tone=self.tone
                                )
                                if raw_part.strip()
                                else ""
                            )
                            if tr_part.strip() and not cancel_event.is_set():
                                clean_tr = tr_part.strip()
                                rest_pieces.append(clean_tr)
                                translated_clauses_q.put(clean_tr)
                    finally:
                        translated_clauses_q.put(None)

                    translated_full = " ".join(
                        part for part in (tr0.strip(), *rest_pieces) if part
                    ).strip()
                    mt_ms = round((time.perf_counter() - mt_t0) * 1000.0, 2)
                    if self.gateway is not None:
                        self.gateway.registry.record_call("mt_indictrans2_ct2", mt_ms)
                    await self._send_json(
                        {
                            "type": "mt",
                            "text": translated_full,
                            "src_flores": src_info.flores_code,
                            "tgt_flores": tgt_info.flores_code,
                            "mt_ms": mt_ms,
                            "mt_clause1_ms": mt_clause1_ms,
                        }
                    )

                producer_task = asyncio.create_task(
                    asyncio.to_thread(_tts_stream_clauses_producer)
                )
                rest_mt_task = asyncio.create_task(_translate_remaining_clauses())
            else:
                raw_translated = await asyncio.to_thread(_run_mt, mt_input)
                translated = self.tone_adapter.post_process_mt(
                    raw_translated, tgt_lang=tgt_info.code, tone=self.tone
                )
                mt_ms = round((time.perf_counter() - mt_t0) * 1000.0, 2)
                if self.gateway is not None:
                    self.gateway.registry.record_call("mt_indictrans2_ct2", mt_ms)
                await self._send_json(
                    {
                        "type": "mt",
                        "text": translated,
                        "src_flores": src_info.flores_code,
                        "tgt_flores": tgt_info.flores_code,
                        "mt_ms": mt_ms,
                    }
                )
                if cancel_event.is_set() or not translated.strip():
                    return
                tts_t0 = time.perf_counter()

                def _tts_producer() -> None:
                    try:
                        for chunk in synthesize_stream_resilient(
                            self.runtime.tts,
                            translated,
                            tgt_lang=tgt_info.code,
                            speaker=self.speaker,
                            cancel_event=cancel_event,
                            cache_bypass=self.cache_bypass,
                        ):
                            loop.call_soon_threadsafe(chunk_queue.put_nowait, chunk)
                            if cancel_event.is_set():
                                break
                    except Exception as exc:  # noqa: BLE001 - forward worker exception across queue
                        loop.call_soon_threadsafe(chunk_queue.put_nowait, exc)
                    finally:
                        loop.call_soon_threadsafe(chunk_queue.put_nowait, None)

                producer_task = asyncio.create_task(asyncio.to_thread(_tts_producer))

            ttfa_ms: float | None = None
            tts_ttfa_ms: float | None = None
            total_audio_bytes = 0

            while True:
                item = await chunk_queue.get()
                if item is None:
                    break
                if isinstance(item, BaseException):
                    if rest_mt_task is not None and not rest_mt_task.done():
                        await rest_mt_task
                    raise item
                if cancel_event.is_set():
                    continue
                if ttfa_ms is None:
                    now = time.perf_counter()
                    ttfa_ms = round((now - turn_start) * 1000.0, 2)
                    tts_ttfa_ms = round((now - tts_t0) * 1000.0, 2)
                total_audio_bytes += len(item.pcm16_bytes)
                await self._send_bytes(item.pcm16_bytes)

            if rest_mt_task is not None:
                await rest_mt_task
            await producer_task
            tts_ms = round((time.perf_counter() - tts_t0) * 1000.0, 2)
            if self.gateway is not None:
                self.gateway.registry.record_call("tts_mithi_v1", tts_ms)
            out_sec = (total_audio_bytes / 2) / float(self.runtime.tts.sample_rate)
            rtf = round((tts_ms / 1000.0) / out_sec, 4) if out_sec > 0 else 0.0

            await self._send_json({"type": "audio_end", "cancelled": cancel_event.is_set()})
            if not cancel_event.is_set():
                metrics = PipelineTurnMetrics(
                    src_lang=src_info.code,
                    tgt_lang=tgt_info.code,
                    tts_speaker=self.speaker,
                    asr_ms=asr_res.asr_ms,
                    mt_ms=mt_ms,
                    tts_ms=tts_ms,
                    ttfa_ms=ttfa_ms if ttfa_ms is not None else round(tts_ms + mt_ms, 2),
                    input_duration_sec=round(segment.duration_sec, 3),
                    output_duration_sec=round(out_sec, 3),
                    rtf=rtf,
                )
                await self._send_json(
                    {
                        "type": "metrics",
                        **metrics.__dict__,
                        "vad_ms": vad_ms,
                        "tts_ttfa_ms": tts_ttfa_ms if tts_ttfa_ms is not None else tts_ms,
                        "tts_total_ms": tts_ms,
                        "e2e_ttfa_ms": metrics.ttfa_ms,
                        "asr_mode": self.asr_mode,
                        "domain": self.domain,
                        "profile": os.environ.get("VAANISETU_PROFILE", "cloud_l4"),
                        "license_mode": os.environ.get("VAANISETU_LICENSE_MODE", "open"),
                    }
                )
        finally:
            if self._active_cancel is cancel_event:
                self._active_cancel = None

    async def _worker_loop(self) -> None:
        while True:
            segment = await self._turn_queue.get()
            try:
                if segment is None:
                    return
                async with self._gpu_semaphore:
                    await self._process_turn(segment)
            except Exception as exc:  # noqa: BLE001 - surface turn error over WS instead of silent drop
                await self._send_json({"type": "error", "detail": f"{type(exc).__name__}: {exc}"})
            finally:
                self._turn_queue.task_done()

    async def run(self) -> None:
        """Accept incoming WebSocket audio/control messages until disconnect."""
        await self._send_json(
            {
                "type": "ready",
                "target": self.target_match.to_dict(),
                "speaker": self.speaker,
                "asr_mode": self.asr_mode,
            }
        )
        session_start = time.monotonic()
        worker = asyncio.create_task(self._worker_loop())
        try:
            while True:
                wait_timeout: float | None = None
                timeout_reason = "idle_timeout"
                cap_reached = False
                if self.max_session_sec > 0:
                    remaining_cap = self.max_session_sec - (time.monotonic() - session_start)
                    if remaining_cap <= 0:
                        if self._active_cancel is None and self._turn_queue.empty():
                            await self._send_json(
                                {
                                    "type": "session_limit",
                                    "message": (
                                        "Session reached max duration to protect GPU credits; "
                                        "tap Speak to reconnect."
                                    ),
                                }
                            )
                            await self.ws.close(code=1000)
                            break
                        cap_reached = True
                        wait_timeout = 0.05
                        timeout_reason = "session_limit"
                    else:
                        wait_timeout = remaining_cap
                        timeout_reason = "session_limit"

                if (
                    not cap_reached
                    and self.idle_timeout_sec > 0
                    and (wait_timeout is None or self.idle_timeout_sec < wait_timeout)
                ):
                    wait_timeout = self.idle_timeout_sec
                    timeout_reason = "idle_timeout"

                if wait_timeout is not None:
                    try:
                        msg = await asyncio.wait_for(self.ws.receive(), timeout=wait_timeout)
                    except TimeoutError:
                        if self._active_cancel is not None or not self._turn_queue.empty():
                            continue
                        notice = (
                            {
                                "type": "session_limit",
                                "message": (
                                    "Session reached max duration to protect GPU credits; "
                                    "tap Speak to reconnect."
                                ),
                            }
                            if timeout_reason == "session_limit"
                            else {
                                "type": "idle_timeout",
                                "message": (
                                    "Session paused after inactivity to save GPU; "
                                    "tap Speak to reconnect."
                                ),
                            }
                        )
                        await self._send_json(notice)
                        await self.ws.close(code=1000)
                        break
                else:
                    msg = await self.ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break

                raw_bytes = msg.get("bytes")
                if raw_bytes:
                    if cap_reached:
                        continue
                    if len(raw_bytes) > self.max_binary_frame_bytes:
                        await self._send_json(
                            {
                                "type": "error",
                                "detail": (
                                    f"Audio frame size {len(raw_bytes)} exceeds "
                                    f"{self.max_binary_frame_bytes} byte safety limit"
                                ),
                            }
                        )
                        await self.ws.close(code=1009)
                        break
                    for seg in self.vad.process_frame(raw_bytes):
                        await self._turn_queue.put(seg)
                    continue

                raw_text = msg.get("text")
                if not raw_text:
                    continue
                if len(raw_text.encode("utf-8")) > self.max_text_frame_bytes:
                    await self._send_json(
                        {"type": "error", "detail": "Control frame exceeds 64 KiB limit"}
                    )
                    await self.ws.close(code=1009)
                    break

                try:
                    cmd = json.loads(raw_text)
                except json.JSONDecodeError:
                    await self._send_json({"type": "error", "detail": "Invalid JSON control frame"})
                    continue

                kind = str(cmd.get("type", "")).lower()
                if kind == "config":
                    try:
                        match, spk = _resolve_target(
                            self.resolver,
                            hometown=cmd.get("hometown"),
                            target_lang=cmd.get("target_lang"),
                            speaker=cmd.get("speaker") or self.speaker,
                        )
                        next_tone = self.tone_adapter.parse_tone(
                            cmd.get("tone") or self.tone
                        ).value
                        next_domain = self.tone_adapter.parse_domain(
                            cmd.get("domain") or self.domain
                        ).value
                        next_asr_mode = self.tone_adapter.parse_asr_mode(
                            cmd.get("asr_mode") or self.asr_mode
                        ).value
                        self.target_match = match
                        self.speaker = spk
                        self.tone = next_tone
                        self.domain = next_domain
                        self.asr_mode = next_asr_mode
                        if "cache_bypass" in cmd:
                            self.cache_bypass = bool(cmd["cache_bypass"])
                        await self._send_json(
                            {
                                "type": "config_ack",
                                "target": match.to_dict(),
                                "speaker": spk,
                                "tone": next_tone,
                                "domain": next_domain,
                                "asr_mode": next_asr_mode,
                                "cache_bypass": self.cache_bypass,
                            }
                        )
                    except ValueError as exc:
                        await self._send_json({"type": "error", "detail": str(exc)})
                elif kind == "flush":
                    flushed = self.vad.flush()
                    if flushed is not None:
                        await self._turn_queue.put(flushed)
                elif kind == "barge_in":
                    self.trigger_barge_in()
                    await self._send_json({"type": "barge_in_ack"})
                else:
                    await self._send_json(
                        {"type": "error", "detail": f"Unsupported control type {kind!r}"}
                    )
        except WebSocketDisconnect:
            logging.getLogger(__name__).debug("S2S WebSocket client disconnected cleanly")
        finally:
            self.trigger_barge_in()
            self.runtime.asr.reset_session()
            await self._turn_queue.put(None)
            await worker


class _PayloadTooLargeError(Exception):
    """Raised when streaming HTTP body exceeds byte cap."""


class BodySizeLimitMiddleware:
    """ASGI memory-DoS guard capping JSON (1 MiB) and multipart uploads (16 MiB)."""

    def __init__(
        self,
        app_asgi: Any,
        *,
        max_json_bytes: int = MAX_JSON_BODY_BYTES,
        max_upload_bytes: int = MAX_UPLOAD_BODY_BYTES,
    ) -> None:
        self.app = app_asgi
        self.max_json_bytes = max_json_bytes
        self.max_upload_bytes = max_upload_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("method", "GET") not in {
            "POST",
            "PUT",
            "PATCH",
        }:
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        ctype = headers.get(b"content-type", b"").decode("latin1").lower()
        base_ctype = ctype.split(";")[0].strip()
        req_path = str(scope.get("path") or "")
        limit = self.max_upload_bytes if "multipart/form-data" in ctype else self.max_json_bytes
        if req_path == "/v1/documents/opd-prescription" and base_ctype in {
            "application/octet-stream",
            "image/jpeg",
            "image/png",
            "image/webp",
            "image/gif",
            "image/bmp",
            "image/x-ms-bmp",
        }:
            limit = min(self.max_upload_bytes, 15 * 1024 * 1024)
        elif req_path == "/v1/opd/extract" and base_ctype in {
            "application/octet-stream",
            "application/pdf",
            "application/json",
            "image/jpeg",
            "image/png",
            "image/webp",
        }:
            limit = min(self.max_upload_bytes, 14 * 1024 * 1024)
        elif req_path == "/v1/opd/batch" and base_ctype == "application/json":
            limit = self.max_upload_bytes
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl.decode("ascii")) > limit:
                    resp = JSONResponse(
                        {"detail": f"Request payload exceeds {limit // (1024 * 1024)} MiB limit"},
                        status_code=413,
                    )
                    await resp(scope, receive, send)
                    return
            except ValueError:
                logging.getLogger(__name__).debug("Ignoring invalid Content-Length header")

        received = 0

        async def _guarded_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                body = message.get("body", b"")
                received += len(body)
                if received > limit:
                    raise _PayloadTooLargeError
            return message

        try:
            await self.app(scope, _guarded_receive, send)
        except _PayloadTooLargeError:
            resp = JSONResponse(
                {"detail": f"Request payload exceeds {limit // (1024 * 1024)} MiB limit"},
                status_code=413,
            )
            await resp(scope, receive, send)
