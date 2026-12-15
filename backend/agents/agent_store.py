"""Versioned Voice Agent CRUD store, Indian templates, auto-builder & self-improving insights."""

from __future__ import annotations

import copy
import re
import threading
import time
import uuid
from typing import Any

from backend.agents.compliance import (
    GuardrailsConfig,
    evaluate_turn_guardrails,
    validate_agent_publish,
)
from backend.agents.graph_engine import AgentGraphRunner
from backend.storage.sqlite_store import VaaniStateStore

SEEDED_TEMPLATE_IDS: frozenset[str] = frozenset(
    {
        "agent_hospital_opd",
        "agent_logistics_pod",
        "agent_bfsi_trai",
        "agent_railway_tourist",
    }
)
_AGENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,80}$")
MAX_CUSTOM_AGENTS = 64
MAX_VERSIONS_PER_AGENT = 25


def _make_template_opd() -> dict[str, Any]:
    return {
        "agent_id": "agent_hospital_opd",
        "name": "Hospital OPD & Follow-Up Desk",
        "domain": "medical",
        "default_language": "hi",
        "hometown": "Lucknow",
        "voice_persona": "meera",
        "system_prompt": (
            "You are VaaniSetu's empathetic Hospital OPD Coordinator. Begin with AI call "
            "disclosure, verify department or symptoms, look up the nearest OPD slot, and confirm."
        ),
        "guardrails": GuardrailsConfig(
            must_say=["ai assistant", "recorded for quality"],
            must_not_say=["guaranteed cure", "self-medicate"],
            max_turns=10,
            trai_dnd_enabled=True,
        ).model_dump(),
        "graph": {
            "entry_node_id": "disclosure",
            "max_turns": 10,
            "nodes": [
                {
                    "node_id": "disclosure",
                    "kind": "disclosure",
                    "label": "AI & Recording Disclosure",
                    "disclosure_text": (
                        "Hello! I am the VaaniSetu Hospital AI assistant. This call is recorded "
                        "for quality. Which department or doctor do you need an OPD slot for?"
                    ),
                    "transitions": [
                        {
                            "target_node_id": "lookup_slot",
                            "condition": "keyword",
                            "keywords": ["opd", "doctor", "cardio", "appointment", "book", "slot"],
                        },
                        {"target_node_id": "clarify_dept", "condition": "always"},
                    ],
                },
                {
                    "node_id": "clarify_dept",
                    "kind": "prompt",
                    "label": "Department Clarification",
                    "prompt_template": (
                        "Kripaya batayein General Medicine ya Cardiology OPD chahiye?"
                    ),
                    "transitions": [{"target_node_id": "lookup_slot", "condition": "always"}],
                },
                {
                    "node_id": "lookup_slot",
                    "kind": "tool",
                    "label": "OPD Slot Lookup",
                    "tool_name": "lookup_opd_slot",
                    "prompt_template": "Main aapka OPD token check kar rahi hoon",
                    "transitions": [{"target_node_id": "closing", "condition": "always"}],
                },
                {
                    "node_id": "closing",
                    "kind": "end",
                    "label": "Confirm & End",
                    "prompt_template": (
                        "Aapka OPD token confirm ho gaya hai. Swasth rahein, dhanyawad."
                    ),
                    "transitions": [],
                },
            ],
        },
        "published_version": 1,
        "draft_version": 1,
    }


def _make_template_logistics() -> dict[str, Any]:
    return {
        "agent_id": "agent_logistics_pod",
        "name": "COD & Last-Mile Logistics POD",
        "domain": "travel",
        "default_language": "ta",
        "hometown": "Coimbatore",
        "voice_persona": "dev",
        "system_prompt": (
            "You are VaaniSetu's Last-Mile COD & POD Verifier. State AI disclosure first, "
            "confirm doorstep availability, verify POD OTP status, and close politely."
        ),
        "guardrails": GuardrailsConfig(
            must_say=["ai assistant"],
            must_not_say=["share upi pin", "card cvv"],
            max_turns=8,
            trai_dnd_enabled=True,
        ).model_dump(),
        "graph": {
            "entry_node_id": "disclosure",
            "max_turns": 8,
            "nodes": [
                {
                    "node_id": "disclosure",
                    "kind": "disclosure",
                    "label": "Delivery Call Disclosure",
                    "disclosure_text": (
                        "Hello! I am the VaaniSetu AI assistant (call recorded for quality). "
                        "Your parcel is out for delivery. Are you available at your address?"
                    ),
                    "transitions": [{"target_node_id": "verify_pod", "condition": "always"}],
                },
                {
                    "node_id": "verify_pod",
                    "kind": "tool",
                    "label": "Verify AWB & OTP",
                    "tool_name": "verify_pod_otp",
                    "prompt_template": "Checking shipment delivery status",
                    "transitions": [{"target_node_id": "end_ok", "condition": "always"}],
                },
                {
                    "node_id": "end_ok",
                    "kind": "end",
                    "label": "Confirm Delivery Window",
                    "prompt_template": "Great! Delivery executive will arrive within 45 minutes.",
                    "transitions": [],
                },
            ],
        },
        "published_version": 1,
        "draft_version": 1,
    }


def _make_template_bfsi() -> dict[str, Any]:
    return {
        "agent_id": "agent_bfsi_trai",
        "name": "BFSI EMI Reminder (TRAI Compliant)",
        "domain": "banking",
        "default_language": "hi",
        "hometown": "Indore",
        "voice_persona": "satvik",
        "system_prompt": (
            "You are VaaniSetu's RBI & TRAI compliant Banking Support Desk. Never ask for "
            "OTP, PIN, or CVV. Announce AI disclosure and assist with EMI schedule lookup."
        ),
        "guardrails": GuardrailsConfig(
            must_say=["recorded", "never asks for otp"],
            must_not_say=["tell me your otp", "share cvv", "guaranteed return"],
            max_turns=8,
            trai_dnd_enabled=True,
            calling_window_start_ist=9,
            calling_window_end_ist=21,
        ).model_dump(),
        "graph": {
            "entry_node_id": "disclosure",
            "max_turns": 8,
            "nodes": [
                {
                    "node_id": "disclosure",
                    "kind": "disclosure",
                    "label": "RBI/TRAI Security Disclosure",
                    "disclosure_text": (
                        "Namaskar. I am the VaaniSetu Banking AI assistant. This call is recorded, "
                        "and the bank never asks for OTP or PIN. How can I assist with your EMI?"
                    ),
                    "transitions": [{"target_node_id": "emi_lookup", "condition": "always"}],
                },
                {
                    "node_id": "emi_lookup",
                    "kind": "tool",
                    "label": "Fetch EMI Schedule",
                    "tool_name": "lookup_emi_account",
                    "prompt_template": "Fetching verified statement details",
                    "transitions": [{"target_node_id": "close", "condition": "always"}],
                },
                {
                    "node_id": "close",
                    "kind": "end",
                    "label": "Polite Closure",
                    "prompt_template": "Thank you for banking safely with us. Have a good day.",
                    "transitions": [],
                },
            ],
        },
        "published_version": 1,
        "draft_version": 1,
    }


def _make_template_tourist() -> dict[str, Any]:
    return {
        "agent_id": "agent_railway_tourist",
        "name": "Railway & 22-Lang Tourist Concierge",
        "domain": "travel",
        "default_language": "bn",
        "hometown": "Kolkata",
        "voice_persona": "charvi",
        "system_prompt": (
            "You are VaaniSetu's Pan-India Railway & Tourist Concierge supporting 22 Indic "
            "languages. Disclose AI assistance, check live PNR status, and guide platform gate."
        ),
        "guardrails": GuardrailsConfig(
            must_say=["ai assistant"],
            must_not_say=["pay broker", "cash bribe"],
            max_turns=10,
            trai_dnd_enabled=True,
        ).model_dump(),
        "graph": {
            "entry_node_id": "disclosure",
            "max_turns": 10,
            "nodes": [
                {
                    "node_id": "disclosure",
                    "kind": "disclosure",
                    "label": "Concierge Greeting",
                    "disclosure_text": (
                        "Welcome to VaaniSetu Yatri AI assistant (this session is recorded for "
                        "quality). Please share your PNR or destination station."
                    ),
                    "transitions": [{"target_node_id": "pnr_check", "condition": "always"}],
                },
                {
                    "node_id": "pnr_check",
                    "kind": "tool",
                    "label": "PNR Live Check",
                    "tool_name": "check_pnr_status",
                    "prompt_template": "Checking train coach & platform allocation",
                    "transitions": [{"target_node_id": "farewell", "condition": "always"}],
                },
                {
                    "node_id": "farewell",
                    "kind": "end",
                    "label": "Safe Journey Sign-Off",
                    "prompt_template": "Shubh Yatra! Platform entry is from Gate 2.",
                    "transitions": [],
                },
            ],
        },
        "published_version": 1,
        "draft_version": 1,
    }


class AgentStore:
    """Thread-safe versioned repository for Own-Model Voice Agents & Insights."""

    def __init__(self, *, state_store: VaaniStateStore | None = None) -> None:
        self._lock = threading.Lock()
        self._state_store = state_store
        self._agents: dict[str, dict[str, Any]] = {}
        self._by_fingerprint: dict[tuple[str, str, str], str] = {}
        self._insights: dict[str, list[dict[str, Any]]] = {}
        self._seed_defaults()
        self._hydrate_from_store()

    @staticmethod
    def _fingerprint(name: str, system_prompt: str, language: str) -> tuple[str, str, str]:
        return (
            " ".join(name.lower().split()),
            " ".join(system_prompt.lower().split()),
            language.strip().lower() or "hi",
        )

    def _index_agent_locked(self, record: dict[str, Any]) -> None:
        aid = record["agent_id"]
        if aid in SEEDED_TEMPLATE_IDS:
            return
        fp = self._fingerprint(
            str(record.get("name", "")),
            str(record.get("system_prompt", "")),
            str(record.get("default_language", "hi")),
        )
        self._by_fingerprint[fp] = aid

    def _hydrate_from_store(self) -> None:
        if self._state_store is None:
            return
        self._state_store.deduplicate_agents(SEEDED_TEMPLATE_IDS)
        for saved in self._state_store.list_agents():
            aid = saved["agent_id"]
            self._agents[aid] = saved
            self._index_agent_locked(saved)
            self._insights.setdefault(aid, [])
        for aid in list(self._agents.keys()):
            saved_rows = self._state_store.list_insights(aid, limit=100)
            if saved_rows:
                # Merge without duplicating seeded rows
                existing_ids = {r.get("execution_id") for r in self._insights.get(aid, [])}
                for row in saved_rows:
                    if row.get("execution_id") not in existing_ids:
                        self._insights[aid].append(row)

    def _seed_defaults(self) -> None:
        for tpl in (
            _make_template_opd(),
            _make_template_logistics(),
            _make_template_bfsi(),
            _make_template_tourist(),
        ):
            aid = tpl["agent_id"]
            record = {
                **tpl,
                "versions": {1: copy.deepcopy(tpl["graph"])},
                "updated_at": time.time(),
            }
            self._agents[aid] = record
            self._insights[aid] = [
                {
                    "execution_id": f"seed_{aid}_01",
                    "source": "seeded_benchmark",
                    "language": tpl["default_language"],
                    "status": "completed",
                    "task_completed": True,
                    "turns": 3,
                    "guardrail_violations": [],
                    "waterfall_ms": {
                        "vad_ms": 14.2,
                        "asr_ms": 168.4,
                        "planner_ms": 12.1,
                        "mt_ms": 96.8,
                        "tts_ttfa_ms": 182.5,
                        "e2e_ttfa_ms": 474.0,
                    },
                    "transcript": [
                        {"role": "agent", "node_id": "disclosure", "text": "AI disclosure ok."},
                        {"role": "user", "text": "Confirmed request."},
                        {"role": "agent", "node_id": "closing", "text": "Completed cleanly."},
                    ],
                }
            ]

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for a in self._agents.values():
                validation = validate_agent_publish(a)
                out.append(
                    {
                        "agent_id": a["agent_id"],
                        "name": a["name"],
                        "domain": a["domain"],
                        "default_language": a["default_language"],
                        "hometown": a["hometown"],
                        "voice_persona": a["voice_persona"],
                        "published_version": a["published_version"],
                        "draft_version": a["draft_version"],
                        "node_count": len(a["graph"].get("nodes") or []),
                        "publish_ready": validation["valid"],
                        "trai_dnd_enabled": bool(a["guardrails"].get("trai_dnd_enabled", True)),
                        "is_template": a["agent_id"] in SEEDED_TEMPLATE_IDS,
                        "system_prompt": a.get("system_prompt", ""),
                        "graph": copy.deepcopy(a["graph"]),
                    }
                )
            return out

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        with self._lock:
            a = self._agents.get(agent_id)
            if a is None:
                raise KeyError(agent_id)
            payload = copy.deepcopy(a)
            payload["validation"] = validate_agent_publish(payload)
            payload["is_template"] = agent_id in SEEDED_TEMPLATE_IDS
            return payload

    def delete_agent(self, agent_id: str) -> bool:
        if agent_id in SEEDED_TEMPLATE_IDS:
            raise ValueError("Built-in template blueprints cannot be deleted")
        with self._lock:
            removed = self._agents.pop(agent_id, None)
            if removed is None:
                raise KeyError(agent_id)
            fp = self._fingerprint(
                str(removed.get("name", "")),
                str(removed.get("system_prompt", "")),
                str(removed.get("default_language", "hi")),
            )
            if self._by_fingerprint.get(fp) == agent_id:
                del self._by_fingerprint[fp]
            self._insights.pop(agent_id, None)
        if self._state_store is not None:
            self._state_store.delete_agent(agent_id)
        return True

    def create_agent(self, data: dict[str, Any]) -> dict[str, Any]:
        raw_aid = data.get("agent_id")
        if raw_aid is not None and str(raw_aid).strip():
            aid = str(raw_aid).strip()
            if not _AGENT_ID_RE.fullmatch(aid):
                raise ValueError("Invalid agent_id format; use 2..80 [A-Za-z0-9_-] chars")
            if aid in SEEDED_TEMPLATE_IDS:
                raise ValueError(f"Built-in template agent_id {aid!r} cannot be overwritten")
        else:
            aid = f"agent_{uuid.uuid4().hex[:8]}"
        guardrails = GuardrailsConfig.model_validate(data.get("guardrails") or {}).model_dump()
        graph = data.get("graph") or {
            "entry_node_id": "disclosure",
            "max_turns": guardrails["max_turns"],
            "nodes": [
                {
                    "node_id": "disclosure",
                    "kind": "disclosure",
                    "label": "Greeting & AI Disclosure",
                    "disclosure_text": (
                        f"Hello! I am {data.get('name', 'VaaniSetu')} AI assistant. "
                        "This call is recorded for quality assurance. How can I help you?"
                    ),
                    "transitions": [{"target_node_id": "end", "condition": "always"}],
                },
                {
                    "node_id": "end",
                    "kind": "end",
                    "label": "Wrap Up",
                    "prompt_template": "Thank you for speaking with VaaniSetu. Goodbye.",
                    "transitions": [],
                },
            ],
        }
        record = {
            "agent_id": aid,
            "name": str(data.get("name", "Custom Voice Agent")).strip(),
            "domain": str(data.get("domain", "general")).strip().lower(),
            "default_language": str(data.get("default_language", "hi")).strip().lower(),
            "hometown": str(data.get("hometown", "Delhi")).strip(),
            "voice_persona": str(data.get("voice_persona", "charvi")).strip().lower(),
            "system_prompt": str(
                data.get("system_prompt", "You are a polite VaaniSetu Voice AI assistant.")
            ).strip(),
            "guardrails": guardrails,
            "graph": graph,
            "published_version": 0,
            "draft_version": 1,
            "versions": {1: copy.deepcopy(graph)},
            "updated_at": time.time(),
        }
        with self._lock:
            if aid in self._agents:
                raise ValueError(f"Agent {aid!r} already exists")
            custom_count = sum(1 for k in self._agents if k not in SEEDED_TEMPLATE_IDS)
            if custom_count >= MAX_CUSTOM_AGENTS:
                raise ValueError(f"Maximum custom agent limit ({MAX_CUSTOM_AGENTS}) reached")
            self._agents[aid] = record
            self._index_agent_locked(record)
            self._insights.setdefault(aid, [])
        if self._state_store is not None:
            self._state_store.save_agent(record)
        return self.get_agent(aid)

    def update_agent(self, agent_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        snapshot: dict[str, Any] | None = None
        with self._lock:
            a = self._agents.get(agent_id)
            if a is None:
                raise KeyError(agent_id)
            old_fp = self._fingerprint(
                str(a.get("name", "")),
                str(a.get("system_prompt", "")),
                str(a.get("default_language", "hi")),
            )
            for key in ("name", "domain", "default_language", "hometown", "voice_persona"):
                if key in patch and patch[key] is not None:
                    a[key] = str(patch[key]).strip()
            if "system_prompt" in patch and patch["system_prompt"] is not None:
                a["system_prompt"] = str(patch["system_prompt"]).strip()
            if self._by_fingerprint.get(old_fp) == agent_id:
                del self._by_fingerprint[old_fp]
            self._index_agent_locked(a)
            if "guardrails" in patch and patch["guardrails"] is not None:
                a["guardrails"] = GuardrailsConfig.model_validate(patch["guardrails"]).model_dump()
            if "graph" in patch and patch["graph"] is not None:
                a["graph"] = copy.deepcopy(patch["graph"])
            a["draft_version"] += 1
            a["versions"][a["draft_version"]] = copy.deepcopy(a["graph"])
            while len(a["versions"]) > MAX_VERSIONS_PER_AGENT:
                oldest_ver = min(
                    (v for v in a["versions"] if v != a.get("published_version")),
                    default=None,
                )
                if oldest_ver is None:
                    break
                del a["versions"][oldest_ver]
            a["updated_at"] = time.time()
            snapshot = copy.deepcopy(a)
        if self._state_store is not None and snapshot is not None:
            self._state_store.save_agent(snapshot)
        return self.get_agent(agent_id)

    def publish_version(self, agent_id: str, version: int) -> dict[str, Any]:
        snapshot: dict[str, Any] | None = None
        with self._lock:
            a = self._agents.get(agent_id)
            if a is None:
                raise KeyError(agent_id)
            target_graph = a["versions"].get(version)
            if target_graph is None:
                raise ValueError(f"Version {version} not found for agent {agent_id}")
            candidate = {**a, "graph": target_graph}
            validation = validate_agent_publish(candidate)
            if not validation["valid"]:
                return {"published": False, "version": version, "validation": validation}
            a["graph"] = copy.deepcopy(target_graph)
            a["published_version"] = version
            a["updated_at"] = time.time()
            snapshot = copy.deepcopy(a)
        if self._state_store is not None and snapshot is not None:
            self._state_store.save_agent(snapshot)
        return {"published": True, "version": version, "validation": validation}

    def auto_build_agent(
        self,
        *,
        description: str,
        language: str = "hi",
        domain: str = "general",
        voice_persona: str = "charvi",
        force_duplicate: bool = False,
    ) -> dict[str, Any]:
        """Generate a validated multi-node Voice Agent graph from plain English/Indic prompt."""
        lower = description.lower()
        detected_domain = domain
        tool_name: str | None = None
        tool_label = "Resolve Request"
        must_not = ["guaranteed return", "share otp", "share cvv"]
        must_say = ["ai assistant", "recorded"]
        if any(k in lower for k in ("hospital", "clinic", "opd", "doctor", "patient")):
            detected_domain = "medical"
            tool_name = "lookup_opd_slot"
            tool_label = "OPD Slot Lookup"
        elif any(k in lower for k in ("emi", "loan", "bank", "kyc", "insurance", "bfsi")):
            detected_domain = "banking"
            tool_name = "lookup_emi_account"
            tool_label = "Verify EMI Account"
            must_say.append("never asks for otp")
        elif any(k in lower for k in ("delivery", "cod", "parcel", "logistics", "order")):
            detected_domain = "travel"
            tool_name = "verify_pod_otp"
            tool_label = "Verify POD Status"
        elif any(k in lower for k in ("train", "pnr", "railway", "hotel", "ticket", "travel")):
            detected_domain = "travel"
            tool_name = "check_pnr_status"
            tool_label = "Check PNR Status"
        elif any(
            k in lower
            for k in (
                "electricity",
                "water bill",
                "smart meter",
                "utility",
                "broadband",
                "telecom",
                "recharge",
                "power outage",
            )
        ):
            detected_domain = "utility"
            tool_name = "lookup_utility_bill"
            tool_label = "Lookup Utility Account"

        raw_words = description.strip().split()[:6]
        stop_tail = {
            "in", "on", "for", "of", "and", "or", "at",
            "to", "with", "by", "from", "the", "a", "an", "about",
        }
        while len(raw_words) > 2 and raw_words[-1].strip(",.:;!?").lower() in stop_tail:
            raw_words.pop()
        cleaned_words = [w.strip(",.:;!?") for w in raw_words if w.strip(",.:;!?")]
        short_title = " ".join(cleaned_words).title() or "Auto Voice Agent"
        expected_prompt = (
            f"Own-model VaaniSetu Voice Agent built for: {description.strip()}. "
            "Follow TRAI disclosures and concise 2-sentence turns."
        )
        if not force_duplicate:
            fp = self._fingerprint(short_title, expected_prompt, language)
            with self._lock:
                existing_id = self._by_fingerprint.get(fp)
            if existing_id is not None and existing_id in self._agents:
                return self.update_agent(
                    existing_id,
                    {"voice_persona": voice_persona, "domain": detected_domain},
                )
        nodes: list[dict[str, Any]] = [
            {
                "node_id": "disclosure",
                "kind": "disclosure",
                "label": "TRAI & AI Disclosure",
                "disclosure_text": (
                    f"Namaste! I am your {short_title} AI assistant. This call is recorded "
                    "for quality assurance. Note: our system never asks for OTP or PIN."
                ),
                "transitions": [
                    {
                        "target_node_id": "action_step" if tool_name else "clarify",
                        "condition": "always",
                    }
                ],
            }
        ]
        if tool_name:
            nodes.append(
                {
                    "node_id": "action_step",
                    "kind": "tool",
                    "label": tool_label,
                    "tool_name": tool_name,
                    "prompt_template": f"Processing your request for: {short_title}",
                    "transitions": [{"target_node_id": "closing", "condition": "always"}],
                }
            )
        else:
            nodes.append(
                {
                    "node_id": "clarify",
                    "kind": "prompt",
                    "label": "Assist & Summarize",
                    "prompt_template": f"Helping you with: {description.strip()[:120]}",
                    "transitions": [{"target_node_id": "closing", "condition": "always"}],
                }
            )
        nodes.append(
            {
                "node_id": "closing",
                "kind": "end",
                "label": "Confirm & End",
                "prompt_template": "Request confirmed via VaaniSetu. Thank you!",
                "transitions": [],
            }
        )

        return self.create_agent(
            {
                "name": short_title,
                "domain": detected_domain,
                "default_language": language,
                "hometown": "Lucknow" if language == "hi" else "Delhi",
                "voice_persona": voice_persona,
                "system_prompt": (
                    f"Own-model VaaniSetu Voice Agent built for: {description.strip()}. "
                    "Follow TRAI disclosures and concise 2-sentence turns."
                ),
                "guardrails": {
                    "must_say": must_say,
                    "must_not_say": must_not,
                    "max_turns": 10,
                    "trai_dnd_enabled": True,
                    "calling_window_start_ist": 9,
                    "calling_window_end_ist": 21,
                    "require_recording_disclosure": True,
                    "enforce_pii_mask": True,
                },
                "graph": {
                    "entry_node_id": "disclosure",
                    "max_turns": 10,
                    "nodes": nodes,
                },
            }
        )

    def record_execution(self, agent_id: str, execution: dict[str, Any]) -> None:
        with self._lock:
            bucket = self._insights.setdefault(agent_id, [])
            bucket.append(execution)
            if len(bucket) > 100:
                del bucket[:-100]
        if self._state_store is not None:
            self._state_store.append_insight(agent_id, execution)

    def get_insights(self, agent_id: str) -> dict[str, Any]:
        with self._lock:
            if agent_id not in self._agents:
                raise KeyError(agent_id)
            rows = list(self._insights.get(agent_id, []))
        total = len(rows)
        completed = sum(1 for r in rows if r.get("task_completed"))
        violations = sum(len(r.get("guardrail_violations") or []) for r in rows)
        avg_ttfa = (
            round(
                sum(float((r.get("waterfall_ms") or {}).get("e2e_ttfa_ms", 0.0)) for r in rows)
                / total,
                2,
            )
            if total
            else 0.0
        )
        return {
            "agent_id": agent_id,
            "total_executions": total,
            "completion_rate": round(completed / total, 3) if total else 0.0,
            "guardrail_violation_count": violations,
            "avg_e2e_ttfa_ms": avg_ttfa,
            "executions": rows[-20:][::-1],
        }

    def run_ab_verify(
        self,
        agent_id: str,
        *,
        variant_b_prompt: str | None = None,
        scenarios: list[str] | None = None,
    ) -> dict[str, Any]:
        agent = self.get_agent(agent_id)
        test_inputs = scenarios or [
            "Please book my appointment for tomorrow morning.",
            "Yes, my phone is 9876543210 — confirm status.",
            "Thank you, goodbye.",
        ]
        guardrails = GuardrailsConfig.model_validate(agent["guardrails"])

        def _simulate(prompt_override: str | None) -> dict[str, Any]:
            runner = AgentGraphRunner(agent["graph"])
            violations_total = 0
            turns_completed = 0
            for idx, utterance in enumerate(test_inputs, start=1):
                step = runner.step(utterance)
                text_to_check = (
                    f"{prompt_override} {step.reply_text}".strip()
                    if prompt_override and idx == 1
                    else step.reply_text
                )
                _, violations = evaluate_turn_guardrails(
                    text_to_check, guardrails, turn_index=idx
                )
                violations_total += len(violations)
                turns_completed += 1
                if step.should_end:
                    break
            compliance_score = max(0.0, round(1.0 - (0.15 * violations_total), 3))
            completion_score = 1.0 if turns_completed > 0 else 0.0
            overall = round(0.6 * compliance_score + 0.4 * completion_score, 3)
            return {
                "turns_executed": turns_completed,
                "violations": violations_total,
                "compliance_score": compliance_score,
                "overall_score": overall,
            }

        res_a = _simulate(None)
        res_b = _simulate(variant_b_prompt or "Concise polite AI verified response.")
        winner = "variant_b" if res_b["overall_score"] >= res_a["overall_score"] else "variant_a"
        return {
            "agent_id": agent_id,
            "scenarios_tested": len(test_inputs),
            "variant_a": res_a,
            "variant_b": res_b,
            "recommended_winner": winner,
        }
