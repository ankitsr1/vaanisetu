"""FastAPI router for Own-Model Voice Agent Studio, Graph Builder, Campaigns & Insights."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
import uuid
from array import array
from collections import deque
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.agents.agent_store import AgentStore
from backend.agents.compliance import (
    GuardrailsConfig,
    evaluate_turn_guardrails,
    validate_agent_publish,
)
from backend.agents.graph_engine import AgentGraphRunner, validate_agent_graph
from backend.agents.live_call_orchestrator import (
    CallSessionState,
    build_post_call_summary,
    get_domain_kb_for_agent,
    normalize_text_for_tts,
    resolve_customer_query,
    resolve_opening_disclosure,
)
from backend.agents.monitoring_and_workflows import AgentMonitoringService, classify_short_reply
from backend.agents.telephony import CampaignManager, list_telephony_providers
from backend.api.telephony_ws import create_telephony_ws_router
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.security.guard import (
    MAX_WS_BINARY_FRAME_BYTES,
    MAX_WS_PER_IP_DEFAULT,
    MAX_WS_TEXT_FRAME_BYTES,
    SecurityPolicy,
    SessionAdmissionGuard,
    SlidingWindowRateLimiter,
    assert_max_json_depth,
)
from backend.security.ip_stealth import sanitize_public_error

MAX_CALL_TRANSCRIPT_TURNS = 200
MAX_CALL_USER_TEXT_CHARS = 1500


class AutoBuildAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=4, max_length=1500)
    language: str = Field(default="hi", max_length=24)
    domain: str = Field(default="general", max_length=32)
    voice_persona: str = Field(default="charvi", max_length=32)
    force_duplicate: bool = False


class AgentUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str | None = Field(default=None, max_length=80)
    name: str = Field(min_length=2, max_length=120)
    domain: str = Field(default="general", max_length=32)
    default_language: str = Field(default="hi", max_length=24)
    hometown: str = Field(default="Delhi", max_length=80)
    voice_persona: str = Field(default="charvi", max_length=32)
    system_prompt: str = Field(min_length=4, max_length=4000)
    guardrails: dict[str, Any] = Field(default_factory=dict)
    graph: dict[str, Any] | None = None

    @field_validator("guardrails", "graph")
    @classmethod
    def _validate_nested_depth(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            assert_max_json_depth(value)
        return value


class AgentValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system_prompt: str | None = Field(default=None, max_length=4000)
    guardrails: dict[str, Any] | None = None
    graph: dict[str, Any] | None = None

    @field_validator("guardrails", "graph")
    @classmethod
    def _validate_nested_depth(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            assert_max_json_depth(value)
        return value


class AbVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_b_prompt: str | None = Field(default=None, max_length=1200)
    scenarios: list[str] | None = Field(default=None, max_length=25)

    @field_validator("scenarios")
    @classmethod
    def _validate_scenarios(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        for item in value:
            if len(item) > 500:
                raise ValueError("Scenario prompt exceeds 500-character bound")
        return value


class CampaignCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=120)
    agent_id: str = Field(min_length=2, max_length=80)
    provider: str = Field(default="browser_webrtc", max_length=40)
    csv_content: str = Field(min_length=5, max_length=200_000)
    compliance_mode: Literal['trai_standard', 'rbi_recovery_2027'] | None = None
    grievance_contact: str | None = Field(default=None, max_length=240, strict=True)
    recovery_metadata_retention_days: int | None = Field(default=None, ge=7, le=180, strict=True)


class CampaignStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    now_ist_iso: str | None = Field(default=None, max_length=40)


def create_voice_agents_router(
    *,
    gateway: InferenceGateway,
    resolver: HometownResolver,
    security_policy: SecurityPolicy | None = None,
    store: AgentStore | None = None,
    campaign_manager: CampaignManager | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
    session_guard: SessionAdmissionGuard | None = None,
    monitoring_service: AgentMonitoringService | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["voice-agents"])
    shared_sec = security_policy or SecurityPolicy()
    shared_store = store or AgentStore()
    shared_campaigns = campaign_manager or CampaignManager()
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    shared_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    call_guard = session_guard or SessionAdmissionGuard(
        max_sessions=64, max_per_ip=MAX_WS_PER_IP_DEFAULT
    )
    router.include_router(create_telephony_ws_router(
        runtime_getter=gateway.runtime_getter, agents=shared_store, campaigns=shared_campaigns,
        monitoring=monitoring_service, semaphore=shared_sem, security=shared_sec, resolver=resolver,
        state_store=getattr(shared_store, "_state_store", None),
    ))

    def _guard(request: Request) -> None:
        shared_sec.enforce_http_guard(request, rate_limiter=shared_rl)

    @router.post("/agents/auto-build")
    async def auto_build(request: Request, payload: AutoBuildAgentRequest) -> dict[str, Any]:
        _guard(request)
        t0 = time.perf_counter()
        try:
            lang = resolver.resolve(payload.language).language.code
        except ValueError:
            lang = "hi"
        created = shared_store.auto_build_agent(
            description=payload.description,
            language=lang,
            domain=payload.domain,
            voice_persona=payload.voice_persona,
            force_duplicate=payload.force_duplicate,
        )
        gateway.registry.record_call(
            "agent_llm_local_ollama", round((time.perf_counter() - t0) * 1000.0, 2)
        )
        return {"sovereign_own_models": True, "agent": created}

    @router.get("/agents")
    async def list_agents(request: Request) -> dict[str, Any]:
        _guard(request)
        agents = shared_store.list_agents()
        return {"count": len(agents), "agents": agents}

    @router.post("/agents")
    async def create_agent(request: Request, payload: AgentUpsertRequest) -> dict[str, Any]:
        _guard(request)
        if payload.graph is not None:
            ok, errs = validate_agent_graph(payload.graph)
            if not ok:
                raise HTTPException(status_code=400, detail="; ".join(errs))
        try:
            created = shared_store.create_agent(payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        return {"agent": created}

    @router.get("/agents/{agent_id}")
    async def get_agent(request: Request, agent_id: str) -> dict[str, Any]:
        _guard(request)
        try:
            return {"agent": shared_store.get_agent(agent_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc

    @router.put("/agents/{agent_id}")
    async def update_agent(
        request: Request, agent_id: str, payload: AgentUpsertRequest
    ) -> dict[str, Any]:
        _guard(request)
        if payload.graph is not None:
            ok, errs = validate_agent_graph(payload.graph)
            if not ok:
                raise HTTPException(status_code=400, detail="; ".join(errs))
        try:
            updated = shared_store.update_agent(agent_id, payload.model_dump())
            return {"agent": updated}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc

    @router.delete("/agents/{agent_id}")
    async def delete_agent(request: Request, agent_id: str) -> dict[str, Any]:
        _guard(request)
        try:
            shared_store.delete_agent(agent_id)
            return {"deleted": True, "agent_id": agent_id}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc

    @router.post("/agents/{agent_id}/validate")
    async def validate_agent(
        request: Request, agent_id: str, payload: AgentValidateRequest | None = None
    ) -> dict[str, Any]:
        _guard(request)
        try:
            agent = shared_store.get_agent(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc
        if payload is not None:
            if payload.system_prompt is not None:
                agent["system_prompt"] = payload.system_prompt
            if payload.guardrails is not None:
                agent["guardrails"] = payload.guardrails
            if payload.graph is not None:
                agent["graph"] = payload.graph
        return validate_agent_publish(agent)

    @router.post("/agents/{agent_id}/versions/{version}/publish")
    async def publish_agent(request: Request, agent_id: str, version: int) -> dict[str, Any]:
        _guard(request)
        try:
            result = shared_store.publish_version(agent_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        if not result["published"]:
            raise HTTPException(
                status_code=400,
                detail="; ".join(result["validation"]["errors"]),
            )
        return result

    @router.get("/agents/{agent_id}/insights")
    async def agent_insights(request: Request, agent_id: str) -> dict[str, Any]:
        _guard(request)
        try:
            return shared_store.get_insights(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc

    @router.post("/agents/{agent_id}/ab-verify")
    async def ab_verify(
        request: Request, agent_id: str, payload: AbVerifyRequest | None = None
    ) -> dict[str, Any]:
        _guard(request)
        try:
            return shared_store.run_ab_verify(
                agent_id,
                variant_b_prompt=(payload.variant_b_prompt if payload else None),
                scenarios=(payload.scenarios if payload else None),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}") from exc

    @router.websocket("/agents/{agent_id}/call")
    async def agent_test_call_ws(websocket: WebSocket, agent_id: str) -> None:
        ok, sec_err = shared_sec.validate_ws_handshake(websocket)
        if not ok:
            await websocket.close(code=1008, reason=sec_err[:120])
            return
        try:
            agent = shared_store.get_agent(agent_id)
        except KeyError:
            await websocket.close(code=1008, reason=f"Unknown agent {agent_id}")
            return
        client_ip = shared_sec.extract_client_ip(websocket)
        if not call_guard.try_acquire(client_ip):
            await websocket.close(
                code=1008, reason="Max concurrent voice agent calls per IP reached"
            )
            return

        await websocket.accept()
        execution_id = f"call_{uuid.uuid4().hex[:8]}"
        state_db = getattr(shared_store, "_state_store", None)

        def _checkpoint_agent_step(step_res: Any) -> None:
            if state_db is None:
                return
            state_db.save_pipeline_checkpoint(
                f"{agent_id}:{execution_id}",
                graph_kind="vaani_agent_call",
                node_id=step_res.node_id,
                attempt=int(step_res.turn_count),
                status="completed" if step_res.should_end else "in_progress",
                meta={
                    "agent_id": agent_id,
                    "node_kind": step_res.node_kind,
                    "next_node_id": step_res.next_node_id,
                },
            )

        runner = AgentGraphRunner(agent["graph"], checkpoint_cb=_checkpoint_agent_step)
        guardrails = GuardrailsConfig.model_validate(agent["guardrails"])
        tgt = resolver.get_language(agent["default_language"])
        speaker = (
            "male"
            if str(agent.get("voice_persona", "")).lower() in {"satvik", "arjun", "dev"}
            else "female"
        )
        transcript_log: deque[dict[str, Any]] = deque(maxlen=MAX_CALL_TRANSCRIPT_TURNS)
        cancel_lock = threading.Lock()
        active_cancel: threading.Event | None = None
        active_tts_task: asyncio.Task[None] | None = None
        call_completed = False
        unresolved_turns = 0
        domain_kb = get_domain_kb_for_agent(agent_id)
        session_state = CallSessionState(agent_id=agent_id)
        logger = logging.getLogger(__name__)
        ws_call_started_mono = time.monotonic()
        browser_queries: list[str] = []
        browser_actions: list[str] = []
        browser_latencies_ms: list[float] = []
        browser_outcome = "completed"
        browser_transfer_reason = ""
        summary_emitted = False

        def _build_browser_summary() -> dict[str, Any]:
            return build_post_call_summary(
                call_id=execution_id,
                provider="browser_webrtc_ws",
                direction="browser",
                masked_phone="Browser Mic · Verified",
                agent_id=agent_id,
                duration_sec=time.monotonic() - ws_call_started_mono,
                turn_count=max(1, len(transcript_log) // 2),
                outcome_status=browser_outcome,
                session_state=session_state,
                caller_queries=browser_queries,
                agent_actions=browser_actions,
                turn_latencies_ms=browser_latencies_ms,
                transfer_reason=browser_transfer_reason,
            )

        async def _emit_browser_summary() -> None:
            nonlocal summary_emitted
            if summary_emitted:
                return
            summary_emitted = True
            try:
                await websocket.send_text(
                    json.dumps(_build_browser_summary(), ensure_ascii=False)
                )
            except Exception:  # noqa: BLE001
                return

        def _trigger_call_barge_in() -> None:
            with cancel_lock:
                if active_cancel is not None:
                    active_cancel.set()

        async def _stream_tts_background(
            text_to_speak: str, cancel_ev: threading.Event
        ) -> None:
            rt = gateway.runtime_getter()
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[bytes | None] = asyncio.Queue()

            def _produce_chunks() -> None:
                try:
                    for chunk in rt.tts.synthesize_stream(
                        text_to_speak,
                        tgt_lang=tgt.code,
                        speaker=speaker,
                        cancel_event=cancel_ev,
                    ):
                        if cancel_ev.is_set():
                            break
                        if chunk.pcm16_bytes:
                            loop.call_soon_threadsafe(queue.put_nowait, chunk.pcm16_bytes)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Voice agent WS TTS stream failed: %s", exc)
                finally:
                    loop.call_soon_threadsafe(queue.put_nowait, None)

            try:
                async with shared_sem:
                    worker = asyncio.create_task(asyncio.to_thread(_produce_chunks))
                    while True:
                        chunk_bytes = await queue.get()
                        if chunk_bytes is None or cancel_ev.is_set():
                            break
                        await websocket.send_bytes(chunk_bytes)
                    await worker
            except asyncio.CancelledError:
                cancel_ev.set()
            except Exception as exc:  # noqa: BLE001
                logger.debug("Voice agent WS background audio closed: %s", exc)

        async def _send_agent_step(user_text: str, *, asr_ms: float = 0.0) -> None:
            nonlocal active_cancel, active_tts_task, call_completed, unresolved_turns
            nonlocal browser_outcome, browser_transfer_reason
            bounded_user = (user_text or "").strip()[:MAX_CALL_USER_TEXT_CHARS]
            if bounded_user:
                browser_queries.append(bounded_user)
            cancel_ev = threading.Event()
            with cancel_lock:
                if active_cancel is not None:
                    active_cancel.set()
                active_cancel = cancel_ev
            if active_tts_task is not None and not active_tts_task.done():
                active_tts_task.cancel()
            t0 = time.perf_counter()
            short_info = classify_short_reply(bounded_user) if bounded_user else None

            handoff_summary: dict[str, Any] | None = None
            if not bounded_user:
                step = runner.step("")
                raw_reply = step.reply_text
                node_id = step.node_id
                node_kind = step.node_kind
                tool_result = step.tool_result
                should_end = bool(step.should_end)
                turn_count = step.turn_count
                action_tag = "disclosure"
                conf_score = 1.0
                source_tag = "graph_entry"
            else:
                decision = await asyncio.to_thread(
                    resolve_customer_query,
                    bounded_user,
                    domain_kb,
                    language_hint=tgt.code,
                    unresolved_turns=unresolved_turns,
                    session_state=session_state,
                )
                unresolved_turns = unresolved_turns + 1 if decision.action == "clarify" else 0
                raw_reply = decision.reply_text
                action_tag = decision.action
                conf_score = decision.confidence
                source_tag = decision.source
                node_id = decision.action if decision.action != "answer" else "kb_solver"
                node_kind = "transfer" if decision.action == "transfer_human" else "prompt"
                tool_result = None
                should_end = decision.action in {"transfer_human", "dnd_opt_out"}
                turn_count = len(transcript_log) + 1
                if decision.action == "transfer_human":
                    browser_outcome = "escalated_to_human"
                    browser_transfer_reason = decision.transfer_reason or "auto_transfer"
                    handoff_summary = {
                        "reason": decision.transfer_reason or "auto_transfer",
                        "last_caller_query": bounded_user[:160],
                        "unresolved_turns": unresolved_turns,
                    }
                elif decision.action == "dnd_opt_out":
                    browser_outcome = "dnd_opted_out"

            call_completed = should_end
            safe_reply, violations = evaluate_turn_guardrails(
                raw_reply, guardrails, turn_index=turn_count
            )
            orchestrator_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            gateway.registry.record_call("agent_llm_local_ollama", orchestrator_ms)

            mt_ms = 0.0
            final_reply = safe_reply
            if source_tag == "graph_entry":
                native_hi = resolve_opening_disclosure(agent_id, safe_reply, tgt.code)
                if native_hi != safe_reply:
                    final_reply = native_hi
                elif tgt.code != "en":
                    en_lang = resolver.get_language("en")
                    final_reply, mt_ms = await asyncio.to_thread(
                        gateway.translate_text,
                        safe_reply,
                        src_flores=en_lang.flores_code,
                        tgt_flores=tgt.flores_code,
                    )
            if not bounded_user and final_reply:
                session_state.append_history("assistant", final_reply)
            tts_ttfa_est = round(max(1.0, mt_ms + orchestrator_ms * 0.4), 2)
            total_turn_est = round(asr_ms + orchestrator_ms + mt_ms + tts_ttfa_est, 2)
            browser_actions.append(source_tag)
            browser_latencies_ms.append(total_turn_est)
            waterfall = {
                "vad_ms": 12.0,
                "asr_ms": round(asr_ms, 2),
                "planner_ms": orchestrator_ms,
                "orchestrator_ms": orchestrator_ms,
                "mt_ms": mt_ms,
                "tts_ttfa_ms": tts_ttfa_est,
                "total_turn_ms": total_turn_est,
                "e2e_ttfa_ms": round(12.0 + asr_ms + orchestrator_ms + mt_ms, 2),
            }
            if bounded_user:
                transcript_log.append({"role": "user", "text": bounded_user})
            transcript_log.append({"role": "agent", "node_id": node_id, "text": final_reply})
            default_sr = int(getattr(gateway.runtime_getter().tts, "sample_rate", 24_000))
            short_intent_tag = (
                short_info["intent"]
                if short_info and short_info.get("matched")
                else ("query" if short_info else None)
            )
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "agent_turn",
                        "execution_id": execution_id,
                        "node_id": node_id,
                        "node_kind": node_kind,
                        "user_text": bounded_user,
                        "short_reply_intent": short_intent_tag,
                        "text": final_reply,
                        "action": action_tag,
                        "confidence": conf_score,
                        "source": source_tag,
                        "handoff_summary": handoff_summary,
                        "tool_result": tool_result,
                        "guardrail_violations": violations,
                        "should_end": should_end,
                        "call_summary": _build_browser_summary() if should_end else None,
                        "sample_rate": default_sr,
                        "waterfall_ms": waterfall,
                    },
                    ensure_ascii=False,
                )
            )
            shared_store.record_execution(
                agent_id,
                {
                    "execution_id": execution_id,
                    "source": "live_call",
                    "language": tgt.code,
                    "status": "completed" if should_end else "in-progress",
                    "task_completed": should_end,
                    "turns": turn_count,
                    "guardrail_violations": violations,
                    "waterfall_ms": waterfall,
                    "transcript": list(transcript_log),
                },
            )
            if violations and monitoring_service is not None:
                monitoring_service.record_call_anomaly(
                    agent_id=agent_id,
                    agent_name=str(agent.get("name", agent_id)),
                    root_cause=f"Guardrail flagged turn {turn_count}: {', '.join(violations)}",
                    suggested_fix="Apply Vaani-Agent™ TRAI/DPDP disclosure guardrail patch.",
                    severity="high",
                    csat_impact="-0.5 CSAT",
                )
            if final_reply.strip():
                spoken_reply = normalize_text_for_tts(final_reply, tgt.code) or final_reply
                coro = _stream_tts_background(spoken_reply, cancel_ev)
                active_tts_task = asyncio.create_task(coro)

        await websocket.send_text(
            json.dumps(
                {
                    "type": "call_ready",
                    "agent_id": agent_id,
                    "name": agent["name"],
                    "execution_id": execution_id,
                    "language": tgt.code,
                },
                ensure_ascii=False,
            )
        )
        # Emit opening disclosure node immediately when caller connects
        await _send_agent_step("")

        ws_started = time.monotonic()
        try:
            while True:
                elapsed_s = time.monotonic() - ws_started
                if elapsed_s >= shared_sec.ws_max_session_sec:
                    await websocket.close(code=1000, reason="Call session duration limit reached")
                    break
                recv_timeout = max(
                    0.05,
                    min(
                        shared_sec.ws_idle_timeout_sec,
                        shared_sec.ws_max_session_sec - elapsed_s,
                    ),
                )
                msg = await asyncio.wait_for(websocket.receive(), timeout=recv_timeout)
                if msg.get("type") == "websocket.disconnect":
                    break
                text_frame = msg.get("text")
                if text_frame:
                    if len(text_frame.encode("utf-8")) > MAX_WS_TEXT_FRAME_BYTES:
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "error",
                                    "detail": "WebSocket text frame exceeds 64 KiB cap",
                                }
                            )
                        )
                        await websocket.close(code=1009, reason="Frame too large")
                        break
                    try:
                        cmd = json.loads(text_frame)
                    except json.JSONDecodeError:
                        continue
                    kind = str(cmd.get("type", "") or cmd.get("event", "")).lower()
                    if kind == "user_text":
                        user_msg = str(cmd.get("text", "")).strip()[:MAX_CALL_USER_TEXT_CHARS]
                        await _send_agent_step(user_msg)
                    elif kind == "dtmf":
                        digit = str(cmd.get("digit", "")).strip()[:4]
                        if digit == "0":
                            browser_outcome = "escalated_to_human"
                            browser_transfer_reason = "dtmf_0_transfer"
                            _trigger_call_barge_in()
                            if active_tts_task is not None and not active_tts_task.done():
                                active_tts_task.cancel()
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "type": "dtmf_ack",
                                        "digit": "0",
                                        "action": "human_transfer",
                                        "message": "Transferred to Human Agent Queue",
                                        "execution_id": execution_id,
                                    }
                                )
                            )
                        elif digit == "9":
                            browser_outcome = "dnd_opted_out"
                            _trigger_call_barge_in()
                            if active_tts_task is not None and not active_tts_task.done():
                                active_tts_task.cancel()
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "type": "dtmf_ack",
                                        "digit": "9",
                                        "action": "opt_out",
                                        "message": "Instant TRAI DND Opt-Out Recorded",
                                        "execution_id": execution_id,
                                    }
                                )
                            )
                        elif digit in {"1", "2", "3", "4", "5", "6", "7", "8", "*", "#"}:
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "type": "dtmf_ack",
                                        "digit": digit,
                                        "action": "dtmf_digit",
                                        "execution_id": execution_id,
                                    }
                                )
                            )
                    elif kind == "barge_in":
                        _trigger_call_barge_in()
                        await websocket.send_text(
                            json.dumps({"type": "barge_in_ack", "execution_id": execution_id})
                        )
                    elif kind == "hangup":
                        _trigger_call_barge_in()
                        await _emit_browser_summary()
                        break
                    continue
                audio_bytes = msg.get("bytes")
                if audio_bytes:
                    if len(audio_bytes) > MAX_WS_BINARY_FRAME_BYTES:
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "error",
                                    "detail": "WebSocket audio frame exceeds 256 KiB cap",
                                }
                            )
                        )
                        await websocket.close(code=1009, reason="Frame too large")
                        break
                    if call_completed:
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "asr_ignored",
                                    "reason": "call_completed",
                                    "execution_id": execution_id,
                                }
                            )
                        )
                        continue
                    even_len = len(audio_bytes) - (len(audio_bytes) % 2)
                    pcm_samples = array("h")
                    if even_len > 0:
                        pcm_samples.frombytes(audio_bytes[:even_len])
                    mean_amp = (
                        sum(abs(sample) for sample in pcm_samples) / len(pcm_samples)
                        if pcm_samples
                        else 0.0
                    )
                    if even_len < 3200 or mean_amp < 80.0:
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "asr_ignored",
                                    "reason": "silence",
                                    "execution_id": execution_id,
                                }
                            )
                        )
                        continue
                    rt = gateway.runtime_getter()
                    asr_res = await asyncio.to_thread(
                        rt.asr.transcribe_pcm16,
                        audio_bytes,
                        sample_rate=16_000,
                        voiced_duration_sec=max(0.4, len(audio_bytes) / 32_000.0),
                    )
                    gateway.registry.record_call("asr_indicconformer", asr_res.asr_ms)
                    asr_text = asr_res.text.strip()
                    asr_conf = float(asr_res.confidence)
                    if not asr_text or asr_conf < 0.35:
                        ignore_reason = "no_speech_detected" if not asr_text else "low_confidence"
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "asr_ignored",
                                    "reason": ignore_reason,
                                    "execution_id": execution_id,
                                }
                            )
                        )
                        continue
                    await _send_agent_step(asr_text, asr_ms=float(asr_res.asr_ms))
        except (TimeoutError, WebSocketDisconnect):
            logger.debug("Voice agent call WebSocket disconnected or timed out")
        finally:
            _trigger_call_barge_in()
            if active_tts_task is not None and not active_tts_task.done():
                active_tts_task.cancel()
            call_guard.release(client_ip)

    @router.get("/telephony/providers")
    async def get_telephony_providers(request: Request) -> dict[str, Any]:
        _guard(request)
        providers = list_telephony_providers()
        return {"count": len(providers), "providers": providers}

    @router.get("/campaigns")
    async def list_campaigns(request: Request) -> dict[str, Any]:
        _guard(request)
        items = shared_campaigns.list_campaigns()
        return {"count": len(items), "campaigns": items}

    @router.post("/campaigns")
    async def create_campaign(request: Request, payload: CampaignCreateRequest) -> dict[str, Any]:
        _guard(request)
        try:
            agent = shared_store.get_agent(payload.agent_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"Unknown agent {payload.agent_id}"
            ) from exc
        try:
            guardrails = GuardrailsConfig.model_validate(
                {
                    **(agent.get("guardrails") or {}),
                    **payload.model_dump(
                        include={
                            "compliance_mode",
                            "grievance_contact",
                            "recovery_metadata_retention_days",
                        },
                        exclude_none=True,
                    ),
                }
            )
            if (agent.get('guardrails') or {}).get('compliance_mode') == 'rbi_recovery_2027':
                guardrails.compliance_mode = 'rbi_recovery_2027'
            created = await asyncio.to_thread(
                shared_campaigns.create_campaign,
                name=payload.name,
                agent_id=payload.agent_id,
                provider=payload.provider,
                csv_content=payload.csv_content,
                guardrails=guardrails,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        return {"campaign": created}

    @router.post("/campaigns/{campaign_id}/start")
    async def start_campaign(
        request: Request,
        campaign_id: str,
        payload: CampaignStartRequest | None = None,
    ) -> dict[str, Any]:
        _guard(request)
        now_ist: datetime | None = None
        if payload and payload.now_ist_iso:
            try:
                now_ist = datetime.fromisoformat(payload.now_ist_iso)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid now_ist_iso: {exc}") from exc
        try:
            campaign = shared_campaigns.get_executions(campaign_id)
            if campaign['compliance_mode'] == 'rbi_recovery_2027':
                now_ist = None
            summary = await asyncio.to_thread(
                shared_campaigns.start_campaign, campaign_id, now_ist=now_ist
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown campaign {campaign_id}") from exc
        return {"campaign": summary}

    @router.post("/campaigns/{campaign_id}/stop")
    async def stop_campaign(request: Request, campaign_id: str) -> dict[str, Any]:
        _guard(request)
        try:
            return {"campaign": shared_campaigns.stop_campaign(campaign_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown campaign {campaign_id}") from exc

    @router.get("/campaigns/{campaign_id}/executions")
    async def campaign_executions(request: Request, campaign_id: str) -> dict[str, Any]:
        _guard(request)
        try:
            return shared_campaigns.get_executions(campaign_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown campaign {campaign_id}") from exc

    @router.get("/campaigns/{campaign_id}/executions.csv")
    async def campaign_executions_csv(request: Request, campaign_id: str) -> Response:
        _guard(request)
        try:
            csv_text = shared_campaigns.export_executions_csv(campaign_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Unknown campaign {campaign_id}") from exc
        safe_cid = re.sub(r"[^A-Za-z0-9_.-]+", "_", campaign_id).strip("._") or "campaign"
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_cid}_executions.csv"',
                "Cache-Control": "no-store",
            },
        )

    return router
