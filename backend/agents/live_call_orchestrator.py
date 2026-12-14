"""O(1)/O(n) Autonomous Live Call Query Solver, Grounded KB & Human-Transfer Orchestrator."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from backend.security.guard import is_safe_outbound_http_url
from backend.security.ip_stealth import sanitize_public_payload, sanitize_public_text

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
LIVE_LLM_MODEL = os.getenv("VAANISETU_LIVE_CALL_LLM", "qwen3.5:9b").strip()
MIN_ANSWER_CONFIDENCE = 0.65
MAX_UNRESOLVED_TURNS = 2

# O(1) deterministic intent sets (instant < 1 ms resolution)
_TRANSFER_TRIGGERS = frozenset(
    {
        "human",
        "agent",
        "representative",
        "executive",
        "manager",
        "supervisor",
        "operator",
        "customer care",
        "insaan",
        "agent se baat",
        "human agent",
        "transfer",
        "transfer to human",
        "baat karni hai",
        "real person",
        "specialist",
    }
)
_DND_TRIGGERS = frozenset(
    {
        "stop calling",
        "do not call",
        "dnd",
        "opt out",
        "unsubscribe",
        "call mat karo",
        "band karo",
        "remove my number",
        "mat call",
    }
)
_AFFIRM_SHORTCUTS = frozenset(
    {
        "haan",
        "haan ji",
        "haanji",
        "yes",
        "ok",
        "okay",
        "theek hai",
        "sari",
        "aam",
        "avunu",
        "ji",
    }
)
_RESCHEDULE_SHORTCUTS = frozenset(
    {
        "kal",
        "kal baat",
        "kal baat karna",
        "main abhi busy hoon",
        "abhi busy",
        "busy hoon",
        "baad mein",
        "call later",
        "later",
        "reschedule",
    }
)
_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "can",
        "do",
        "for",
        "hai",
        "hain",
        "hoon",
        "how",
        "i",
        "in",
        "is",
        "it",
        "ka",
        "ke",
        "ki",
        "ko",
        "kya",
        "me",
        "mein",
        "mera",
        "meri",
        "mere",
        "my",
        "of",
        "on",
        "or",
        "par",
        "please",
        "se",
        "the",
        "to",
        "what",
        "when",
        "you",
        "your",
    }
)
_FORBIDDEN_OUTPUT_RE = re.compile(
    r"\b(?:share\s+your\s+otp|tell\s+me\s+your\s+otp|enter\s+(?:your\s+)?pin|"
    r"cvv\s+number|card\s+password|ollama|qwen3(?:\.5)?|deepseek|xtragpt|rtx\s*4060)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9\u0900-\u097f]+", re.IGNORECASE)

DOMAIN_KB_BY_AGENT: dict[str, list[dict[str, str]]] = {
    "agent_bfsi_trai": [
        {
            "q": "Mera EMI due date aur amount kya hai? EMI schedule kab hai?",
            "a": (
                "Aapka verified monthly EMI Rs. 4,250 har mahine ki 10 तारीख (10th) ko "
                "due hota hai. Aap UPI autopay ya netbanking se bina extra fee bhugtaan "
                "kar sakte hain."
            ),
            "tags": "emi due date amount schedule 4250 mahine 10th bhugtaan payment",
        },
        {
            "q": "Foreclosure ya pre-closure charges kitne hain? Loan close kaise karein?",
            "a": (
                "Floating-rate retail loans par zero foreclosure charge lagta hai, aur "
                "fixed-rate loans par 2% plus GST schedule applicable hota hai. "
                "Pre-closure statement aapke registered email par bheja jaata hai."
            ),
            "tags": "foreclosure preclosure close pre-closure charges loan penalty fee",
        },
        {
            "q": "KYC documents aur grievance officer contact kaise milega?",
            "a": (
                "KYC update ke liye PAN ya Aadhaar DPDP-masked mode mein accept hota hai. "
                "Grievance officer ke liye 1800-103-2027 ya "
                "grievance@vaanisetu-bfsi.in par sampark karein."
            ),
            "tags": "kyc documents pan aadhaar grievance officer complaint helpline 1800",
        },
        {
            "q": "Bounce charges ya late fee kaise check karein ya callback schedule?",
            "a": (
                "Hum RBI 08:00 se 19:00 IST window ke andar hi callback schedule karte "
                "hain. Agar chaahein toh abhi 0 dabakar live specialist se baat karein."
            ),
            "tags": "bounce late fee callback schedule rbi window specialist",
        },
    ],
    "agent_logistics_pod": [
        {
            "q": "Mera COD parcel kab deliver hoga? Delivery reschedule karna hai",
            "a": (
                "Aapka COD parcel Rs. 1,490 dispatch slot agle 2 ghante mein scheduled "
                "hai. Kal subah 10 AM se 12 PM slot ke liye bhi reschedule kar sakte hain."
            ),
            "tags": "cod parcel delivery reschedule slot time address dispatch ndr",
        },
        {
            "q": "OTP ya POD verification bina shared kiye parcel kaise milega?",
            "a": (
                "Suraksha ke liye doorstep par sirf SMS mein aaya 4-digit delivery "
                "confirmation batayein; hamare executive kabhi UPI PIN ya CVV nahi "
                "poochte."
            ),
            "tags": "otp pod delivery executive verification pin safety",
        },
        {
            "q": "Parcel cancel ya refund return desk se contact kaise karein?",
            "a": (
                "NDR helpdesk ke liye 1800-204-8820 par sampark karein ya hub "
                "coordinator se jodne ke liye 0 dabayein."
            ),
            "tags": "cancel refund return desk hub grievance 1800",
        },
    ],
    "agent_hospital_opd": [
        {
            "q": "Cardiology ya General Medicine OPD timings aur appointment slot kya hain?",
            "a": (
                "OPD desk subah 9:00 AM se shaam 6:00 PM tak khula rehta hai. Kal "
                "subah 10:30 AM Cardiology OPD slot available hai (Token OPD-42)."
            ),
            "tags": "opd timings cardiology medicine doctor appointment slot token",
        },
        {
            "q": "Prescription refill aur DPDP privacy summary kaise milegi?",
            "a": (
                "Aapke prescription aur follow-up visit ki masked summary SMS par bheji "
                "jaati hai, aur hamare compute server par 0 bytes audio store hota hai."
            ),
            "tags": "prescription rx refill summary report dpdp privacy",
        },
    ],
}


def get_domain_kb_for_agent(agent_id: str) -> list[dict[str, str]]:
    """Return curated KB facts for a seeded or custom voice agent ID."""
    return DOMAIN_KB_BY_AGENT.get(agent_id, DOMAIN_KB_BY_AGENT["agent_bfsi_trai"])


@dataclass(slots=True)
class CallTurnDecision:
    action: str  # "answer" | "clarify" | "transfer_human" | "dnd_opt_out"
    reply_text: str
    confidence: float
    source: str  # "fast_path" | "kb_exact" | "llm_grounded" | "auto_transfer"
    transfer_reason: str = ""
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BoundedCallEventHub:
    """O(1) bounded in-memory pub-sub for streaming live Plivo call transcripts to UI."""

    def __init__(self, max_calls: int = 256, max_events_per_call: int = 120) -> None:
        self._max_calls = max_calls
        self._max_events = max_events_per_call
        self._history: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
        self._meta: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._cond: asyncio.Condition | None = None

    def register_call(self, call_id: str, meta: dict[str, Any]) -> None:
        clean_meta = sanitize_public_payload(dict(meta))
        if call_id not in self._meta and len(self._meta) >= self._max_calls:
            self._meta.popitem(last=False)
        self._meta[call_id] = clean_meta
        self._meta.move_to_end(call_id)

    def recent_calls(self, limit: int = 15) -> list[dict[str, Any]]:
        items = list(self._meta.values())[-max(1, limit) :]
        items.reverse()
        return items

    def publish(self, call_id: str, event: dict[str, Any]) -> None:
        safe_event = sanitize_public_payload(dict(event))
        if call_id not in self._history:
            if len(self._history) >= self._max_calls:
                self._history.popitem(last=False)
            self._history[call_id] = []
        else:
            self._history.move_to_end(call_id)
        buf = self._history[call_id]
        if len(buf) >= self._max_events:
            del buf[0]
        safe_event.setdefault("seq", len(buf))
        safe_event.setdefault("ts", time.time())
        buf.append(safe_event)
        cond = self._cond
        if cond is not None:
            try:
                loop = asyncio.get_running_loop()
                loop.call_soon_threadsafe(self._notify_waiters)
            except RuntimeError:
                pass

    def _notify_waiters(self) -> None:
        if self._cond is None:
            return

        async def _wake() -> None:
            assert self._cond is not None
            async with self._cond:
                self._cond.notify_all()

        asyncio.create_task(_wake())

    async def wait_for_updates(self, timeout_s: float = 10.0) -> None:
        if self._cond is None:
            self._cond = asyncio.Condition()
        try:
            async with asyncio.timeout(timeout_s):
                async with self._cond:
                    await self._cond.wait()
        except TimeoutError:
            return

    def snapshot(self, call_id: str, since_index: int = 0) -> list[dict[str, Any]]:
        buf = self._history.get(call_id)
        if not buf or since_index >= len(buf):
            return []
        return list(buf[since_index:])


def mask_phone_dpdp(phone: str) -> str:
    """DPDP data-minimization phone masking (+91 ••••••2356) in O(n)."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "••••"
    return f"+91 ••••••{digits[-4:]}"


def split_streaming_clauses(text: str) -> list[str]:
    """Split reply into natural TTS clauses so first audio starts in < 250 ms."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[।.?!])\s+", cleaned) if p.strip()]
    return parts or [cleaned]


def retrieve_top_kb_facts(
    query: str,
    kb_entries: list[dict[str, str]],
    limit: int = 3,
) -> list[dict[str, str]]:
    """O(n) stop-word-filtered token-overlap retrieval across pre-loaded domain KB."""
    q_tokens = {tok for tok in _TOKEN_RE.findall((query or "").lower()) if tok not in _STOP_WORDS}
    if not q_tokens or not kb_entries:
        return []
    scored: list[tuple[float, dict[str, str]]] = []
    for entry in kb_entries:
        haystack = f"{entry.get('q', '')} {entry.get('a', '')} {entry.get('tags', '')}".lower()
        e_tokens = {tok for tok in _TOKEN_RE.findall(haystack) if tok not in _STOP_WORDS}
        if not e_tokens:
            continue
        overlap = len(q_tokens & e_tokens)
        if overlap > 0:
            score = overlap / max(1.0, float(len(q_tokens)))
            if score >= 0.22:
                scored.append((score, entry))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def _elapsed_ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 2)


def resolve_customer_query(
    caller_text: str,
    domain_kb: list[dict[str, str]],
    language_hint: str = "hi",
    unresolved_turns: int = 0,
    timeout_s: float = 4.5,
) -> CallTurnDecision:
    """Solve caller query accurately or deterministically transfer to a human specialist."""
    t0 = time.perf_counter()
    clean = (caller_text or "").strip()
    lower = clean.lower()

    if any(phrase in lower for phrase in _DND_TRIGGERS):
        reply = (
            "आपका नंबर तुरंत डी.एन.डी. सूची में जोड़ दिया गया है। अब आपको यह कॉल नहीं आएगा। धन्यवाद।"
            if language_hint == "hi"
            else (
                "Your number has been added to our DND opt-out list immediately. "
                "You will not receive further calls."
            )
        )
        return CallTurnDecision("dnd_opt_out", reply, 1.0, "fast_path", latency_ms=_elapsed_ms(t0))

    if any(phrase in lower for phrase in _TRANSFER_TRIGGERS):
        reply = (
            "मैं आपको अभी हमारे लाइव विशेषज्ञ एजेंट से जोड़ रही हूँ, कृपया लाइन पर बने रहें।"
            if language_hint == "hi"
            else (
                "Connecting you directly to our live specialist agent right now. "
                "Please stay on the line."
            )
        )
        return CallTurnDecision(
            "transfer_human",
            reply,
            1.0,
            "fast_path",
            "caller_requested_human",
            latency_ms=_elapsed_ms(t0),
        )

    if lower in _RESCHEDULE_SHORTCUTS:
        reply = (
            "जी बिल्कुल, आपका कॉलबैक अगले सक्रिय समय के लिए सुरक्षित कर लिया गया है। धन्यवाद।"
            if language_hint == "hi"
            else "Noted — callback scheduled within the permitted calling window. Thank you."
        )
        return CallTurnDecision("answer", reply, 0.96, "fast_path", latency_ms=_elapsed_ms(t0))

    if lower in _AFFIRM_SHORTCUTS and domain_kb:
        return CallTurnDecision(
            "answer",
            sanitize_public_text(domain_kb[0]["a"]),
            0.92,
            "fast_path",
            latency_ms=_elapsed_ms(t0),
        )

    top_facts = retrieve_top_kb_facts(clean, domain_kb, limit=3)
    if not top_facts:
        if unresolved_turns + 1 >= MAX_UNRESOLVED_TURNS:
            reply = (
                "इस प्रश्न के सटीक समाधान के लिए मैं आपको हमारे लाइव एजेंट से जोड़ रही हूँ।"
                if language_hint == "hi"
                else (
                    "I want to make sure you get the exact right answer — "
                    "transferring you to a live specialist now."
                )
            )
            return CallTurnDecision(
                "transfer_human",
                reply,
                0.0,
                "auto_transfer",
                "no_verified_kb_answer",
                latency_ms=_elapsed_ms(t0),
            )
        reply = (
            "कृपया अपना प्रश्न थोड़ा और स्पष्ट बताएं, या लाइव एजेंट से बात करने के लिए 0 दबाएं।"
            if language_hint == "hi"
            else "Could you clarify your question briefly, or press 0 to speak to a live agent?"
        )
        return CallTurnDecision(
            "clarify",
            reply,
            0.4,
            "fast_path",
            "kb_miss_clarify",
            latency_ms=_elapsed_ms(t0),
        )

    chat_url = f"{OLLAMA_BASE_URL}/api/chat"
    if not is_safe_outbound_http_url(chat_url):
        return CallTurnDecision(
            "answer",
            sanitize_public_text(top_facts[0]["a"]),
            0.85,
            "kb_exact",
            latency_ms=_elapsed_ms(t0),
        )

    kb_context = "\n".join(f"- Q: {f['q']} | A: {f['a']}" for f in top_facts)
    sys_prompt = (
        "You are VaaniSetu, a polite sovereign Indian enterprise voice assistant.\n"
        "Answer ONLY using Verified Knowledge in 1-2 short spoken sentences matching the "
        "caller language.\n"
        "NEVER ask for OTP, PIN, or CVV. NEVER invent amounts, dates, or policies.\n"
        "If Verified Knowledge cannot clearly answer, set action='transfer_human' "
        "and confidence=0.3.\n"
        'Return strict JSON: {"action":"answer"|"clarify"|"transfer_human",'
        '"confidence":0.0,"reply_text":"...","transfer_reason":""}'
    )
    user_prompt = f"Verified Knowledge:\n{kb_context}\n\nCaller ({language_hint}): {clean}"

    try:
        with httpx.Client(timeout=timeout_s) as client:
            resp = client.post(
                chat_url,
                json={
                    "model": LIVE_LLM_MODEL,
                    "think": False,
                    "stream": False,
                    "format": "json",
                    "keep_alive": "15m",
                    "options": {"temperature": 0.0, "num_ctx": 2048, "num_predict": 140},
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
        if resp.status_code == 200:
            content = str(((resp.json().get("message") or {}).get("content")) or "{}")
            parsed = json.loads(content)
            action = str(parsed.get("action", "clarify")).strip()
            conf = float(parsed.get("confidence", 0.0))
            reply = sanitize_public_text(str(parsed.get("reply_text", "")).strip())
            reason = str(parsed.get("transfer_reason", "")).strip()

            if not reply or _FORBIDDEN_OUTPUT_RE.search(reply):
                action, conf, reason = "transfer_human", 0.0, "guardrail_blocked_output"

            if action == "transfer_human" or conf < MIN_ANSWER_CONFIDENCE:
                handoff = (
                    "इस विषय पर सटीक सहायता के लिए मैं आपकी कॉल लाइव एजेंट को ट्रांसफर कर रही हूँ।"
                    if language_hint == "hi"
                    else (
                        "Transferring your call to a live specialist agent who can "
                        "resolve this directly."
                    )
                )
                return CallTurnDecision(
                    "transfer_human",
                    handoff,
                    round(conf, 3),
                    "auto_transfer",
                    reason or "low_confidence",
                    latency_ms=_elapsed_ms(t0),
                )

            if action in {"answer", "clarify"}:
                return CallTurnDecision(
                    action,
                    reply,
                    round(min(1.0, conf), 3),
                    "llm_grounded",
                    latency_ms=_elapsed_ms(t0),
                )
    except (httpx.HTTPError, ValueError, TypeError, json.JSONDecodeError):
        pass

    return CallTurnDecision(
        "answer",
        sanitize_public_text(top_facts[0]["a"]),
        0.80,
        "kb_exact",
        latency_ms=_elapsed_ms(t0),
    )
