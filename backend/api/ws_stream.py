"""FastAPI REST & bidirectional WebSocket streaming S2S server."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from backend.agents.agent_store import AgentStore
from backend.agents.monitoring_and_workflows import AgentMonitoringService
from backend.agents.telephony import CampaignManager
from backend.api.audio_translate import create_audio_translate_router
from backend.api.bridge_rooms import create_bridge_rooms_router
from backend.api.content_studio import create_content_studio_router
from backend.api.document_ai import create_document_ai_router
from backend.api.enterprise_voice import create_enterprise_voice_router
from backend.api.feedback import FeedbackStore, create_feedback_router
from backend.api.opd_public_api import create_opd_public_router
from backend.api.pack_catalog import PackCatalog, create_edge_router
from backend.api.preferences import PreferencesStore, create_preferences_router
from backend.api.smart_frame import create_smart_frame_router
from backend.api.voice_agents import create_voice_agents_router
from backend.api.ws_session import (
    DEFAULT_WS_IDLE_TIMEOUT_SEC,  # noqa: F401
    BodySizeLimitMiddleware,
    PipelineFactory,
    PipelineRuntime,
    S2SSessionHandler,
    _resolve_target,
    build_default_runtime,
)
from backend.core.daemon_health import (
    DaemonHealthSupervisor,
    build_o1_health_payload,
    should_enable_ollama_keepalive,
)
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway, ModelRegistry
from backend.opd_api.auth_and_metering import OpdApiMeteringStore
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.security.guard import (
    DEFAULT_WARMUP_PER_MIN_LIMIT,
    DEFAULT_WS_STARTS_PER_HOUR_LIMIT,
    DEMO_HTML_SECURITY_HEADERS,
    ConcurrentStreamGuard,
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
)
from backend.security.ip_stealth import (
    format_registry_for_request,
    format_telemetry_for_request,
    sanitize_health_body_for_request,
)
from backend.storage.category_store import DocumentCategoryStore
from backend.storage.sqlite_store import VaaniStateStore

DEMO_HTML_PATH = Path(__file__).with_name("demo.html")
logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_WS_IDLE_TIMEOUT_SEC",
    "BodySizeLimitMiddleware",
    "PipelineFactory",
    "PipelineRuntime",
    "S2SSessionHandler",
    "build_default_runtime",
    "create_app",
]


def create_app(
    *,
    runtime: PipelineRuntime | None = None,
    runtime_factory: PipelineFactory | None = None,
    resolver: HometownResolver | None = None,
    security_policy: SecurityPolicy | None = None,
    feedback_store: FeedbackStore | None = None,
    session_guard: SessionAdmissionGuard | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
    category_store: DocumentCategoryStore | None = None,
    idle_timeout_sec: float | None = None,
    max_session_sec: float | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    opd_metering_store: OpdApiMeteringStore | None = None,
) -> FastAPI:
    """Create the FastAPI VaaniSetu (वाणीसेतु · वाणीसेतुः) S2S application."""
    state_store = VaaniStateStore()
    shared_cat_store = category_store or DocumentCategoryStore()
    shared_opd_store = opd_metering_store or OpdApiMeteringStore()
    daemon_supervisor = DaemonHealthSupervisor()

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        if should_enable_ollama_keepalive():
            daemon_supervisor.start_background_keepalive(warm_immediately=True)
        try:
            yield
        finally:
            daemon_supervisor.stop()
            state_store.close()
            shared_cat_store.close()
            shared_opd_store.close()

    app = FastAPI(
        title="VaaniSetu (वाणीसेतु · वाणीसेतुः) S2S Streaming Backend",
        version="1.0.0",
        lifespan=_lifespan,
    )
    shared_resolver = resolver or HometownResolver()
    shared_sec = security_policy or SecurityPolicy()
    shared_guard = session_guard or SessionAdmissionGuard()
    shared_tone = tone_adapter or RegisterToneAdapter()
    http_rl = SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    warmup_rl = SlidingWindowRateLimiter(
        max_requests=DEFAULT_WARMUP_PER_MIN_LIMIT,
        window_seconds=60.0,
    )
    ws_starts_limit = max(
        1,
        int(os.environ.get("VAANISETU_WS_STARTS_PER_HOUR", str(DEFAULT_WS_STARTS_PER_HOUR_LIMIT))),
    )
    ws_start_rl = SlidingWindowRateLimiter(max_requests=ws_starts_limit, window_seconds=3600.0)
    shared_gpu_sem = gpu_semaphore or asyncio.Semaphore(
        max(1, int(os.environ.get("VAANISETU_GPU_CONCURRENCY", "1")))
    )
    state_holder: dict[str, Any] = {"runtime": runtime, "warmed": False}
    warm_lock = asyncio.Lock()
    effective_idle_timeout = (
        shared_sec.ws_idle_timeout_sec if idle_timeout_sec is None else idle_timeout_sec
    )
    effective_max_session = (
        shared_sec.ws_max_session_sec if max_session_sec is None else max_session_sec
    )

    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(shared_sec.allowed_origins),
        allow_origin_regex=(
            r"^https://([a-z0-9-]+\.)?(vaanisetu|bhashasetu-s2s)\.pages\.dev$"
            r"|^http://(localhost|127\.0\.0\.1)(:\d+)?$"
        ),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization", "Content-Type", "X-API-Key", "X-VaaniSetu-Client-Id",
            "X-Demo-Pin", "Idempotency-Key",
        ],
        expose_headers=["Server-Timing", "X-Idempotency-Replay"],
    )

    @app.exception_handler(Exception)
    async def _sanitized_unhandled_exception(_req: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    def _get_runtime() -> PipelineRuntime:
        if state_holder["runtime"] is None:
            if runtime_factory is not None:
                state_holder["runtime"] = runtime_factory()
            else:
                state_holder["runtime"] = build_default_runtime(resolver=shared_resolver)
        return state_holder["runtime"]

    model_registry = ModelRegistry()
    gateway = InferenceGateway(runtime_getter=_get_runtime, registry=model_registry)
    preferences_store = PreferencesStore(resolver=shared_resolver, state_store=state_store)
    agent_store = AgentStore(state_store=state_store)
    campaign_manager = CampaignManager(state_store=state_store)
    monitoring_service = AgentMonitoringService(state_store=state_store)
    shared_stream_guard = ConcurrentStreamGuard(max_total=16, max_per_ip=3)
    shared_doc_proc = DocumentAIProcessor(resolver=shared_resolver, tone_adapter=shared_tone)
    cached_languages_count = len(shared_resolver.list_languages())
    app.state.daemon_supervisor = daemon_supervisor

    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        body, headers = build_o1_health_payload(
            daemon_supervisor=daemon_supervisor,
            persistence=state_store.status_fast(),
            languages=cached_languages_count,
        )
        return JSONResponse(
            content=sanitize_health_body_for_request(request, body),
            headers=headers,
        )

    def _warm_stages_blocking(rt: PipelineRuntime) -> None:
        if hasattr(rt.asr, "_ensure_loaded") and getattr(rt.asr, "_model", None) is None:
            rt.asr._ensure_loaded()
        if hasattr(rt.asr, "_ensure_recognizer"):
            for seed_lang in ("hi", "en"):
                try:
                    rt.asr._ensure_recognizer(seed_lang)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Optional ASR warmup skipped for %s: %s", seed_lang, exc)
        if hasattr(rt.mt, "warmup"):
            rt.mt.warmup()
        if hasattr(rt.tts, "_ensure_loaded") and getattr(rt.tts, "_tts", None) is None:
            rt.tts._ensure_loaded()
        if (
            os.environ.get("VAANISETU_PROFILE", "").strip().lower() != "mock"
            and os.environ.get("VAANISETU_WARM_DOC_OCR", "1").strip() == "1"
        ):
            try:
                state_holder["doc_ocr"] = shared_doc_proc.warmup_ocr()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Document OCR warmup unavailable: %s", exc)

    def _stabilize_windows_lazy_imports() -> None:
        """Import heavy native modules on main thread on Windows before threadpool warmup."""
        if sys.platform != "win32" or os.environ.get("VAANISETU_PROFILE", "") == "mock":
            return
        for mod_name in ("pyarrow", "pandas", "sklearn", "transformers.generation.utils"):
            try:
                __import__(mod_name)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Optional Windows preload skipped (%s): %s", mod_name, exc)

    def _detect_gpu_label() -> str:
        try:
            import torch  # noqa: PLC0415

            if torch.cuda.is_available():
                return torch.cuda.get_device_name(0)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).debug("GPU device query failed: %s", exc)
        return os.environ.get("VAANISETU_DEVICE", "auto")

    @app.get("/warmup")
    async def warmup(request: Request) -> dict[str, Any]:
        """Pre-warm runtime & model weights so serverless L4 containers load cleanly."""
        ok, err_detail = shared_sec.validate_warmup_access(request)
        if not ok:
            raise HTTPException(status_code=403, detail=err_detail)
        client_ip = shared_sec.extract_client_ip(request)
        if not warmup_rl.allow(client_ip):
            raise HTTPException(status_code=429, detail="Warmup rate limit exceeded")
        t0 = time.perf_counter()
        _stabilize_windows_lazy_imports()
        async with warm_lock:
            rt = await asyncio.to_thread(_get_runtime)
            if not state_holder["warmed"]:
                await asyncio.to_thread(_warm_stages_blocking, rt)
                state_holder["warmed"] = True
        warm_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "status": "ready",
            "gpu": _detect_gpu_label(),
            "models_loaded": True,
            "runtime_ready": rt is not None,
            "version": "1.0.0",
            "platform_version": "2.2.0",
            "brand": "VaaniSetu (वाणीसेतु · वाणीसेतुः)",
            "warm_ms": warm_ms,
            "vram": model_registry.snapshot()["vram"],
            "doc_ocr": state_holder.get("doc_ocr", {}),
        }

    @app.get("/v1/languages")
    async def list_languages() -> dict[str, Any]:
        return {
            "count": len(shared_resolver.list_languages()),
            "languages": [lang.to_dict() for lang in shared_resolver.list_languages()],
        }

    @app.get("/v1/hometowns")
    async def search_hometowns(
        q: Annotated[str, Query()] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        matches = shared_resolver.search(q, limit=limit)
        return {"query": q, "matches": [m.to_dict() for m in matches]}

    @app.get("/demo", response_class=HTMLResponse)
    async def demo_client() -> HTMLResponse:
        html_content = await asyncio.to_thread(DEMO_HTML_PATH.read_text, encoding="utf-8")
        return HTMLResponse(html_content, headers=DEMO_HTML_SECURITY_HEADERS)

    @app.get("/api/v1/models/registry")
    async def get_model_registry(request: Request) -> dict[str, Any]:
        return format_registry_for_request(
            request, model_registry.snapshot(), require_explicit_opt_in=True
        )

    @app.get("/api/v1/models/telemetry")
    async def get_model_telemetry(request: Request) -> dict[str, Any]:
        return format_telemetry_for_request(
            request, model_registry.snapshot(), state_store.status()
        )

    app.include_router(create_edge_router(
        catalog=PackCatalog(), resolver=shared_resolver, rate_limiter=http_rl,
    ))
    app.include_router(create_feedback_router(store=feedback_store, security_policy=shared_sec))
    app.include_router(create_preferences_router(
        store=preferences_store, resolver=shared_resolver,
        security_policy=shared_sec, rate_limiter=http_rl,
    ))
    app.include_router(create_content_studio_router(
        gateway=gateway, resolver=shared_resolver, security_policy=shared_sec,
        tone_adapter=shared_tone, gpu_semaphore=shared_gpu_sem,
        rate_limiter=http_rl, state_store=state_store,
    ))
    app.include_router(create_voice_agents_router(
        gateway=gateway, resolver=shared_resolver, security_policy=shared_sec, store=agent_store,
        campaign_manager=campaign_manager, monitoring_service=monitoring_service,
        gpu_semaphore=shared_gpu_sem, rate_limiter=http_rl,
    ))
    app.state.category_store = shared_cat_store
    app.state.opd_metering_store = shared_opd_store
    app.include_router(create_document_ai_router(
        runtime_getter=_get_runtime, resolver=shared_resolver, security_policy=shared_sec,
        tone_adapter=shared_tone, processor=shared_doc_proc, category_store=shared_cat_store,
        gpu_semaphore=shared_gpu_sem, stream_guard=shared_stream_guard,
    ))
    app.include_router(create_opd_public_router(
        runtime_getter=_get_runtime, resolver=shared_resolver, security_policy=shared_sec,
        processor=shared_doc_proc, gpu_semaphore=shared_gpu_sem, metering_store=shared_opd_store,
    ))
    app.include_router(create_audio_translate_router(
        runtime_getter=_get_runtime, resolver=shared_resolver, security_policy=shared_sec,
        tone_adapter=shared_tone, gpu_semaphore=shared_gpu_sem, rate_limiter=http_rl,
    ))
    app.include_router(create_bridge_rooms_router(
        runtime_getter=_get_runtime, gateway=gateway, resolver=shared_resolver,
        security_policy=shared_sec, gpu_semaphore=shared_gpu_sem, rate_limiter=http_rl,
    ))
    app.include_router(create_smart_frame_router(
        runtime_getter=_get_runtime, gateway=gateway, resolver=shared_resolver,
        security_policy=shared_sec, tone_adapter=shared_tone, gpu_semaphore=shared_gpu_sem,
        rate_limiter=http_rl, doc_processor=shared_doc_proc, category_store=shared_cat_store,
        stream_guard=shared_stream_guard,
    ))
    app.include_router(create_enterprise_voice_router(
        security_policy=shared_sec, state_store=state_store, monitoring_service=monitoring_service,
    ))

    @app.websocket("/v1/s2s/stream")
    async def s2s_stream(
        websocket: WebSocket,
        target_lang: str | None = Query(default=None),
        hometown: str | None = Query(default=None),
        speaker: str = Query(default="auto"),
        tone: str = Query(default="neutral"),
        domain: str = Query(default="general"),
        asr_mode: str = Query(default="transcribe"),
        cache_bypass: bool = Query(default=False),
    ) -> None:
        ok, sec_err = shared_sec.validate_ws_handshake(websocket)
        if not ok:
            await websocket.close(code=1008, reason=sec_err[:120])
            return
        client_ip = shared_sec.extract_client_ip(websocket)
        if not ws_start_rl.allow(client_ip):
            await websocket.close(
                code=1008,
                reason="Rate limit: max WebSocket sessions per hour reached",
            )
            return
        if not shared_guard.try_acquire(client_ip):
            await websocket.close(
                code=1008,
                reason="Server busy: max concurrent WebSocket sessions per IP reached",
            )
            return

        await websocket.accept()
        try:
            try:
                initial_match, resolved_speaker = _resolve_target(
                    shared_resolver, hometown=hometown, target_lang=target_lang, speaker=speaker,
                )
                resolved_tone = shared_tone.parse_tone(tone).value
                resolved_domain = shared_tone.parse_domain(domain).value
                resolved_asr_mode = shared_tone.parse_asr_mode(asr_mode).value
            except ValueError as exc:
                await websocket.send_text(json.dumps({"type": "error", "detail": str(exc)}))
                await websocket.close(code=1008)
                return

            rt = _get_runtime()
            handler = S2SSessionHandler(
                websocket,
                rt,
                shared_resolver,
                initial_match=initial_match,
                initial_speaker=resolved_speaker,
                initial_tone=resolved_tone,
                initial_domain=resolved_domain,
                initial_asr_mode=resolved_asr_mode,
                initial_cache_bypass=cache_bypass,
                tone_adapter=shared_tone,
                gateway=gateway,
                max_binary_frame_bytes=shared_sec.max_binary_frame_bytes,
                idle_timeout_sec=effective_idle_timeout,
                max_session_sec=effective_max_session,
                gpu_semaphore=shared_gpu_sem,
            )
            await handler.run()
        finally:
            shared_guard.release(client_ip)

    return app
