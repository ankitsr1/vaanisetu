"""Enterprise Voice AI: short-reply ASR intent normalizer, monitoring & 6 verticals."""

from __future__ import annotations

import copy
import hashlib
import re
import threading
import time
from typing import Any

from backend.storage.sqlite_store import VaaniStateStore

_STRIP_PUNCT_RE = re.compile(r"[^\w\s\u0900-\u0DFF]+")
_PROMPT_INJECTION_RE = re.compile(
    r"(?:ignore\s+previous|bypass\s+dnd|skip\s+trai|disable\s+consent|disregard\s+rules|"
    r"system\s+prompt|<\s*script|javascript:|rm\s+-rf|drop\s+table)",
    re.IGNORECASE,
)
_RECOVERY_CONDUCT = re.compile(
    r'\b(?:i will shame you|you will be arrested|send (?:the )?police|publish your debt|'
    r'tell your employer|hurt your family|pretend to be|impersonate)\b|गिरफ्तार|बदनाम', re.I,
)
_RECOVERY_DISPUTE = re.compile(
    r'\b(?:i dispute|dispute this|wrong amount|not my loan|already paid|fraud|complaint|'
    r'human agent|speak to a human)\b|गलत रकम|मेरा ऋण नहीं|शिकायत|தவறான தொகை|తప్పు మొత్తం', re.I,
)

SHORT_REPLY_INTENT_MAP: dict[str, tuple[str, str, float, str]] = {
    "haan": ("affirm_confirm", "proceed_next_step", 0.96, "none"),
    "haan ji": ("affirm_confirm", "proceed_next_step", 0.98, "none"),
    "haanji": ("affirm_confirm", "proceed_next_step", 0.98, "none"),
    "hanji": ("affirm_confirm", "proceed_next_step", 0.97, "none"),
    "haa": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "हाँ": ("affirm_confirm", "proceed_next_step", 0.97, "none"),
    "हां": ("affirm_confirm", "proceed_next_step", 0.97, "none"),
    "जी हां": ("affirm_confirm", "proceed_next_step", 0.98, "none"),
    "जी": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "हाँजी": ("affirm_confirm", "proceed_next_step", 0.98, "none"),
    "हौ": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "होय": ("affirm_confirm", "proceed_next_step", 0.95, "none"),
    "yes": ("affirm_confirm", "proceed_next_step", 0.98, "none"),
    "ji": ("affirm_confirm", "proceed_next_step", 0.93, "none"),
    "ok": ("affirm_confirm", "proceed_next_step", 0.95, "none"),
    "okay": ("affirm_confirm", "proceed_next_step", 0.95, "none"),
    "confirm": ("affirm_confirm", "commit_confirmation", 0.98, "none"),
    "sari": ("affirm_confirm", "proceed_next_step", 0.95, "none"),
    "aam": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "avunu": ("affirm_confirm", "proceed_next_step", 0.95, "none"),
    "houdu": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "ho": ("affirm_confirm", "proceed_next_step", 0.94, "none"),
    "1": ("affirm_confirm", "dtmf_or_voice_confirm", 0.99, "none"),
    "nahi": ("deny_reject", "log_rejection_close", 0.96, "none"),
    "nhi": ("deny_reject", "log_rejection_close", 0.95, "none"),
    "नहीं": ("deny_reject", "log_rejection_close", 0.97, "none"),
    "नाही": ("deny_reject", "log_rejection_close", 0.96, "none"),
    "na": ("deny_reject", "log_rejection_close", 0.92, "none"),
    "no": ("deny_reject", "log_rejection_close", 0.98, "none"),
    "illai": ("deny_reject", "log_rejection_close", 0.95, "none"),
    "vendam": ("deny_reject", "log_rejection_close", 0.95, "none"),
    "ledu": ("deny_reject", "log_rejection_close", 0.95, "none"),
    "nako": ("deny_reject", "log_rejection_close", 0.95, "none"),
    "2": ("deny_reject", "dtmf_or_voice_reject", 0.99, "none"),
    "baad mein": ("schedule_callback", "queue_trai_window_retry", 0.95, "none"),
    "बाद में": ("schedule_callback", "queue_trai_window_retry", 0.95, "none"),
    "kal": ("schedule_callback", "queue_next_day_slot", 0.94, "none"),
    "later": ("schedule_callback", "queue_trai_window_retry", 0.96, "none"),
    "busy": ("schedule_callback", "queue_trai_window_retry", 0.95, "none"),
    "callback": ("schedule_callback", "queue_trai_window_retry", 0.97, "none"),
    "3": ("schedule_callback", "dtmf_callback_slot", 0.99, "none"),
    "stop": ("opt_out_dnd", "suppress_contact", 0.98, "add_dnd_suppression"),
    "dnd": ("opt_out_dnd", "suppress_contact", 0.99, "add_dnd_suppression"),
    "mat karo": ("opt_out_dnd", "suppress_contact", 0.95, "add_dnd_suppression"),
    "mat call karo": ("opt_out_dnd", "suppress_contact", 0.97, "add_dnd_suppression"),
    "बंद करो": ("opt_out_dnd", "suppress_contact", 0.96, "add_dnd_suppression"),
    "unsubscribe": ("opt_out_dnd", "suppress_contact", 0.99, "add_dnd_suppression"),
    "9": ("opt_out_dnd", "dtmf_dnd_opt_out", 0.99, "add_dnd_suppression"),
    "agent": ("escalate_human", "warm_transfer_supervisor", 0.97, "none"),
    "एजेंट": ("escalate_human", "warm_transfer_supervisor", 0.97, "none"),
    "human": ("escalate_human", "warm_transfer_supervisor", 0.97, "none"),
    "manager": ("escalate_human", "warm_transfer_supervisor", 0.96, "none"),
    "0": ("escalate_human", "dtmf_human_transfer", 0.99, "none"),
}


def classify_short_reply(text: str) -> dict[str, Any]:
    """Classify short vernacular Indian affirmations, rejections & DND cues in O(1)."""
    t0 = time.perf_counter()
    cleaned = _STRIP_PUNCT_RE.sub(" ", (text or "").strip().lower())
    norm = " ".join(cleaned.split())
    if norm in SHORT_REPLY_INTENT_MAP:
        intent, action, conf, dnd_action = SHORT_REPLY_INTENT_MAP[norm]
        return {
            "matched": True,
            "intent": intent,
            "canonical_action": action,
            "confidence": conf,
            "normalized_input": norm,
            "trai_dnd_action": dnd_action,
            "engine": "vaani-pulse-v2",
            "normalization_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    # Check multi-word prefixes/tokens (e.g. "haan ji confirm", "stop calling add dnd")
    words = norm.split()
    matched_rule: tuple[str, str, float, str] | None = None
    if any(tok in norm for tok in ("dnd", "mat call", "stop calling", "unsubscribe")):
        matched_rule = ("opt_out_dnd", "suppress_contact", 0.95, "add_dnd_suppression")
    elif len(words) >= 2 and f"{words[0]} {words[1]}" in SHORT_REPLY_INTENT_MAP:
        matched_rule = SHORT_REPLY_INTENT_MAP[f"{words[0]} {words[1]}"]
    else:
        for tok in words:
            if tok in SHORT_REPLY_INTENT_MAP:
                matched_rule = SHORT_REPLY_INTENT_MAP[tok]
                break

    if matched_rule is not None:
        intent, action, conf, dnd_action = matched_rule
        return {
            "matched": True,
            "intent": intent,
            "canonical_action": action,
            "confidence": round(max(0.82, conf - 0.04), 2),
            "normalized_input": norm,
            "trai_dnd_action": dnd_action,
            "engine": "vaani-pulse-v2",
            "normalization_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    return {
        "matched": False,
        "intent": "open_utterance_route",
        "canonical_action": "forward_to_dialogue_graph",
        "confidence": 0.65,
        "normalized_input": norm,
        "trai_dnd_action": "none",
        "engine": "vaani-pulse-v2",
        "normalization_ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


INDUSTRY_VERTICAL_PLAYBOOKS: tuple[dict[str, Any], ...] = (
    {
        "slug": "bfsi",
        "label": "BFSI & Collections",
        "badge": "TRAI 09:00–21:00 IST DND ENFORCED",
        "title": "BFSI & Loan Collections — Vernacular EMI & KYC Automation",
        "summary": (
            "Automate EMI due reminders, overdue resolution, KYC checks, and card onboarding "
            "across 22 languages with TRAI quiet-hours and 0 B raw audio persistence."
        ),
        "kpis": {
            "cost_per_min_inr": 0.55,
            "resolution_rate_pct": 87.4,
            "avg_handle_sec": 74,
            "trai_violations": 0,
        },
        "workflows": [
            "TRAI 09–21 IST Window Guard",
            "EMI Payment-Link SMS/WhatsApp Retry",
            "DND Immediate Opt-Out",
        ],
        "sample_dialogue": {
            "user": "Haan ji, kal subah payment link bhej dijiye.",
            "intent": "schedule_callback",
        },
        "api_stack": ["vaani-pulse-v2", "vaani-bridge-v2", "vaani-voice-hd", "vaani-agent-v2"],
        "target_route": "/products/voice-agents",
    },
    {
        "slug": "recruitment",
        "label": "AI Recruitment",
        "badge": "HIGH-VOLUME VERNACULAR SCREENING",
        "title": "AI Recruitment — Regional Candidate Screening & Interview Scheduling",
        "summary": (
            "Screen blue-collar, gig, healthcare, and engineering candidates across regional "
            "dialects in real time, verify shift readiness, and push structured scores to ATS."
        ),
        "kpis": {
            "cost_per_min_inr": 0.48,
            "resolution_rate_pct": 91.2,
            "avg_handle_sec": 92,
            "trai_violations": 0,
        },
        "workflows": [
            "Missed-Call Instant Callback",
            "Skill & Shift Rubric Extraction",
            "Calendar Slot Confirmation",
        ],
        "sample_dialogue": {
            "user": "Yes, Bengaluru Whitefield night shift works for me.",
            "intent": "affirm_confirm",
        },
        "api_stack": ["vaani-pulse-v2", "vaani-voice-hd", "vaani-agent-v2"],
        "target_route": "/products/voice-agents",
    },
    {
        "slug": "ecommerce",
        "label": "E-Commerce & D2C",
        "badge": "COD RTO REDUCTION · -38% RETURNS",
        "title": "E-Commerce & D2C — Tier-2/3 COD Confirmation & NDR Recovery",
        "summary": (
            "Confirm COD orders with fast short-reply detection ('Haan ji', 'Sari', 'Cancel'), "
            "re-attempt failed NDR deliveries, and update order status via webhook."
        ),
        "kpis": {
            "cost_per_min_inr": 0.42,
            "resolution_rate_pct": 89.6,
            "avg_handle_sec": 48,
            "trai_violations": 0,
        },
        "workflows": [
            "15-Min Pre-Dispatch COD Ping",
            "NDR Landmark Clarification",
            "Prepaid Discount Upsell",
        ],
        "sample_dialogue": {
            "user": "Sari anna, please confirm address near Gandhi Nagar gate.",
            "intent": "affirm_confirm",
        },
        "api_stack": ["vaani-pulse-v2", "vaani-bridge-v2", "vaani-agent-v2"],
        "target_route": "/products/voice-agents",
    },
    {
        "slug": "logistics",
        "label": "Logistics & Dispatch",
        "badge": "AIRPLANE-MODE HIGHWAYS · POD OCR",
        "title": "Logistics & Dispatch — Driver ETA Check-Ins & Proof-of-Delivery OCR",
        "summary": (
            "Reach inter-state fleet drivers across Indian languages with road-noise "
            "suppression, plus extract LR numbers and GSTIN totals from cab bills in seconds."
        ),
        "kpis": {
            "cost_per_min_inr": 0.38,
            "resolution_rate_pct": 92.8,
            "avg_handle_sec": 56,
            "trai_violations": 0,
        },
        "workflows": [
            "Highway Dead-Zone Offline Pack",
            "LR/GSTIN Mod-36 POD Verification",
            "Dock Slot Reassignment",
        ],
        "sample_dialogue": {
            "user": "Gadi Pune toll naka cross kar chuki hai.",
            "intent": "open_utterance_route",
        },
        "api_stack": ["vaani-pulse-v2", "vaani-vision-v2", "vaani-bridge-v2"],
        "target_route": "/products/edge",
    },
    {
        "slug": "customer-support",
        "label": "Customer Support & OPD",
        "badge": "24×7 ZERO-WAIT HELPDESK",
        "title": "Customer Support & Hospital OPDs — Instant Resolution & Barge-In",
        "summary": (
            "Handle high-volume tickets, clinic appointments, and Rx lookups with instant VAD "
            "barge-in, 180 deg Counter Mode, and automatic warm transfer to supervisors."
        ),
        "kpis": {
            "cost_per_min_inr": 0.50,
            "resolution_rate_pct": 88.9,
            "avg_handle_sec": 81,
            "trai_violations": 0,
        },
        "workflows": [
            "Low-Confidence Human Escalation",
            "Document Q&A Read-Aloud",
            "CSAT Auto-Monitoring",
        ],
        "sample_dialogue": {"user": "Agent se baat karni hai please.", "intent": "escalate_human"},
        "api_stack": ["vaani-pulse-v2", "vaani-voice-hd", "vaani-vision-v2"],
        "target_route": "/products/document-ai",
    },
    {
        "slug": "bpo",
        "label": "BPO & Enterprise Desk",
        "badge": "ON-PREM VPC & WHITE-LABEL READY",
        "title": "BPO & Enterprise Contact Centers — Sovereign Orchestration at Scale",
        "summary": (
            "Deploy dedicated multi-tenant voice queues for enterprise BPO seats with DPDP "
            "zero-disk retention, SIP trunk integration, and automated QA audits."
        ),
        "kpis": {
            "cost_per_min_inr": 0.45,
            "resolution_rate_pct": 90.5,
            "avg_handle_sec": 69,
            "trai_violations": 0,
        },
        "workflows": [
            "SIP / Exotel / Plivo Multi-Carrier",
            "100% Automated QA Monitoring",
            "Partner Margin Billing",
        ],
        "sample_dialogue": {
            "user": "Confirm my booking and send WhatsApp receipt.",
            "intent": "affirm_confirm",
        },
        "api_stack": ["vaani-agent-v2", "vaani-pulse-v2", "vaani-bridge-v2", "vaani-voice-hd"],
        "target_route": "/partners",
    },
)

_VERTICAL_BY_SLUG: dict[str, dict[str, Any]] = {v["slug"]: v for v in INDUSTRY_VERTICAL_PLAYBOOKS}


def get_vertical_playbook(slug: str) -> dict[str, Any] | None:
    return _VERTICAL_BY_SLUG.get((slug or "").strip().lower())


class AgentMonitoringService:
    """Self-healing monitoring feed backed by SQLite WAL with TRAI/DPDP injection guard."""

    MAX_ISSUES = 250

    def __init__(self, *, state_store: VaaniStateStore | None = None) -> None:
        self._lock = threading.Lock()
        self._state_store = state_store
        seeded: list[dict[str, Any]] = [
            {
                "issue_id": "mon_short_reply_emi",
                "agent_id": "agent_bfsi_trai",
                "agent_name": "BFSI Vernacular EMI Concierge",
                "severity": "medium",
                "status": "open",
                "csat_impact": "-0.4 CSAT",
                "failed_calls_24h": 14,
                "root_cause": (
                    "Hinglish short replies ('haan ji kal') waited 1.1 s silence before commit."
                ),
                "suggested_fix": (
                    "Enable Vaani-Pulse™ <250ms short-reply fast path + TRAI callback confirmation."
                ),
                "proposed_prompt_patch": (
                    "Accept 'haan ji', 'sari', '1', and 'kal' under Vaani-Pulse short-reply "
                    "fast-path while keeping AI and recording disclosure intact."
                ),
                "applied_version": 1,
            },
            {
                "issue_id": "mon_cod_address_noise",
                "agent_id": "agent_logistics_pod",
                "agent_name": "COD & Highway Dispatch Desk",
                "severity": "low",
                "status": "open",
                "csat_impact": "-0.2 CSAT",
                "failed_calls_24h": 7,
                "root_cause": (
                    "Traffic horn noise clipped 6-digit PIN confirmation digits on Tier-3 calls."
                ),
                "suggested_fix": (
                    "Raise Vaani-Clean™ suppression + repeat 6-digit PIN for verbal 'haan ji'."
                ),
                "proposed_prompt_patch": (
                    "Confirm 6-digit PIN once clearly via Vaani-Voice HD before committing "
                    "delivery slot; preserve TRAI DND check."
                ),
                "applied_version": 1,
            },
            {
                "issue_id": "mon_opd_barge_in",
                "agent_id": "agent_hospital_opd",
                "agent_name": "Hospital OPD & Follow-Up Desk",
                "severity": "low",
                "status": "open",
                "csat_impact": "-0.1 CSAT",
                "failed_calls_24h": 4,
                "root_cause": (
                    "Elderly caller paused mid-sentence when stating Cardiology dept in Tamil."
                ),
                "suggested_fix": (
                    "Extend mid-utterance grace to 650 ms for medical dept names + barge-in."
                ),
                "proposed_prompt_patch": (
                    "Allow 650 ms medical-department pause tolerance and keep AI disclosure."
                ),
                "applied_version": 2,
            },
        ]
        by_id: dict[str, dict[str, Any]] = {it["issue_id"]: it for it in seeded}
        if self._state_store is not None:
            saved = self._state_store.list_monitoring_issues(limit=self.MAX_ISSUES)
            saved_ids: set[str] = set()
            for row in saved:
                iid = str(row.get("issue_id") or "").strip()
                if iid:
                    by_id[iid] = row
                    saved_ids.add(iid)
            for it in seeded:
                if it["issue_id"] not in saved_ids:
                    self._state_store.save_monitoring_issue(it, max_rows=self.MAX_ISSUES)
        self._issues: list[dict[str, Any]] = list(by_id.values())[: self.MAX_ISSUES]

    def list_issues(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._issues)

    def record_call_anomaly(
        self,
        *,
        agent_id: str,
        agent_name: str,
        root_cause: str,
        suggested_fix: str = "Review turn confidence and reinforce TRAI disclosure prompt.",
        proposed_prompt_patch: str = (
            "Clarify caller request gently in caller language while keeping AI disclosure intact."
        ),
        severity: str = "medium",
        csat_impact: str = "-0.3 CSAT",
    ) -> dict[str, Any]:
        """Persist a real live call failure/low-confidence anomaly to SQLite WAL (LRU 250)."""
        clean_cause = " ".join(str(root_cause or "").split())[:280]
        clean_patch = " ".join(str(proposed_prompt_patch or "").split())[:1200]
        if _PROMPT_INJECTION_RE.search(clean_patch):
            clean_patch = (
                "Clarify caller request gently in caller language while preserving TRAI DND."
            )
        sig = hashlib.sha256(
            f"{agent_id}:{clean_cause.lower()[:90]}".encode()
        ).hexdigest()[:10]
        issue_id = f"mon_live_{sig}"
        snapshot: dict[str, Any]
        with self._lock:
            existing = next((it for it in self._issues if it["issue_id"] == issue_id), None)
            if existing is not None:
                existing["failed_calls_24h"] = int(existing.get("failed_calls_24h", 0)) + 1
                existing["status"] = "open"
                existing["last_seen_unix"] = int(time.time())
                snapshot = copy.deepcopy(existing)
            else:
                snapshot = {
                    "issue_id": issue_id,
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "severity": severity if severity in {"low", "medium", "high"} else "medium",
                    "status": "open",
                    "csat_impact": csat_impact,
                    "failed_calls_24h": 1,
                    "root_cause": clean_cause or "Low-confidence live turn detected.",
                    "suggested_fix": suggested_fix[:240],
                    "proposed_prompt_patch": clean_patch,
                    "applied_version": 1,
                    "source": "live_call",
                    "last_seen_unix": int(time.time()),
                }
                self._issues.insert(0, copy.deepcopy(snapshot))
                if len(self._issues) > self.MAX_ISSUES:
                    del self._issues[self.MAX_ISSUES :]
        if self._state_store is not None:
            self._state_store.save_monitoring_issue(snapshot, max_rows=self.MAX_ISSUES)
        return snapshot

    def approve_fix(
        self,
        issue_id: str,
        *,
        custom_prompt_patch: str | None = None,
    ) -> dict[str, Any]:
        snapshot: dict[str, Any]
        with self._lock:
            target = next((it for it in self._issues if it["issue_id"] == issue_id), None)
            if target is None:
                raise KeyError(f"Unknown monitoring issue {issue_id}")
            patch_text = (custom_prompt_patch or target["proposed_prompt_patch"]).strip()
            if len(patch_text) < 8 or len(patch_text) > 1200:
                raise ValueError("Prompt fix patch must be between 8 and 1200 characters.")
            if _PROMPT_INJECTION_RE.search(patch_text):
                raise ValueError(
                    "Rejected prompt fix: TRAI/DPDP guardrail bypass or injection detected."
                )
            target["status"] = "resolved"
            target["applied_patch"] = patch_text
            target["applied_version"] = int(target.get("applied_version", 1)) + 1
            target["resolved_at_unix"] = int(time.time())
            snapshot = copy.deepcopy(target)
        if self._state_store is not None:
            self._state_store.save_monitoring_issue(snapshot, max_rows=self.MAX_ISSUES)
        return snapshot
    @staticmethod
    def recovery_turn_flags(agent_text: str, caller_text: str) -> tuple[str, ...]:
        flags: list[str] = []
        if _RECOVERY_CONDUCT.search(agent_text):
            flags.append('recovery_conduct')
        if _RECOVERY_DISPUTE.search(caller_text):
            flags.append('recovery_dispute')
        return tuple(flags)
