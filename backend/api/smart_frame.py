"""Hardened FastAPI REST & bidirectional AR HUD WebSocket router (/api/v1/smart-frame/*)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import math
import threading
import time
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.audio_ingest import encode_pcm16_to_wav_bytes
from backend.pipeline.document_ai import DocumentAIProcessor, redact_document_pii
from backend.pipeline.register_agent import RegisterToneAdapter, normalize_indian_asr_text
from backend.pipeline.smart_frame import (
    MAX_WS_HUD_FRAME_BYTES,
    SMART_FRAME_SCENARIOS,
    SmartFrameValidationError,
    SpatialAnchorTracker,
    analyze_ar_frame,
    invoke_wearable_agent_mesh,
    resolve_vision_detector_info,
)
from backend.pipeline.smart_frame_vision_bridge import (
    MAX_QVISION_UPLOAD_BYTES,
    _decode_qvision_bytes_in_ram,
    run_unified_qvision_extraction,
)
from backend.security.guard import (
    ConcurrentStreamGuard,
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
)
from backend.security.ip_stealth import (
    sanitize_public_error,
    sanitize_public_payload,
    sanitize_public_text,
)
from backend.storage.category_store import DocumentCategoryStore

logger = logging.getLogger(__name__)


class WearableMeshRequest(BaseModel):
    """Strict Pydantic request for Wearable AI Agent Mesh camera+voice Q&A."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=2, max_length=500)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    hometown: str = Field(default="", max_length=64)
    scenario: str = Field(default="auto", max_length=32)
    scene_summary: str = Field(default="", max_length=4000)
    detected_texts: list[str] = Field(default_factory=list, max_length=24)
    objects: list[str] = Field(default_factory=list, max_length=24)
    speak_answer: bool = Field(default=False)


def create_smart_frame_router(
    *,
    runtime_getter: Callable[[], Any],
    gateway: InferenceGateway,
    resolver: HometownResolver,
    security_policy: SecurityPolicy,
    tone_adapter: RegisterToneAdapter,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
    session_guard: SessionAdmissionGuard | None = None,
    doc_processor: DocumentAIProcessor | None = None,
    category_store: DocumentCategoryStore | None = None,
    stream_guard: ConcurrentStreamGuard | None = None,
) -> APIRouter:
    """Create FastAPI router exposing Smart AI Frame multimodal REST and AR HUD WebSocket."""
    router = APIRouter(prefix="/api/v1/smart-frame", tags=["smart-frame"])
    sf_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    hud_guard = session_guard or SessionAdmissionGuard(max_sessions=32, max_per_ip=4)
    shared_stream_guard = stream_guard or ConcurrentStreamGuard(max_total=16, max_per_ip=3)
    shared_gpu_sem = gpu_semaphore or asyncio.Semaphore(1)
    shared_proc = doc_processor or DocumentAIProcessor(
        resolver=resolver, tone_adapter=tone_adapter
    )
    shared_cat_store = category_store or DocumentCategoryStore()

    async def _read_validated_frame(upload: UploadFile | None) -> tuple[bytes, str]:
        if upload is None:
            raise HTTPException(status_code=400, detail="Missing frame upload file")
        raw = await upload.read(MAX_QVISION_UPLOAD_BYTES + 1)
        if len(raw) > MAX_QVISION_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Frame exceeds {MAX_QVISION_UPLOAD_BYTES // (1024 * 1024)} MiB RAM limit",
            )
        fname = upload.filename or "frame.jpg"
        return raw, fname

    def _parse_bool_flag(raw_val: str | bool | None, default: bool) -> bool:
        if isinstance(raw_val, bool):
            return raw_val
        if raw_val is None or str(raw_val).strip() == "":
            return default
        return str(raw_val).strip().lower() in ("1", "true", "yes", "on")

    def _guard_http(request: Request) -> str:
        return security_policy.enforce_http_guard(
            request,
            rate_limiter=sf_rl,
            key_prefix="sf",
            rate_detail="Smart Frame rate limit exceeded",
        )

    @router.get("/capabilities")
    async def smart_frame_capabilities() -> dict[str, Any]:
        return sanitize_public_payload(
            {
                "brand": "Smart AI Frame (Q-Translate AI · Q-Vision AI · Q-AR Nexus)",
                "pillars": ["Q-Translate AI", "Q-Vision AI", "Q-AR Nexus"],
                "detector": resolve_vision_detector_info(),
                "scenarios": list(SMART_FRAME_SCENARIOS),
                "languages": len(resolver.list_languages()),
                "bytes_stored_on_disk": 0,
                "dpdp_pii_redaction": True,
                "third_party_ai_proxies": 0,
                "agpl_engines": 0,
                "max_frame_bytes": MAX_QVISION_UPLOAD_BYTES,
                "ws_frame_cap_bytes": MAX_WS_HUD_FRAME_BYTES,
            }
        )

    @router.post("/analyze-frame")
    async def analyze_frame_endpoint(
        request: Request,
        file: Annotated[UploadFile | None, File()] = None,
        image: Annotated[UploadFile | None, File()] = None,
        target_lang: Annotated[str, Form()] = "en",
        hometown: Annotated[str, Form()] = "",
        scenario: Annotated[str, Form()] = "auto",
        scenario_id: Annotated[str, Form()] = "",
        redact_pii: Annotated[str, Form()] = "false",
        translate_enabled: Annotated[str, Form()] = "true",
        force_auto_crop: Annotated[str, Form()] = "true",
        speak_cue: Annotated[str, Form()] = "false",
    ) -> dict[str, Any]:
        _guard_http(request)
        raw, fname = await _read_validated_frame(file or image)
        rt = runtime_getter()
        eff_scenario = (scenario_id or scenario or "auto").strip()
        eff_redact = _parse_bool_flag(redact_pii, False)
        eff_translate = _parse_bool_flag(translate_enabled, True)
        eff_crop = _parse_bool_flag(force_auto_crop, True)
        eff_speak = _parse_bool_flag(speak_cue, False)

        def _run_frame() -> dict[str, Any]:
            return run_unified_qvision_extraction(
                image_bytes=raw,
                filename=fname,
                scenario=eff_scenario,
                doc_processor=shared_proc,
                category_store=shared_cat_store,
                mt_stage=rt.mt,
                tts_stage=rt.tts if eff_speak else None,
                resolver=resolver,
                tone_adapter=tone_adapter,
                target_lang=target_lang,
                hometown=hometown,
                translate_enabled=eff_translate,
                redact_pii=eff_redact,
                speak_cue=eff_speak,
                force_auto_crop=eff_crop,
            )

        try:
            async with shared_gpu_sem:
                out = await asyncio.to_thread(_run_frame)
            gateway.registry.record_call("vision_q_vision_edge", out["stage_ms"]["ocr_ms"])
            gateway.registry.record_call("ar_nexus_fusion", out["stage_ms"]["total_ms"])
            return sanitize_public_payload(out)
        except SmartFrameValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=sanitize_public_error(exc)) from exc

    @router.post("/analyze-frame-stream")
    async def analyze_smart_frame_stream_endpoint(
        request: Request,
        file: Annotated[UploadFile | None, File()] = None,
        image: Annotated[UploadFile | None, File()] = None,
        target_lang: Annotated[str, Form()] = "en",
        hometown: Annotated[str, Form()] = "",
        scenario: Annotated[str, Form()] = "auto",
        scenario_id: Annotated[str, Form()] = "",
        redact_pii: Annotated[str, Form()] = "false",
        pii_mask: Annotated[str, Form()] = "",
        translate_enabled: Annotated[str, Form()] = "true",
        force_auto_crop: Annotated[str, Form()] = "true",
        speak_cue: Annotated[str, Form()] = "false",
    ) -> StreamingResponse:
        client_ip = _guard_http(request)
        raw_bytes, fname = await _read_validated_frame(file or image)

        # Validate magic bytes + pre-decode dimensions (24MP / 10,000px) upfront before streaming
        try:
            bgr_arr, _fmt, parsed_dpi = await asyncio.to_thread(
                _decode_qvision_bytes_in_ram, raw_bytes, filename=fname
            )
        except SmartFrameValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        eff_scenario = (scenario_id or scenario or "auto").strip()
        eff_redact = _parse_bool_flag(pii_mask if pii_mask.strip() else redact_pii, False)
        eff_translate = _parse_bool_flag(translate_enabled, True)
        eff_crop = _parse_bool_flag(force_auto_crop, True)
        eff_speak = _parse_bool_flag(speak_cue, False)
        rt = runtime_getter()
        if not shared_stream_guard.acquire(client_ip):
            raise HTTPException(
                status_code=429,
                detail="Concurrent Q-Vision SSE stream limit reached for client IP.",
            )

        def _fmt_sse(ev_name: str, payload_obj: dict[str, Any]) -> str:
            return f"event: {ev_name}\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"

        async def _stream_inner() -> AsyncIterator[str]:
            t0 = time.perf_counter()
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
            cancel_event = threading.Event()
            completed_cleanly = False

            def _cb(
                stage_name: str, pct: int, msg: str, dur_ms: float | None = None
            ) -> None:
                if cancel_event.is_set() or stage_name == "completed":
                    return
                ev_payload: dict[str, Any] = {
                    "stage": stage_name,
                    "percent": int(pct),
                    "message": sanitize_public_text(msg),
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }
                if dur_ms is not None:
                    ev_payload["duration_ms"] = dur_ms
                loop.call_soon_threadsafe(queue.put_nowait, ("stage", ev_payload))

            async def _produce() -> None:
                try:
                    async with shared_gpu_sem:
                        out = await asyncio.to_thread(
                            run_unified_qvision_extraction,
                            image_bgr=bgr_arr,
                            filename=fname,
                            scenario=eff_scenario,
                            doc_processor=shared_proc,
                            category_store=shared_cat_store,
                            mt_stage=rt.mt,
                            tts_stage=rt.tts if eff_speak else None,
                            resolver=resolver,
                            tone_adapter=tone_adapter,
                            declared_dpi=parsed_dpi,
                            target_lang=target_lang,
                            hometown=hometown,
                            translate_enabled=eff_translate,
                            redact_pii=eff_redact,
                            speak_cue=eff_speak,
                            force_auto_crop=eff_crop,
                            progress_cb=_cb,
                        )
                    gateway.registry.record_call(
                        "vision_q_vision_edge", out["stage_ms"]["ocr_ms"]
                    )
                    gateway.registry.record_call(
                        "ar_nexus_fusion", out["stage_ms"]["total_ms"]
                    )
                    pub_out = sanitize_public_payload(out)
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        (
                            "complete",
                            {
                                **pub_out,
                                "stage": "completed",
                                "percent": 100,
                                "message": "Extraction complete · Clean Output Ready",
                                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                                "result": pub_out,
                            },
                        ),
                    )
                except SmartFrameValidationError as exc:
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        (
                            "error",
                            {"detail": sanitize_public_error(exc), "status_code": exc.status_code},
                        ),
                    )
                except Exception:
                    logger.exception("Smart Frame streaming analysis failed")
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        (
                            "error",
                            {
                                "detail": "Smart Frame streaming analysis failed.",
                                "status_code": 500,
                            },
                        ),
                    )
                finally:
                    loop.call_soon_threadsafe(queue.put_nowait, None)

            prod_task = asyncio.create_task(_produce())
            try:
                while True:
                    if await request.is_disconnected():
                        cancel_event.set()
                        break
                    try:
                        item = await asyncio.wait_for(queue.get(), timeout=0.4)
                    except TimeoutError:
                        continue
                    if item is None:
                        completed_cleanly = True
                        break
                    ev_name, payload_obj = item
                    yield _fmt_sse(ev_name, payload_obj)
                    if ev_name in {"complete", "error"}:
                        completed_cleanly = True
                        break
            finally:
                if not completed_cleanly:
                    cancel_event.set()
                    if not prod_task.done():
                        prod_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await prod_task

        async def _event_stream() -> AsyncIterator[str]:
            try:
                async for chunk in _stream_inner():
                    yield chunk
            finally:
                shared_stream_guard.release(client_ip)

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, private, must-revalidate",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post("/agent-mesh")
    async def wearable_agent_mesh_endpoint(
        payload: WearableMeshRequest, request: Request
    ) -> dict[str, Any]:
        _guard_http(request)
        rt = runtime_getter()
        t0 = time.perf_counter()
        try:
            async with shared_gpu_sem:
                res = await asyncio.to_thread(
                    invoke_wearable_agent_mesh,
                    question=payload.question,
                    target_lang=payload.target_lang,
                    hometown=payload.hometown,
                    scene_summary=payload.scene_summary,
                    detected_texts=payload.detected_texts,
                    objects=payload.objects,
                    scenario=payload.scenario,
                    speak_answer=payload.speak_answer,
                    mt_stage=rt.mt,
                    tts_stage=rt.tts if payload.speak_answer else None,
                    resolver=resolver,
                    tone_adapter=tone_adapter,
                )
            gateway.registry.record_call(
                "ar_nexus_fusion", round((time.perf_counter() - t0) * 1000.0, 2)
            )
            return res
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=sanitize_public_error(exc)) from exc

    @router.websocket("/hud")
    async def smart_frame_hud_ws(
        websocket: WebSocket,
        target_lang: str = Query(default="hi"),
        hometown: str = Query(default=""),
        scenario: str = Query(default="auto"),
        redact_pii: bool = Query(default=True),
    ) -> None:
        ok, sec_err = security_policy.validate_ws_handshake(websocket)
        if not ok:
            await websocket.close(code=1008, reason=sec_err[:120])
            return
        client_ip = security_policy.extract_client_ip(websocket)
        if not hud_guard.try_acquire(client_ip):
            await websocket.close(code=1008, reason="Max concurrent HUD sessions per IP reached")
            return

        await websocket.accept()
        tracker = SpatialAnchorTracker()
        send_lock = asyncio.Lock()

        async def _send_hud(payload: dict[str, Any]) -> None:
            async with send_lock:
                await websocket.send_text(json.dumps(payload, ensure_ascii=False))

        try:
            tgt_query = (hometown or "").strip() or (target_lang or "hi").strip()
            active_match = resolver.resolve(tgt_query)
            active_scenario = scenario if scenario in SMART_FRAME_SCENARIOS else "auto"
            active_redact = bool(redact_pii)

            await _send_hud(
                {
                    "type": "hud_ready",
                    "target": active_match.to_dict(),
                    "scenario": active_scenario,
                    "redact_pii": active_redact,
                    "ws_frame_cap_bytes": MAX_WS_HUD_FRAME_BYTES,
                    "tracker": {"max_anchors": tracker.max_anchors, "alpha": tracker.alpha},
                    "zero_disk_retained": True,
                }
            )

            async def _handle_binary_frame(
                raw_frame: bytes, scen_override: str | None = None
            ) -> None:
                rt = runtime_getter()

                def _proc() -> dict[str, Any]:
                    return analyze_ar_frame(
                        raw_frame,
                        filename="hud_frame.jpg",
                        target_lang=active_match.language.code,
                        scenario=scen_override or active_scenario,
                        redact_pii=active_redact,
                        mt_stage=rt.mt,
                        resolver=resolver,
                        tone_adapter=tone_adapter,
                        tracker=tracker,
                    ).to_dict()

                async with shared_gpu_sem:
                    result = await asyncio.to_thread(_proc)
                await _send_hud({"type": "hud_frame", **result})

            ws_started = time.monotonic()
            while True:
                elapsed_s = time.monotonic() - ws_started
                if elapsed_s >= security_policy.ws_max_session_sec:
                    await websocket.close(code=1000, reason="Session duration limit reached")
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
                if raw_bytes is not None:
                    if len(raw_bytes) > MAX_WS_HUD_FRAME_BYTES:
                        await _send_hud(
                            {"type": "error", "detail": "HUD binary frame exceeds 256 KiB cap"}
                        )
                        await websocket.close(code=1009, reason="HUD frame exceeds 256 KiB cap")
                        return
                    try:
                        await _handle_binary_frame(raw_bytes)
                    except SmartFrameValidationError as exc:
                        await _send_hud({"type": "error", "detail": exc.detail})
                    continue

                raw_text = msg.get("text")
                if raw_text is None:
                    continue
                if len(raw_text.encode("utf-8")) > MAX_WS_HUD_FRAME_BYTES:
                    await _send_hud(
                        {"type": "error", "detail": "HUD control frame exceeds 256 KiB cap"}
                    )
                    await websocket.close(code=1009, reason="HUD frame exceeds 256 KiB cap")
                    return
                try:
                    cmd = json.loads(raw_text)
                except json.JSONDecodeError:
                    await _send_hud({"type": "error", "detail": "Malformed HUD JSON frame"})
                    continue
                if not isinstance(cmd, dict):
                    continue
                ctype = str(cmd.get("type") or "").strip().lower()
                if ctype == "ping":
                    await _send_hud({"type": "pong"})
                elif ctype == "config":
                    try:
                        active_match = resolver.resolve(
                            str(cmd.get("hometown") or "").strip()
                            or str(cmd.get("target_lang") or active_match.language.code).strip()
                        )
                    except ValueError as exc:
                        await _send_hud({"type": "error", "detail": str(exc)})
                        continue
                    req_scen = str(cmd.get("scenario") or active_scenario).strip().lower()
                    if req_scen in SMART_FRAME_SCENARIOS:
                        active_scenario = req_scen
                    if "redact_pii" in cmd:
                        active_redact = bool(cmd["redact_pii"])
                    await _send_hud(
                        {
                            "type": "hud_config_ack",
                            "target": active_match.to_dict(),
                            "scenario": active_scenario,
                            "redact_pii": active_redact,
                        }
                    )
                elif ctype == "frame_b64":
                    b64_data = str(cmd.get("image_b64") or "").strip()
                    if not b64_data:
                        await _send_hud({"type": "error", "detail": "Empty image_b64 payload"})
                        continue
                    try:
                        decoded = base64.b64decode(b64_data, validate=True)
                    except Exception:  # noqa: BLE001
                        await _send_hud({"type": "error", "detail": "Invalid base64 image frame"})
                        continue
                    scen_arg = str(cmd.get("scenario") or active_scenario)
                    try:
                        await _handle_binary_frame(decoded, scen_override=scen_arg)
                    except SmartFrameValidationError as exc:
                        await _send_hud({"type": "error", "detail": exc.detail})
                elif ctype == "subtitle_turn":
                    raw_sub = normalize_indian_asr_text(str(cmd.get("text") or ""))[:600].strip()
                    if not raw_sub:
                        continue
                    if active_redact:
                        raw_sub, _ = redact_document_pii(raw_sub)
                    src_hint = str(cmd.get("src_lang") or "auto").strip().lower()
                    try:
                        src_match = resolver.resolve("en" if src_hint == "auto" else src_hint)
                    except ValueError:
                        src_match = resolver.resolve("en")
                    tgt_info = active_match.language
                    if src_match.language.flores_code == tgt_info.flores_code:
                        tx_sub, mt_ms = raw_sub, 0.0
                    else:
                        tx_sub, mt_ms = await asyncio.to_thread(
                            gateway.translate_text,
                            raw_sub,
                            src_flores=src_match.language.flores_code,
                            tgt_flores=tgt_info.flores_code,
                        )
                    wav_b64 = ""
                    if bool(cmd.get("speak", False)) and tx_sub.strip():
                        pcm, sr, _ = await asyncio.to_thread(
                            gateway.synthesize_pcm16,
                            tx_sub,
                            tgt_lang=tgt_info.code,
                            speaker=tgt_info.female_voice,
                        )
                        if pcm:
                            wav_b64 = base64.b64encode(
                                encode_pcm16_to_wav_bytes(pcm, sample_rate=sr)
                            ).decode("ascii")
                    await _send_hud(
                        {
                            "type": "hud_subtitle",
                            "speaker_label": str(cmd.get("speaker_label") or "Wearer")[:40],
                            "src_lang": src_match.language.code,
                            "src_text": raw_sub,
                            "target_lang": tgt_info.code,
                            "translated_text": tx_sub,
                            "mt_ms": mt_ms,
                            "audio_wav_b64": wav_b64,
                            "zero_disk_retained": True,
                        }
                    )
                elif ctype == "pose_6dof":
                    try:
                        yaw = float(cmd.get("yaw", 0.0))
                        pitch = float(cmd.get("pitch", 0.0))
                        roll = float(cmd.get("roll", 0.0))
                    except (TypeError, ValueError):
                        await _send_hud(
                            {"type": "error", "detail": "pose_6dof coordinates must be numeric"}
                        )
                        continue
                    if not (math.isfinite(yaw) and math.isfinite(pitch) and math.isfinite(roll)):
                        await _send_hud(
                            {"type": "error", "detail": "pose_6dof coordinates must be finite"}
                        )
                        continue
                    await _send_hud(
                        {
                            "type": "hud_pose_ack",
                            "yaw": round(yaw, 3),
                            "pitch": round(pitch, 3),
                            "roll": round(roll, 3),
                        }
                    )
        except (TimeoutError, WebSocketDisconnect) as exc:
            logger.debug("Smart Frame HUD WS closed: %s", type(exc).__name__)
        finally:
            hud_guard.release(client_ip)

    return router
