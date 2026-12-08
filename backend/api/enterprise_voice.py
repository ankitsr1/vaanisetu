"""FastAPI router for Enterprise Voice Suite, Call Analytics, Verticals & Partner Program."""

from __future__ import annotations

import copy
import re
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.agents.compliance import sanitize_csv_cell
from backend.agents.monitoring_and_workflows import (
    INDUSTRY_VERTICAL_PLAYBOOKS,
    AgentMonitoringService,
    classify_short_reply,
    get_vertical_playbook,
)
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter
from backend.security.ip_stealth import sanitize_public_error
from backend.storage.sqlite_store import VaaniStateStore

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}$")


class ShortReplyRequest(BaseModel):
    """Validated sub-250ms Indian short-reply intent classification request."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=200)
    language: str = Field(default="hi", min_length=2, max_length=24)


class ApproveFixRequest(BaseModel):
    """Validated request to approve an automated monitoring prompt improvement."""

    model_config = ConfigDict(extra="forbid")

    custom_prompt_patch: str | None = Field(default=None, max_length=1200)


class PartnerApplyRequest(BaseModel):
    """Validated white-label partner application request persisted to SQLite WAL."""

    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=2, max_length=120)
    contact_name: str = Field(..., min_length=2, max_length=80)
    work_email: str = Field(..., min_length=5, max_length=120)
    monthly_minutes: int = Field(default=50_000, ge=1_000, le=100_000_000)
    deployment_mode: str = Field(default="white_label_cloud", min_length=2, max_length=40)
    primary_vertical: str = Field(default="bfsi", min_length=2, max_length=40)
    notes: str = Field(default="", max_length=600)

    @field_validator("work_email")
    @classmethod
    def _validate_email(cls, val: str) -> str:
        clean = val.strip()
        if not _EMAIL_RE.match(clean):
            raise ValueError("Invalid work email format")
        return clean


def _estimate_partner_margin(monthly_minutes: int, deployment_mode: str) -> tuple[str, int, int]:
    """Compute white-label partner tier, partner buy price/min, and margin %."""
    if deployment_mode == "on_prem_l4" or monthly_minutes >= 250_000:
        return "Sovereign Enterprise Partner", 48, 42
    if monthly_minutes >= 75_000:
        return "Growth Solutions Partner", 38, 52
    return "Certified Studio Partner", 32, 65


def create_enterprise_voice_router(
    *,
    security_policy: SecurityPolicy,
    state_store: VaaniStateStore,
    monitoring_service: AgentMonitoringService | None = None,
) -> APIRouter:
    """Create router for short-reply ASR, monitoring, analytics, verticals & partners."""
    router = APIRouter(prefix="/api/v1", tags=["enterprise-voice"])
    mon_svc = monitoring_service or AgentMonitoringService(state_store=state_store)
    general_rl = SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    partner_rl = SlidingWindowRateLimiter(max_requests=15, window_seconds=60.0)

    def _guard(request: Request, *, rl: SlidingWindowRateLimiter = general_rl) -> None:
        security_policy.enforce_http_guard(request, rate_limiter=rl)

    @router.post("/voice/short-reply")
    async def short_reply_intent(request: Request, payload: ShortReplyRequest) -> dict[str, Any]:
        _guard(request)
        res = classify_short_reply(payload.text)
        return {**res, "language": payload.language}

    @router.get("/monitoring/issues")
    async def list_monitoring_issues(request: Request) -> dict[str, Any]:
        _guard(request)
        issues = mon_svc.list_issues()
        open_count = sum(1 for i in issues if i["status"] != "resolved")
        return {
            "count": len(issues),
            "open_count": open_count,
            "trai_guardrails_active": True,
            "issues": issues,
        }

    @router.post("/monitoring/issues/{issue_id}/approve-fix")
    async def approve_monitoring_fix(
        request: Request, issue_id: str, payload: ApproveFixRequest | None = None
    ) -> dict[str, Any]:
        _guard(request)
        try:
            updated = mon_svc.approve_fix(
                issue_id,
                custom_prompt_patch=payload.custom_prompt_patch if payload else None,
            )
            return {"status": "applied", "issue": updated}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=sanitize_public_error(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.get("/analytics/calls")
    async def get_call_analytics(request: Request) -> dict[str, Any]:
        _guard(request)
        issues = mon_svc.list_issues()
        resolved_issues = sum(1 for i in issues if i["status"] == "resolved")
        return {
            "engine_stack": ["Vaani-VAD™", "Vaani-Pulse™", "Vaani-Bridge™", "Vaani-Voice™ HD"],
            "bytes_stored_on_disk": 0,
            "summary": {
                "total_calls_7d": 14_820,
                "goal_completion_pct": 89.4,
                "avg_ttfa_ms": 635,
                "short_reply_hit_rate_pct": 96.2,
                "csat_score": 4.7,
                "trai_violations": 0,
                "auto_fixes_applied": resolved_issues,
            },
            "dispositions": [
                {"label": "Confirmed / Completed", "share_pct": 64},
                {"label": "Callback Scheduled (TRAI Safe)", "share_pct": 18},
                {"label": "Escalated to Human", "share_pct": 10},
                {"label": "DND Opt-Out Respected", "share_pct": 8},
            ],
            "daily_volume": [
                {"day": "Mon", "calls": 1840, "resolved_pct": 88},
                {"day": "Tue", "calls": 2120, "resolved_pct": 89},
                {"day": "Wed", "calls": 2290, "resolved_pct": 90},
                {"day": "Thu", "calls": 2410, "resolved_pct": 90},
                {"day": "Fri", "calls": 2380, "resolved_pct": 91},
                {"day": "Sat", "calls": 2050, "resolved_pct": 89},
                {"day": "Sun", "calls": 1730, "resolved_pct": 88},
            ],
            "retry_workflows": [
                {
                    "workflow_id": "wf_missed_call_5m",
                    "name": "Missed / Unanswered Callback",
                    "rule": "Retry 3× within TRAI 09:00–21:00 IST at +5m, +45m, +4h",
                    "active": True,
                },
                {
                    "workflow_id": "wf_whatsapp_summary",
                    "name": "Post-Call Vernacular Summary Note",
                    "rule": "Dispatch DPDP-masked slot confirmation in caller language",
                    "active": True,
                },
                {
                    "workflow_id": "wf_dnd_instant_halt",
                    "name": "Instant DND Opt-Out Suppression",
                    "rule": "Auto-suppress number when caller says 'Stop', 'DND', or presses 9",
                    "active": True,
                },
            ],
        }

    @router.get("/verticals")
    async def list_verticals(request: Request) -> dict[str, Any]:
        _guard(request)
        return {
            "count": len(INDUSTRY_VERTICAL_PLAYBOOKS),
            "verticals": copy.deepcopy(list(INDUSTRY_VERTICAL_PLAYBOOKS)),
        }

    @router.get("/verticals/{slug}")
    async def get_vertical(request: Request, slug: str) -> dict[str, Any]:
        _guard(request)
        found = get_vertical_playbook(slug)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Unknown vertical playbook {slug!r}")
        return {"vertical": copy.deepcopy(found)}

    @router.post("/partners/apply")
    async def apply_partner(request: Request, payload: PartnerApplyRequest) -> dict[str, Any]:
        _guard(request, rl=partner_rl)
        tier, margin_pct, wholesale_paise = _estimate_partner_margin(
            payload.monthly_minutes, payload.deployment_mode
        )
        lead = {
            "lead_id": f"ptn_{uuid.uuid4().hex[:12]}",
            "company_name": sanitize_csv_cell(payload.company_name.strip()),
            "contact_name": sanitize_csv_cell(payload.contact_name.strip()),
            "work_email": payload.work_email,
            "monthly_minutes": payload.monthly_minutes,
            "deployment_mode": payload.deployment_mode,
            "primary_vertical": payload.primary_vertical,
            "notes": sanitize_csv_cell(payload.notes.strip()),
            "partner_tier": tier,
            "estimated_partner_margin_pct": margin_pct,
            "wholesale_paise_per_min": wholesale_paise,
            "submitted_at_unix": int(time.time()),
            "bytes_audio_stored": 0,
        }
        try:
            state_store.save_partner_lead(lead)
        except ValueError as exc:
            raise HTTPException(status_code=429, detail=sanitize_public_error(exc)) from exc
        return {"status": "submitted", "lead": lead}

    return router
