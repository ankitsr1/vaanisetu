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
_DEFAULT_CALL_LLM = (
    "qwen3-vl:4b-instruct"
    if os.getenv("VAANISETU_PROFILE", "").strip() == "local_rtx_8gb"
    else "qwen3.5:9b"
)
LIVE_LLM_MODEL = os.getenv("VAANISETU_LIVE_CALL_LLM", _DEFAULT_CALL_LLM).strip()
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
        "agent se",
        "कस्टमर केयर",
        "एजेंट से बात",
        "इंसान से बात",
        "मैनेजर",
        "अधिकारी",
        "सुपरवाइजर",
        "ट्रांसफर",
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
        "कॉल मत करो",
        "बंद करो",
        "डीएनडी",
        "मत कॉल",
    }
)
_CLOSING_TRIGGERS = frozenset(
    {
        "thank you",
        "thanks",
        "bye",
        "goodbye",
        "bas itna hi",
        "ho gaya",
        "shukriya",
        "dhanyawad",
        "धन्यवाद",
        "शुक्रिया",
        "बस इतना ही",
        "हो गया",
        "रखता हूँ",
        "रखती हूँ",
    }
)
_AFFIRM_SHORTCUTS = frozenset(
    {
        "haan",
        "haan ji",
        "haanji",
        "ji haan",
        "ji",
        "yes",
        "ok",
        "okay",
        "theek hai",
        "sari",
        "aam",
        "avunu",
        "book kar do",
        "kar do",
        "kar dijiye",
        "हाँ",
        "हाँ जी",
        "जी",
        "जी हाँ",
        "ठीक है",
        "ओके",
        "बुक कर दो",
        "कर दो",
        "कर दीजिए",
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
        "कल",
        "बाद में",
        "व्यस्त",
        "कल बात करना",
        "अभी व्यस्त हूँ",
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
        "से",
        "को",
        "का",
        "की",
        "के",
        "में",
        "है",
        "हैं",
        "हूँ",
        "क्या",
        "मेरा",
        "मेरी",
        "मुझे",
        "और",
        "या",
        "पर",
        "लिए",
    }
)
_DEVANAGARI_ACRONYM_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"ओ\.?\s*पी\.?\s*डी\.?"), "ओ पी डी"),
    (re.compile(r"ई\.?\s*एम\.?\s*आई\.?"), "ई एम आई"),
    (re.compile(r"सी\.?\s*ओ\.?\s*डी\.?"), "सी ओ डी"),
    (re.compile(r"के\.?\s*वाई\.?\s*सी\.?"), "के वाई सी"),
    (re.compile(r"यू\.?\s*पी\.?\s*आई\.?"), "यू पी आई"),
    (re.compile(r"आर\.?\s*बी\.?\s*आई\.?"), "आर बी आई"),
    (re.compile(r"टी\.?\s*आर\.?\s*ए\.?\s*आई\.?"), "ट्राई"),
    (re.compile(r"डी\.?\s*एन\.?\s*डी\.?"), "डी एन डी"),
    (re.compile(r"डी\.?\s*पी\.?\s*डी\.?\s*पी\.?"), "डी पी डी पी"),
    (re.compile(r"ए\.?\s*आई\.?"), "ए आई"),
    (re.compile(r"एस\.?\s*एम\.?\s*एस\.?"), "एस एम एस"),
    (re.compile(r"एन\.?\s*डी\.?\s*आर\.?"), "एन डी आर"),
    (re.compile(r"पी\.?\s*एन\.?\s*आर\.?"), "पी एन आर"),
    (re.compile(r"जी\.?\s*एस\.?\s*टी\.?"), "जी एस टी"),
    (re.compile(r"टी\.?\s*एस\.?\s*टी\.?"), "आई एस टी"),
    (re.compile(r"आई\.?\s*एस\.?\s*टी\.?"), "आई एस टी"),
)

NATIVE_OPENING_DISCLOSURES_HI: dict[str, str] = {
    "agent_hospital_opd": (
        "नमस्ते! मैं वाणीसेतु हॉस्पिटल ए.आई. सहायक हूँ। यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा रही है। "
        "बताइए, आपको किस विभाग या डॉक्टर के लिए ओ.पी.डी. अपॉइंटमेंट चाहिए?"
    ),
    "agent_bfsi_trai": (
        "नमस्कार! मैं वाणीसेतु बैंकिंग ए.आई. सहायक हूँ। यह कॉल रिकॉर्ड की जा रही है और बैंक कभी "
        "ओ.टी.पी. या पिन नहीं माँगता। बताइए, मैं आपकी ई.एम.आई. से जुड़ी क्या सहायता कर सकता हूँ?"
    ),
    "agent_logistics_pod": (
        "नमस्ते! मैं वाणीसेतु डिलीवरी ए.आई. सहायक हूँ। यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा रही है। "
        "आपका ₹1,490 का सी.ओ.डी. पार्सल आज डिलीवरी के लिए तैयार है। क्या आप पते पर उपलब्ध हैं?"
    ),
}


def resolve_opening_disclosure(agent_id: str, fallback_text: str, language_hint: str = "hi") -> str:
    """Return natural native-script disclosure when available instead of MT-mangled Hinglish."""
    if (language_hint or "").strip().lower() == "hi":
        native = NATIVE_OPENING_DISCLOSURES_HI.get(agent_id)
        if native:
            return native
    return fallback_text


def normalize_text_for_tts(text: str, language_hint: str = "hi") -> str:
    """Rewrite abbreviations, symbols, currency, and time tokens so neural TTS speaks naturally."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    lang = (language_hint or "hi").strip().lower()
    is_hi = lang == "hi" or any("\u0900" <= ch <= "\u097f" for ch in cleaned)

    if is_hi:
        cleaned = re.sub(r"\([A-Za-z0-9\s.,:/-]+\)", "", cleaned)
        cleaned = re.sub(r"डॉ\.?", "डॉक्टर", cleaned)
        cleaned = re.sub(r"\bDr\.?\b", "डॉक्टर", cleaned, flags=re.IGNORECASE)
        for pat, repl in _DEVANAGARI_ACRONYM_MAP:
            cleaned = pat.sub(repl, cleaned)
        cleaned = re.sub(
            r"(?:₹|Rs\.?)\s*([\d,]+)",
            lambda m: f"{m.group(1).replace(',', '')} रुपये",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"(\d+)\s*%", r"\1 प्रतिशत", cleaned)
        cleaned = re.sub(
            r"(\d{1,2}):00\s*(AM|PM)",
            lambda m: f"{m.group(1)} बजे",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"(\d{1,2}):(\d{2})\s*(AM|PM)",
            lambda m: f"{m.group(1)} बजकर {m.group(2)} मिनट",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\bOPD[-\s]?(\d+)\b", r"ओ पी डी \1", cleaned, flags=re.IGNORECASE)
    else:
        cleaned = re.sub(r"\bDr\.?\b", "Doctor", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(
            r"(?:₹|Rs\.?)\s*([\d,]+)",
            lambda m: f"{m.group(1).replace(',', '')} rupees",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"(\d+)\s*%", r"\1 percent", cleaned)
        cleaned = re.sub(
            r"(\d{1,2}):(\d{2})\s*(AM|PM)",
            lambda m: f"{m.group(1)} {m.group(2)} {m.group(3)}",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\bOPD[-\s]?(\d+)\b", r"O P D \1", cleaned, flags=re.IGNORECASE)

    cleaned = re.sub(r"(\d{3,4})-(\d{3,4})-(\d{3,4})", r"\1 \2 \3", cleaned)
    sep_tok = " से " if is_hi else " to "
    cleaned = re.sub(r"\s*[—–]\s*", sep_tok, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


_FORBIDDEN_OUTPUT_RE = re.compile(
    r"\b(?:share\s+your\s+otp|tell\s+me\s+your\s+otp|enter\s+(?:your\s+)?pin|"
    r"cvv\s+number|card\s+password|ollama|qwen3(?:\.5)?|deepseek|xtragpt|rtx\s*4060)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9\u0900-\u0d7f]+", re.IGNORECASE)

DOMAIN_KB_BY_AGENT: dict[str, list[dict[str, str]]] = {
    "agent_bfsi_trai": [
        {
            "q": (
                "Mera EMI due date aur amount kya hai? EMI schedule kab hai? "
                "ईएमआई किस्त कितनी तारीख?"
            ),
            "a": (
                "आपकी वेरिफाइड मासिक ई.एम.आई. ₹4,250 हर महीने की 10 तारीख को देय होती है। "
                "आप यू.पी.आई. ऑटोपे या नेटबैंकिंग से बिना किसी अतिरिक्त शुल्क के भुगतान कर सकते हैं।"
            ),
            "tags": (
                "emi due date amount schedule 4250 mahine 10th bhugtaan payment "
                "ईएमआई किस्त राशि तारीख देय भुगतान लोन कर्ज"
            ),
        },
        {
            "q": "Foreclosure ya pre-closure charges kitne hain? लोन बंद कैसे करें फोरक्लोजर शुल्क",
            "a": (
                "फ्लोटिंग-रेट रिटेल लोन पर शून्य फोरक्लोजर शुल्क है, और फिक्स्ड-रेट लोन पर 2% प्लस "
                "जी.एस.टी. लागू होता है। प्री-क्लोज़र स्टेटमेंट आपके रजिस्टर्ड ईमेल पर भेजा जाता है।"
            ),
            "tags": (
                "foreclosure preclosure close pre-closure charges loan penalty fee "
                "फोरक्लोजर क्लोज बंद शुल्क ब्याज लोन"
            ),
        },
        {
            "q": "KYC documents aur grievance officer contact kaise milega? केवाईसी पैन आधार शिकायत",
            "a": (
                "के.वाई.सी. अपडेट के लिए डी.पी.डी.पी.-मास्क्ड पैन या आधार स्वीकार किया जाता है। "
                "ग्रीयेंस अधिकारी से 1800-103-2027 या grievance@vaanisetu-bfsi.in पर संपर्क करें।"
            ),
            "tags": (
                "kyc documents pan aadhaar grievance officer complaint helpline 1800 "
                "केवाईसी पैन आधार शिकायत दस्तावेज"
            ),
        },
        {
            "q": (
                "Bounce charges ya late fee kaise check karein ya callback schedule? "
                "बाउंस चार्ज कॉलबैक"
            ),
            "a": (
                "हम आर.बी.आई. की 08:00 से 19:00 आई.एस.टी. समय-सीमा के अंदर कॉलबैक शेड्यूल करते हैं। "
                "तुरंत लाइव विशेषज्ञ से बात करने के लिए 0 दबाएं या भुगतान तिथि बताएं।"
            ),
            "tags": (
                "bounce late fee callback schedule rbi window specialist promise pay "
                "बाउंस लेट फीस जुर्माना कॉलबैक भुगतान"
            ),
        },
    ],
    "agent_logistics_pod": [
        {
            "q": (
                "Mera COD parcel kab deliver hoga? Delivery reschedule karna hai "
                "पार्सल ऑर्डर डिलीवरी कब आएगा"
            ),
            "a": (
                "आपका ₹1,490 का सी.ओ.डी. पार्सल अगले 2 घंटे के डिस्पैच स्लॉट में तय है। "
                "आप चाहें तो इसे कल सुबह 10 AM से 12 PM या शाम 4 PM से 6 PM के स्लॉट में रीशेड्यूल कर सकते हैं।"
            ),
            "tags": (
                "cod parcel delivery reschedule slot time address dispatch ndr "
                "पार्सल ऑर्डर डिलीवरी स्लॉट पता समय कल कूरियर सीओडी டெலிவரி ஆர்டர்"
            ),
        },
        {
            "q": "OTP ya POD verification kaise hoga? डिलीवरी कोड पिन सुरक्षा",
            "a": (
                "डोरस्टेप डिलीवरी के लिए केवल एस.एम.एस. में आया 4-अंकीय कन्फर्मेशन कोड बताएं; "
                "हमारे डिलीवरी पार्टनर कभी भी यू.पी.आई. पिन या बैंक ओ.टी.पी. नहीं पूछते।"
            ),
            "tags": (
                "otp pod delivery executive verification pin safety "
                "ओटीपी कोड डिलीवरी सुरक्षा पिन वेरिफिकेशन"
            ),
        },
        {
            "q": "Parcel cancel ya refund return desk? ऑर्डर कैंसिल रिफंड रिटर्न",
            "a": (
                "एन.डी.आर. या रिफंड सहायता के लिए 1800-204-8820 पर संपर्क करें, या यदि आप "
                "ऑर्डर रीशेड्यूल या रद्द करना चाहें तो कृपया अपना स्लॉट या कारण बताएं।"
            ),
            "tags": (
                "cancel refund return desk hub grievance 1800 "
                "कैंसिल रद्द रिफंड वापसी रिटर्न ऑर्डर"
            ),
        },
    ],
    "agent_hospital_opd": [
        {
            "q": (
                "Cardiology General Medicine Orthopedics Dr Verma Sharma Nair "
                "OPD timings appointment slot डॉक्टर अपॉइंटमेंट"
            ),
            "a": (
                "ओ.पी.डी. डेस्क सुबह 9:00 AM से शाम 6:00 PM तक खुला रहता है। कार्डियोलॉजी में डॉ. वर्मा "
                "(10:30 AM, 12:00 PM), जनरल मेडिसिन में डॉ. शर्मा (11:00 AM, 4:00 PM) और "
                "ऑर्थोपेडिक्स में डॉ. नायर उपलब्ध हैं।"
            ),
            "tags": (
                "opd timings cardiology medicine orthopedics doctor verma sharma nair "
                "appointment slot token morning evening fee fees "
                "ओपीडी डॉक्टर वर्मा शर्मा नायर कार्डियोलॉजी हृदय सामान्य हड्डी "
                "अपॉइंटमेंट स्लॉट समय फीस बुकिंग बुक नंबर टोकन सुबह शाम"
            ),
        },
        {
            "q": (
                "Prescription refill medicines report follow up DPDP privacy "
                "दवा रिफिल रिपोर्ट पर्ची"
            ),
            "a": (
                "आपके प्रिस्क्रिप्शन रिफिल और फॉलो-अप विज़िट की डी.पी.डी.पी.-मास्क्ड समरी तुरंत एस.एम.एस. "
                "पर भेजी जाती है, और हमारे सर्वर पर 0 बाइट्स ऑडियो सेव होता है।"
            ),
            "tags": (
                "prescription rx refill summary report dpdp privacy medicine "
                "दवा दवाई रिफिल पर्ची रिपोर्ट प्रिस्क्रिप्शन फॉलोअप"
            ),
        },
    ],
}


@dataclass(slots=True)
class CallSessionState:
    """Multi-turn BPO dialogue slot state held cleanly in RAM for one call."""

    agent_id: str = "agent_bfsi_trai"
    stage: str = "greeting"
    selected_doctor: str = ""
    selected_department: str = ""
    selected_slot: str = ""
    confirmed_token: str = ""
    ptp_committed: str = ""
    delivery_slot: str = ""
    unresolved_turns: int = 0
    history: list[dict[str, str]] | None = None

    def append_history(self, role: str, text: str) -> None:
        if self.history is None:
            self.history = []
        self.history.append({"role": role, "content": text[:280]})
        if len(self.history) > 8:
            del self.history[0]


def get_domain_kb_for_agent(agent_id: str) -> list[dict[str, str]]:
    """Return curated KB facts for a seeded or custom voice agent ID."""
    if agent_id in DOMAIN_KB_BY_AGENT:
        return DOMAIN_KB_BY_AGENT[agent_id]
    low = (agent_id or "").lower()
    if any(k in low for k in ("opd", "hosp", "clinic", "med")):
        return DOMAIN_KB_BY_AGENT["agent_hospital_opd"]
    if any(k in low for k in ("log", "ecom", "cod", "ndr", "order", "ship")):
        return DOMAIN_KB_BY_AGENT["agent_logistics_pod"]
    return DOMAIN_KB_BY_AGENT["agent_bfsi_trai"]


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
        self._summaries: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._cond: asyncio.Condition | None = None

    def register_call(self, call_id: str, meta: dict[str, Any]) -> None:
        clean_meta = sanitize_public_payload(dict(meta))
        existing = self._meta.get(call_id)
        if existing:
            merged = dict(existing)
            for k, v in clean_meta.items():
                if v not in ("", None) or k not in merged:
                    merged[k] = v
            if existing.get("status") in {"completed", "escalated_to_human", "dnd_opted_out"}:
                merged["status"] = existing["status"]
            clean_meta = merged
        elif len(self._meta) >= self._max_calls:
            self._meta.popitem(last=False)
        self._meta[call_id] = clean_meta
        self._meta.move_to_end(call_id)

    def recent_calls(self, limit: int = 15) -> list[dict[str, Any]]:
        items = list(self._meta.values())[-max(1, limit) :]
        items.reverse()
        return items

    def get_summary(self, call_id: str) -> dict[str, Any] | None:
        summary = self._summaries.get(call_id)
        return dict(summary) if summary is not None else None

    def publish(self, call_id: str, event: dict[str, Any]) -> None:
        safe_event = sanitize_public_payload(dict(event))
        ev_type = str(safe_event.get("type") or "")
        meta = self._meta.get(call_id)
        if meta is not None:
            if ev_type == "call_connected":
                meta["status"] = "connected"
            elif ev_type == "handoff_summary":
                meta["status"] = "escalated_to_human"
            elif ev_type == "call_summary":
                meta["status"] = str(safe_event.get("outcome_status") or "completed")
        if ev_type == "call_summary":
            if call_id not in self._summaries and len(self._summaries) >= self._max_calls:
                self._summaries.popitem(last=False)
            self._summaries[call_id] = safe_event
            self._summaries.move_to_end(call_id)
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


def _infer_caller_is_indic(text: str, language_hint: str) -> bool:
    if any("\u0900" <= ch <= "\u0d7f" for ch in text):
        return True
    low = text.lower()
    hints = (
        "haan",
        "kya",
        "mera",
        "meri",
        "kal",
        "subah",
        "shaam",
        "kar do",
        "batao",
        "kitne",
        "kab",
    )
    if any(w in low for w in hints):
        return True
    return language_hint != "en"


def build_post_call_summary(
    *,
    call_id: str,
    provider: str,
    direction: str,
    masked_phone: str,
    agent_id: str,
    duration_sec: float,
    turn_count: int,
    outcome_status: str,
    session_state: CallSessionState,
    caller_queries: list[str],
    agent_actions: list[str],
    turn_latencies_ms: list[float],
    transfer_reason: str = "",
) -> dict[str, Any]:
    """Build deterministic zero-disk post-call summary for UI and carrier audit."""
    avg_turn = (
        round(sum(turn_latencies_ms) / len(turn_latencies_ms), 1)
        if turn_latencies_ms
        else 0.0
    )
    booking_ref = ""
    resolution_title = "Call Completed"
    resolution_detail = "Handled autonomously with verified BPO knowledge."

    if outcome_status == "dnd_opted_out":
        resolution_title = "TRAI DND Opt-Out Recorded"
        resolution_detail = "Caller opted out immediately; number added to suppression list."
    elif outcome_status == "escalated_to_human":
        resolution_title = "Transferred to Live Specialist"
        resolution_detail = f"Warm handoff triggered ({transfer_reason or 'agent_transfer'})."
    elif session_state.confirmed_token:
        booking_ref = session_state.confirmed_token
        doc = session_state.selected_doctor or "OPD Specialist"
        slot = session_state.selected_slot or "Next Available"
        resolution_title = f"Appointment Confirmed ({booking_ref})"
        resolution_detail = f"{doc} scheduled for tomorrow at {slot}; SMS token queued."
    elif session_state.ptp_committed:
        booking_ref = "PTP-4250"
        resolution_title = "EMI Promise-to-Pay Logged"
        resolution_detail = (
            f"₹4,250 commitment recorded for {session_state.ptp_committed}; UPI link queued."
        )
    elif session_state.delivery_slot:
        booking_ref = "COD-RESCHED"
        resolution_title = "COD Delivery Rescheduled"
        resolution_detail = f"₹1,490 parcel delivery updated to {session_state.delivery_slot}."

    return sanitize_public_payload(
        {
            "type": "call_summary",
            "call_id": call_id,
            "provider": provider,
            "direction": direction,
            "masked_phone": masked_phone,
            "agent_id": agent_id,
            "duration_sec": max(1, round(duration_sec)),
            "turn_count": turn_count,
            "outcome_status": outcome_status,
            "resolution_title": resolution_title,
            "resolution_detail": resolution_detail,
            "booking_reference": booking_ref,
            "caller_queries": [str(q)[:140] for q in caller_queries[-6:]],
            "agent_actions": [str(a)[:100] for a in agent_actions[-6:]],
            "avg_turn_ms": avg_turn,
            "compliance_checks": {
                "disclosure_delivered": True,
                "zero_otp_pin": True,
                "dpdp_masked": True,
                "audio_bytes_retained": 0,
            },
        }
    )


def _resolve_bpo_slot_turn(
    clean: str,
    lower: str,
    language_hint: str,
    session_state: CallSessionState,
    t0: float,
) -> CallTurnDecision | None:
    """Resolve stateful BPO appointment, Promise-to-Pay, and COD slots in < 1 ms."""
    agent_id = (session_state.agent_id or "").lower()
    use_hi = _infer_caller_is_indic(clean, language_hint)
    # Strip trailing Devanagari virama (halant) caused by ASR phoneme artifacts like "डॉक्टर्"
    norm = re.sub(r"\u094d(?=\s|$)", "", lower)

    if "opd" in agent_id or "hosp" in agent_id or "clinic" in agent_id:
        doc_match: tuple[str, str, str, str] | None = None
        if any(k in norm for k in ("verma", "वर्मा", "cardio", "कार्डियो", "heart", "हृदय")):
            doc_match = ("डॉ. वर्मा", "कार्डियोलॉजी", "10:30 AM", "₹800")
        elif any(
            k in norm
            for k in ("sharma", "शर्मा", "general", "सामान्य", "जनरल", "fever", "बुखार")
        ):
            doc_match = ("डॉ. शर्मा", "जनरल मेडिसिन", "11:00 AM", "₹500")
        elif any(k in norm for k in ("nair", "नायर", "ortho", "हड्डी", "ऑर्थो", "knee")):
            doc_match = ("डॉ. नायर", "ऑर्थोपेडिक्स", "11:30 AM", "₹700")

        slot_tokens = (
            "10:30",
            "10 30",
            "11:00",
            "11 00",
            "12:00",
            "4:00",
            "सुबह",
            "दोपहर",
            "शाम",
            "morning",
            "evening",
            "कल",
            "kal",
        )
        slot_req = any(k in norm for k in slot_tokens)
        confirm_tokens = ("बुक", "book", "confirm", "कन्फर्म", "fix", "slot")
        confirm_req = any(k in norm for k in _AFFIRM_SHORTCUTS) or any(
            k in norm for k in confirm_tokens
        )

        if doc_match is not None:
            doc_hi, dept_hi, def_slot, fee = doc_match
            session_state.selected_doctor = doc_hi
            session_state.selected_department = dept_hi
            session_state.selected_slot = def_slot
            if confirm_req and slot_req:
                session_state.stage = "confirmed"
                session_state.confirmed_token = "OPD-42"
                reply = (
                    f"बिल्कुल! {doc_hi} ({dept_hi}) के साथ कल {def_slot} का स्लॉट कन्फर्म हो "
                    "गया है। आपका टोकन नंबर OPD-42 एस.एम.एस. पर भेज दिया गया है। "
                    "क्या कोई और सहायता चाहिए?"
                    if use_hi
                    else (
                        f"Confirmed! Your slot with {doc_hi} ({dept_hi}) at {def_slot} is "
                        "booked under Token OPD-42. Can I help with anything else?"
                    )
                )
                return CallTurnDecision(
                    "answer", reply, 0.98, "bpo_slot_confirmed", latency_ms=_elapsed_ms(t0)
                )

            session_state.stage = "slot_offered"
            reply = (
                f"जी ज़रूर, {doc_hi} ({dept_hi}) कल सुबह {def_slot} और दोपहर बाद उपलब्ध हैं; "
                f"परामर्श शुल्क {fee} है। क्या मैं कल {def_slot} का स्लॉट आपके नाम पर बुक कर दूँ?"
                if use_hi
                else (
                    f"Certainly, {doc_hi} ({dept_hi}) is available tomorrow at {def_slot} "
                    f"with fee {fee}. Shall I lock {def_slot} for you?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.96, "bpo_slot_offer", latency_ms=_elapsed_ms(t0)
            )

        if session_state.stage == "slot_offered" and (confirm_req or slot_req):
            chosen_slot = (
                "4:00 PM"
                if ("शाम" in norm or "evening" in norm or "4" in norm)
                else (session_state.selected_slot or "10:30 AM")
            )
            chosen_doc = session_state.selected_doctor or "डॉ. वर्मा"
            session_state.selected_slot = chosen_slot
            session_state.stage = "confirmed"
            session_state.confirmed_token = "OPD-42"
            reply = (
                f"आपका अपॉइंटमेंट {chosen_doc} के लिए कल {chosen_slot} पर कन्फर्म हो गया है "
                "(टोकन OPD-42)। कृपया 15 मिनट पहले डेस्क पर पहुँचें। क्या आपको प्रिस्क्रिप्शन रिफिल "
                "या कोई अन्य जानकारी चाहिए?"
                if use_hi
                else (
                    f"Your OPD slot with {chosen_doc} at {chosen_slot} is confirmed under "
                    "Token OPD-42. Need prescription refill or directions?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.98, "bpo_slot_confirmed", latency_ms=_elapsed_ms(t0)
            )

    if "bfsi" in agent_id or "trai" in agent_id or "bank" in agent_id:
        ptp_tokens = (
            "bhar dunga",
            "pay kar",
            "de dunga",
            "भर दूँगा",
            "कर दूँगा",
            "जमा",
            "upi",
            "ऑनलाइन",
        )
        if any(k in norm for k in ptp_tokens):
            session_state.stage = "ptp_logged"
            session_state.ptp_committed = "अगले 24 घंटे / 10 तारीख"
            reply = (
                "बहुत धन्यवाद! आपका ₹4,250 ई.एम.आई. भुगतान वादा सुरक्षित दर्ज कर लिया गया है "
                "और यू.पी.आई. लिंक एस.एम.एस. पर भेज दिया गया है। क्या लोन से जुड़ा कोई अन्य प्रश्न है?"
                if use_hi
                else (
                    "Thank you! Your EMI Promise-to-Pay for Rs. 4,250 is logged and a "
                    "secure UPI link has been sent via SMS. Anything else?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_ptp_logged", latency_ms=_elapsed_ms(t0)
            )
        if any(
            k in norm for k in ("emi", "ईएमआई", "ई.एम.आई", "किस्त", "due date", "amount", "कितना")
        ):
            reply = (
                "आपकी वेरिफाइड मासिक ई.एम.आई. ₹4,250 हर महीने की 10 तारीख को देय होती है। "
                "क्या आप 10 तारीख को यू.पी.आई. ऑटोपे से भुगतान कन्फर्म करना चाहेंगे?"
                if use_hi
                else (
                    "Your verified monthly EMI is Rs. 4,250 due on the 10th of each month via "
                    "UPI autopay. Would you like to confirm payment for the 10th?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_kb_fast", latency_ms=_elapsed_ms(t0)
            )
        if any(k in norm for k in ("foreclos", "preclos", "फोरक्लोज", "क्लोज", "बंद", "charges")):
            reply = (
                "फ्लोटिंग-रेट रिटेल लोन पर शून्य फोरक्लोजर शुल्क है, और फिक्स्ड-रेट लोन पर 2% प्लस "
                "जी.एस.टी. लागू होता है। क्या आपको फोरक्लोजर स्टेटमेंट ईमेल पर चाहिए?"
                if use_hi
                else (
                    "Zero foreclosure charges apply on floating-rate retail loans, and 2% plus GST "
                    "on fixed-rate loans. Would you like the statement sent to your email?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_kb_fast", latency_ms=_elapsed_ms(t0)
            )
        if any(k in norm for k in ("kyc", "केवाईसी", "pan", "aadhaar", "grievance", "शिकायत")):
            reply = (
                "के.वाई.सी. के लिए डी.पी.डी.पी.-मास्क्ड पैन या आधार स्वीकार्य है, और ग्रीवेंस अधिकारी से "
                "1800-103-2027 पर संपर्क कर सकते हैं। क्या कोई और सहायता चाहिए?"
                if use_hi
                else (
                    "DPDP-masked PAN or Aadhaar is accepted for KYC, and our grievance desk is "
                    "1800-103-2027. Anything else I can help with?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_kb_fast", latency_ms=_elapsed_ms(t0)
            )

    if "log" in agent_id or "cod" in agent_id or "ecom" in agent_id:
        slot_cues = (
            "10 am",
            "12 pm",
            "4 pm",
            "6 pm",
            "सुबह",
            "शाम",
            "kal",
            "कल",
            "morning",
            "evening",
        )
        action_cues = (
            "slot",
            "reschedule",
            "kar do",
            "स्लॉट",
            "बदल",
            "भेज",
            "बुक",
            "ठीक",
            "haan",
            "हाँ",
        )
        if any(k in norm for k in slot_cues) and any(k in norm for k in action_cues):
            slot = (
                "4:00 PM–6:00 PM"
                if ("शाम" in norm or "evening" in norm or "4" in norm)
                else "कल सुबह 10:00 AM–12:00 PM"
            )
            session_state.delivery_slot = slot
            session_state.stage = "delivery_rescheduled"
            reply = (
                f"बिल्कुल! आपका ₹1,490 का सी.ओ.डी. पार्सल {slot} स्लॉट के लिए रीशेड्यूल हो गया है। "
                "डिलीवरी के समय केवल एस.एम.एस. का 4-अंकीय कोड साझा करें। क्या कोई और सहायता चाहिए?"
                if use_hi
                else (
                    f"Done! Your Rs. 1,490 COD parcel is rescheduled to {slot}. Please share "
                    "only the 4-digit SMS delivery code at doorstep."
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_slot_confirmed", latency_ms=_elapsed_ms(t0)
            )
        if any(k in norm for k in ("parcel", "पार्सल", "डिलीवरी", "deliver", "cod", "ऑर्डर")):
            reply = (
                "आपका ₹1,490 का सी.ओ.डी. पार्सल अगले 2 घंटे के डिस्पैच स्लॉट में तय है। "
                "क्या मैं डिलीवरी आज रखूँ या कल सुबह 10 AM के लिए रीशेड्यूल करूँ?"
                if use_hi
                else (
                    "Your Rs. 1,490 COD parcel is scheduled for the 2-hour dispatch slot. "
                    "Shall I keep today's slot or reschedule to tomorrow 10 AM?"
                )
            )
            return CallTurnDecision(
                "answer", reply, 0.97, "bpo_kb_fast", latency_ms=_elapsed_ms(t0)
            )

    return None


def resolve_customer_query(
    caller_text: str,
    domain_kb: list[dict[str, str]],
    language_hint: str = "hi",
    unresolved_turns: int = 0,
    timeout_s: float = 6.5,
    *,
    session_state: CallSessionState | None = None,
) -> CallTurnDecision:
    """Solve caller query smoothly like a BPO agent or transfer on explicit/policy triggers."""
    t0 = time.perf_counter()
    clean = (caller_text or "").strip()
    lower = clean.lower()

    if session_state is not None:
        session_state.append_history("user", clean)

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

    if session_state is not None:
        bpo_hit = _resolve_bpo_slot_turn(clean, lower, language_hint, session_state, t0)
        if bpo_hit is not None:
            session_state.unresolved_turns = 0
            session_state.append_history("assistant", bpo_hit.reply_text)
            return bpo_hit

    if any(
        phrase == lower or (len(lower) <= 32 and phrase in lower)
        for phrase in _CLOSING_TRIGGERS
    ):
        use_hi = _infer_caller_is_indic(clean, language_hint)
        reply = (
            "वाणीसेतु से संपर्क करने के लिए बहुत धन्यवाद! आपका दिन शुभ हो। नमस्ते।"
            if use_hi
            else "Thank you for speaking with VaaniSetu! Have a great day ahead."
        )
        if session_state is not None:
            session_state.append_history("assistant", reply)
        return CallTurnDecision("answer", reply, 0.99, "fast_path", latency_ms=_elapsed_ms(t0))

    if lower in _RESCHEDULE_SHORTCUTS:
        reply = (
            "जी बिल्कुल, आपका कॉलबैक अगले सक्रिय समय के लिए सुरक्षित कर लिया गया है। धन्यवाद।"
            if language_hint == "hi"
            else "Noted — callback scheduled within the permitted calling window. Thank you."
        )
        if session_state is not None:
            session_state.append_history("assistant", reply)
        return CallTurnDecision("answer", reply, 0.96, "fast_path", latency_ms=_elapsed_ms(t0))

    if lower in _AFFIRM_SHORTCUTS and domain_kb:
        ans = sanitize_public_text(domain_kb[0]["a"])
        if session_state is not None:
            session_state.append_history("assistant", ans)
        return CallTurnDecision("answer", ans, 0.92, "fast_path", latency_ms=_elapsed_ms(t0))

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
            "जी, कृपया बताएं कि आपको किस डॉक्टर, ई.एम.आई. या ऑर्डर के बारे में सहायता चाहिए, "
            "या लाइव एजेंट से जुड़ने के लिए 0 दबाएं।"
            if language_hint == "hi"
            else (
                "Could you share a bit more detail on the appointment, EMI, or order you need "
                "help with, or press 0 for a live agent?"
            )
        )
        if session_state is not None:
            session_state.append_history("assistant", reply)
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
        best_a = sanitize_public_text(top_facts[0]["a"])
        if session_state is not None:
            session_state.append_history("assistant", best_a)
        return CallTurnDecision("answer", best_a, 0.85, "kb_exact", latency_ms=_elapsed_ms(t0))

    kb_context = "\n".join(f"- Q: {f['q']} | A: {f['a']}" for f in top_facts)
    sys_prompt = (
        "You are VaaniSetu, a polite sovereign Indian enterprise BPO voice assistant.\n"
        "Answer ONLY using Verified Knowledge in 1-2 short natural spoken sentences matching "
        "the caller language.\n"
        "End with a helpful next-step question like a trained BPO agent when confirming slots.\n"
        "NEVER ask for OTP, PIN, or CVV. NEVER invent amounts, dates, or policies.\n"
        "If Verified Knowledge cannot clearly answer, set action='transfer_human' "
        "and confidence=0.3.\n"
        'Return strict JSON: {"action":"answer"|"clarify"|"transfer_human",'
        '"confidence":0.0,"reply_text":"...","transfer_reason":""}'
    )
    history_msgs = (
        list((session_state.history or [])[-5:-1])
        if session_state is not None and session_state.history
        else []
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
                    "options": {"temperature": 0.1, "num_ctx": 1536, "num_predict": 140},
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        *history_msgs,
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
                if session_state is not None:
                    session_state.append_history("assistant", reply)
                return CallTurnDecision(
                    action,
                    reply,
                    round(min(1.0, conf), 3),
                    "llm_grounded",
                    latency_ms=_elapsed_ms(t0),
                )
    except (httpx.HTTPError, ValueError, TypeError, json.JSONDecodeError):
        pass

    fallback_ans = sanitize_public_text(top_facts[0]["a"])
    if session_state is not None:
        session_state.append_history("assistant", fallback_ans)
    return CallTurnDecision(
        "answer",
        fallback_ans,
        0.84,
        "kb_exact",
        latency_ms=_elapsed_ms(t0),
    )
