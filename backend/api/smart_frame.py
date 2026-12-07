"""Hardened FastAPI REST & bidirectional AR HUD WebSocket router (/api/v1/smart-frame/*)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable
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
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.audio_ingest import encode_pcm16_to_wav_bytes
from backend.pipeline.document_ai import redact_document_pii
from backend.pipeline.register_agent import RegisterToneAdapter, normalize_indian_asr_text
from backend.pipeline.smart_frame import (
    MAX_FRAME_BYTES,
    MAX_WS_HUD_FRAME_BYTES,
    SMART_FRAME_SCENARIOS,
    SmartFrameValidationError,
    SpatialAnchorTracker,
    analyze_ar_frame,
    invoke_wearable_agent_mesh,
    resolve_vision_detector_info,
)
from backend.security.guard import (
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
)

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
) -> APIRouter:
    """Create FastAPI router exposing Smart AI Frame multimodal REST and AR HUD WebSocket."""
    router = APIRouter(prefix="/api/v1/smart-frame", tags=["smart-frame"])
    sf_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    hud_guard = session_guard or SessionAdmissionGuard(max_sessions=32, max_per_ip=4)
    shared_gpu_sem = gpu_semaphore or asyncio.Semaphore(1)

    def _guard_http(request: Request) -> None:
        security_policy.enforce_http_guard(
            request,
            rate_limiter=sf_rl,
            key_prefix="sf",
            rate_detail="Smart Frame rate limit exceeded",
        )

    @router.get("/capabilities")
    async def smart_frame_capabilities() -> dict[str, Any]:
        return {
            "brand": "Smart AI Frame (Q-Translate AI · Q-Vision AI · Q-AR Nexus)",
            "pillars": ["Q-Translate AI", "Q-Vision AI", "Q-AR Nexus"],
            "detector": resolve_vision_detector_info(),
            "scenarios": list(SMART_FRAME_SCENARIOS),
            "languages": len(resolver.list_languages()),
            "bytes_stored_on_disk": 0,
            "dpdp_pii_redaction": True,
            "third_party_ai_proxies": 0,
            "agpl_engines": 0,
            "max_frame_bytes": MAX_FRAME_BYTES,
            "ws_frame_cap_bytes": MAX_WS_HUD_FRAME_BYTES,
            "hardware_profiles": [
                {
                    "id": "rtx_local",
                    "name": "Local RTX GPU Node (Live Verified)",
                    "status": "active",
                    "notes": "Direct CUDA RapidOCR + IndicTrans2 CT2 INT8 + Mithi 24 kHz TTS",
                },
                {
                    "id": "jetson_orin_nx",
                    "name": "NVIDIA Jetson Orin / Xavier NX (Target Spec)",
                    "status": "target_spec",
                    "notes": "< 100 ms edge VAD/detector preprocessing + gRPC/WS neural handoff",
                },
            ],
        }

    @router.post("/analyze-frame")
    async def analyze_frame_endpoint(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        hometown: Annotated[str, Form()] = "",
        scenario: Annotated[str, Form()] = "auto",
        redact_pii: Annotated[bool, Form()] = True,
        speak_cue: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw = await file.read(MAX_FRAME_BYTES + 1)
        if len(raw) > MAX_FRAME_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Frame exceeds {MAX_FRAME_BYTES // (1024 * 1024)} MiB RAM limit",
            )
        rt = runtime_getter()

        def _run_frame() -> dict[str, Any]:
            res = analyze_ar_frame(
                raw,
                filename=file.filename or "frame.jpg",
                target_lang=target_lang,
                hometown=hometown,
                scenario=scenario,
                redact_pii=redact_pii,
                speak_cue=speak_cue,
                mt_stage=rt.mt,
                tts_stage=rt.tts if speak_cue else None,
                resolver=resolver,
                tone_adapter=tone_adapter,
            )
            return res.to_dict()

        try:
            async with shared_gpu_sem:
                out = await asyncio.to_thread(_run_frame)
            gateway.registry.record_call("vision_q_vision_edge", out["stage_ms"]["ocr_ms"])
            gateway.registry.record_call("ar_nexus_fusion", out["stage_ms"]["total_ms"])
            return out
        except SmartFrameValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.post("/analyze-frame-stream")
    async def analyze_smart_frame_stream_endpoint(
        request: Request,
        image: UploadFile = File(...),  # noqa: B008
        scenario_id: str = Form(default="industrial"),
        target_lang: str = Form(default="en"),
        translate_enabled: str = Form(default="false"),
        pii_mask: str = Form(default="false"),
    ) -> Any:
        from fastapi.responses import StreamingResponse

        from backend.pipeline.smart_frame_vision_bridge import (
            MAX_QVISION_IMAGE_PIXELS,
            run_unified_qvision_extraction,
        )

        _guard_http(request)
        raw_bytes = await image.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Empty image upload")

        # Validate image dimensions upfront so 24MP+ bombs return 413/415 before streaming
        import io as _io

        from PIL import Image as _Image

        try:
            with _Image.open(_io.BytesIO(raw_bytes)) as opened:
                w, h = opened.size
                if w * h > MAX_QVISION_IMAGE_PIXELS:
                    raise HTTPException(status_code=413, detail="Image exceeds 24 MP safety limit")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=415, detail="Unsupported or corrupted image") from exc

        tx_on = translate_enabled.strip().lower() in ("1", "true", "yes", "on")
        mask_on = pii_mask.strip().lower() in ("1", "true", "yes", "on")
        fname = image.filename or "frame.jpg"

        async def _event_gen():
            events: list[str] = []

            def _cb(stage: str, pct: int, msg: str, extra: dict[str, Any] | None) -> None:
                payload: dict[str, Any] = {
                    "stage": stage,
                    "percent": pct,
                    "message": msg,
                }
                if extra is not None:
                    payload["result"] = extra
                events.append(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n")

            async with shared_gpu_sem:
                await asyncio.to_thread(
                    run_unified_qvision_extraction,
                    image_bytes=raw_bytes,
                    filename=fname,
                    scenario_id=scenario_id,
                    target_lang=target_lang,
                    translate_enabled=tx_on,
                    pii_mask=mask_on,
                    progress_cb=_cb,
                )
            for ev in events:
                yield ev

        return StreamingResponse(_event_gen(), media_type="text/event-stream")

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
            raise HTTPException(status_code=422, detail=str(exc)) from exc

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

            while True:
                msg = await asyncio.wait_for(
                    websocket.receive(), timeout=security_policy.ws_idle_timeout_sec
                )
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
                    await _send_hud(
                        {
                            "type": "hud_pose_ack",
                            "yaw": round(float(cmd.get("yaw", 0.0)), 3),
                            "pitch": round(float(cmd.get("pitch", 0.0)), 3),
                            "roll": round(float(cmd.get("roll", 0.0)), 3),
                        }
                    )
        except (TimeoutError, WebSocketDisconnect) as exc:
            logger.debug("Smart Frame HUD WS closed: %s", type(exc).__name__)
        finally:
            hud_guard.release(client_ip)

    return router
