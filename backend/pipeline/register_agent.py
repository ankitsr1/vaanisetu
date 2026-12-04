"""Optional lightweight Tone & Register adapter + Indian domain glossary normalizer."""

from __future__ import annotations

import re
from enum import StrEnum

INDIAN_DOMAIN_GLOSSARY: dict[str, str] = {
    "upi": "UPI",
    "qr": "QR",
    "pin code": "PIN code",
    "opd": "OPD",
    "icu": "ICU",
    "pnr": "PNR",
    "atm": "ATM",
    "sim": "SIM",
    "gst": "GST",
    "otp": "OTP",
}

_INDIAN_PHONETIC_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:knpo|knpoor|kanpoor|kanpor|kanpu|kanpr|kanpur)\b", re.IGNORECASE), "Kanpur"),
    (re.compile(r"\b(?:chenai|chennay|chinai|chennai)\b", re.IGNORECASE), "Chennai"),
    (re.compile(r"\b(?:banglore|bangaluru|bengalooru|bengaluru)\b", re.IGNORECASE), "Bengaluru"),
    (re.compile(r"\b(?:hydrabad|haidarabad|hyderabad)\b", re.IGNORECASE), "Hyderabad"),
    (re.compile(r"\b(?:luckno|lakhnow|lucknow)\b", re.IGNORECASE), "Lucknow"),
    (re.compile(r"\b(?:kolkatta|calcuta|kolkata)\b", re.IGNORECASE), "Kolkata"),
    (re.compile(r"\b(?:madrai|madura|madurai)\b", re.IGNORECASE), "Madurai"),
    (re.compile(r"\b(?:varansi|benaras|varanasi)\b", re.IGNORECASE), "Varanasi"),
    (re.compile(r"\b(?:mumbay|mumbai)\b", re.IGNORECASE), "Mumbai"),
    (re.compile(r"\b(?:adhar|adhaar|aadhar|aadhaar)\b", re.IGNORECASE), "Aadhaar"),
    (re.compile(r"\b(?:gstin)\b", re.IGNORECASE), "GSTIN"),
    (re.compile(r"\b(?:irctc)\b", re.IGNORECASE), "IRCTC"),
    (re.compile(r"\b(?:upi)\b", re.IGNORECASE), "UPI"),
    (re.compile(r"\b(?:pnr)\b", re.IGNORECASE), "PNR"),
    (re.compile(r"\b(?:opd)\b", re.IGNORECASE), "OPD"),
    (re.compile(r"\b(?:kyc)\b", re.IGNORECASE), "KYC"),
    (re.compile(r"\b(?:emi)\b", re.IGNORECASE), "EMI"),
)


def normalize_indian_asr_text(
    text: str,
    detected_lang: str = "en",
    domain: str = "general",
) -> str:
    """Fix common Indian city & domain phonetic ASR slips cleanly in < 0.5 ms."""
    _ = domain
    cleaned = text.strip()
    if not cleaned:
        return ""
    if detected_lang.strip().lower() != "en" and not re.search(r"[A-Za-z]{3,}", cleaned):
        return cleaned
    out = cleaned
    for pattern, canonical in _INDIAN_PHONETIC_REPLACEMENTS:
        out = pattern.sub(canonical, out)
    return out

DOMAIN_GLOSSARIES: dict[str, dict[str, str]] = {
    "general": INDIAN_DOMAIN_GLOSSARY,
    "medical": {
        **INDIAN_DOMAIN_GLOSSARY,
        "bp": "BP",
        "ecg": "ECG",
        "cbc": "CBC",
        "mri": "MRI",
        "spo2": "SpO2",
        "ct scan": "CT scan",
        "er": "Emergency",
        "rx": "prescription",
    },
    "travel": {
        **INDIAN_DOMAIN_GLOSSARY,
        "irctc": "IRCTC",
        "eta": "ETA",
        "ac": "AC",
        "pf": "platform",
        "auto": "auto-rickshaw",
        "rickshaw": "auto-rickshaw",
    },
    "banking": {
        **INDIAN_DOMAIN_GLOSSARY,
        "kyc": "KYC",
        "ifsc": "IFSC",
        "neft": "NEFT",
        "imps": "IMPS",
        "rtgs": "RTGS",
        "aadhaar": "Aadhaar",
        "pan": "PAN",
        "emi": "EMI",
        "cvv": "CVV",
    },
}

_POLITE_ENDINGS_HI = ("है", "हैं", "था", "थी", "गा", "गी", "गे", "िए", "ें", "ो", "ओ", "ए")


class SpeechTone(StrEnum):
    """Supported conversational register levels."""

    NEUTRAL = "neutral"
    POLITE = "polite"
    CASUAL = "casual"


class SpeechDomain(StrEnum):
    """Supported Indian vertical glossary domains."""

    GENERAL = "general"
    MEDICAL = "medical"
    TRAVEL = "travel"
    BANKING = "banking"


class ASRMode(StrEnum):
    """5 speech output modes matching Indian enterprise ASR expectations."""

    TRANSCRIBE = "transcribe"
    TRANSLATE = "translate"
    VERBATIM = "verbatim"
    TRANSLIT = "translit"
    CODEMIX = "codemix"


_INDIC_ROMAN_CHAR_MAP: dict[str, str] = {
    # Devanagari core
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ए": "e", "ऐ": "ai",
    "ओ": "o", "औ": "au", "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "च": "ch", "छ": "chh",
    "ज": "j", "झ": "jh", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t",
    "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh",
    "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s",
    "ह": "h", "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ं": "n", "ँ": "n", "ः": "h", "्": "", "।": ".", "॥": ".",
    # Tamil core
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo", "எ": "e", "ஏ": "ae",
    "ஐ": "ai", "ஒ": "o", "ஓ": "oo", "க": "k", "ச": "s", "ஜ": "j", "ட": "t", "ண": "n",
    "த": "th", "ந": "n", "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v",
    "ழ": "zh", "ள": "l", "ற": "r", "ன": "n", "ா": "a", "ி": "i", "ீ": "ee", "ு": "u",
    "ூ": "oo", "ெ": "e", "ே": "ae", "ை": "ai", "ொ": "o", "ோ": "oo", "்": "",
    # Telugu / Kannada / Bengali / Gujarati / Gurmukhi / Malayalam common vowels & consonants
    "అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "ee", "క": "k", "గ": "g", "చ": "ch", "త": "t",
    "ద": "d", "న": "n", "ప": "p", "మ": "m", "య": "y", "ర": "r", "ల": "l", "వ": "v",
    "స": "s", "హ": "h", "ా": "a", "ి": "i", "ీ": "ee", "ు": "u", "ూ": "oo", "ె": "e",
    "ో": "o", "్": "", "অ": "o", "আ": "aa", "ই": "i", "ক": "k", "খ": "kh", "গ": "g",
    "চ": "ch", "ত": "t", "দ": "d", "ন": "n", "প": "p", "ব": "b", "ম": "m", "র": "r",
    "ল": "l", "স": "s", "হ": "h", "া": "a", "ি": "i", "ী": "ee", "ু": "u", "ে": "e",
    "ো": "o", "্": "",
}


def transliterate_indic_to_latin(text: str) -> str:
    """Deterministic zero-dependency Romanization for Indic scripts."""
    if not text:
        return ""
    out: list[str] = []
    for ch in text:
        if ch in _INDIC_ROMAN_CHAR_MAP:
            out.append(_INDIC_ROMAN_CHAR_MAP[ch])
        else:
            out.append(ch)
    cleaned = "".join(out)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


class RegisterToneAdapter:
    """Fast, optional register & domain glossary normalizer for real-time S2S turns.

    Runs strictly in < 1 ms in pure Python so default deterministic latency stays untouched.
    """

    def __init__(self, *, default_tone: str = "neutral", default_domain: str = "general") -> None:
        self.default_tone = self.parse_tone(default_tone)
        self.default_domain = self.parse_domain(default_domain)

    @staticmethod
    def parse_tone(raw_tone: str | None) -> SpeechTone:
        cleaned = (raw_tone or "neutral").strip().lower()
        if cleaned == "natural":
            return SpeechTone.NEUTRAL
        for member in SpeechTone:
            if member.value == cleaned:
                return member
        raise ValueError(
            f"Unsupported tone {raw_tone!r}; expected neutral (or natural), polite, or casual"
        )

    @staticmethod
    def parse_domain(raw_domain: str | None) -> SpeechDomain:
        cleaned = (raw_domain or "general").strip().lower()
        for member in SpeechDomain:
            if member.value == cleaned:
                return member
        raise ValueError(
            f"Unsupported domain {raw_domain!r}; expected general, medical, travel, or banking"
        )

    @staticmethod
    def parse_asr_mode(raw_mode: str | None) -> ASRMode:
        cleaned = (raw_mode or ASRMode.TRANSCRIBE.value).strip().lower()
        for member in ASRMode:
            if member.value == cleaned:
                return member
        raise ValueError(
            f"Unsupported asr_mode {raw_mode!r}; expected transcribe, translate, "
            "verbatim, translit, or codemix"
        )

    def apply_asr_mode(
        self, text: str, *, mode: str | ASRMode, domain: str | None = None
    ) -> str:
        """Shape ASR transcript per requested output mode without blocking real-time turns."""
        parsed = self.parse_asr_mode(mode.value if isinstance(mode, ASRMode) else mode)
        cleaned = text.strip()
        if not cleaned or parsed in {ASRMode.TRANSCRIBE, ASRMode.TRANSLATE}:
            return cleaned
        if parsed == ASRMode.VERBATIM:
            return re.sub(r"\s+", " ", text.strip())
        if parsed == ASRMode.TRANSLIT:
            return transliterate_indic_to_latin(cleaned)
        # codemix -> keep English/Indian tech/BFSI/medical abbreviations crisp
        return self.normalize_glossary(cleaned, domain=domain)

    def normalize_glossary(self, text: str, *, domain: str | None = None) -> str:
        """Preserve canonical Indian digital/medical/travel/banking terms before MT."""
        parsed_domain = self.parse_domain(domain) if domain is not None else self.default_domain
        glossary = DOMAIN_GLOSSARIES.get(parsed_domain.value, INDIAN_DOMAIN_GLOSSARY)
        out = text
        for lower_term, canonical in glossary.items():
            pattern = re.compile(rf"\b{re.escape(lower_term)}\b", flags=re.IGNORECASE)
            out = pattern.sub(canonical, out)
        return out

    def prepare_for_mt(
        self,
        text: str,
        *,
        tone: str | None = None,
        domain: str | None = None,
    ) -> str:
        """Normalize domain terms when an explicit register or domain mode is active."""
        parsed = self.parse_tone(tone) if tone is not None else self.default_tone
        parsed_domain = self.parse_domain(domain) if domain is not None else self.default_domain
        if parsed == SpeechTone.NEUTRAL and parsed_domain == SpeechDomain.GENERAL:
            return text
        return self.normalize_glossary(text, domain=parsed_domain.value)

    def post_process_mt(
        self, translated_text: str, *, tgt_lang: str, tone: str | None = None
    ) -> str:
        """Apply safe script-accurate polite/casual register refinement when requested."""
        parsed = self.parse_tone(tone) if tone is not None else self.default_tone
        cleaned = translated_text.strip()
        if not cleaned or parsed == SpeechTone.NEUTRAL:
            return cleaned

        lang = tgt_lang.strip().lower()
        if parsed == SpeechTone.POLITE:
            if lang == "hi":
                cleaned = re.sub(r"\bतुम\b", "आप", cleaned)
                cleaned = re.sub(r"\bतुम्हारा\b", "आपका", cleaned)
                cleaned = re.sub(r"\bतुम्हें\b", "आपको", cleaned)
                if not cleaned.endswith(("जी।", "जी", "।")) and cleaned.endswith(
                    _POLITE_ENDINGS_HI
                ):
                    cleaned = f"{cleaned}।"
            elif lang == "en" and not cleaned.lower().startswith(("please ", "kindly ")):
                if cleaned.endswith("?"):
                    cleaned = f"Could you please {cleaned[0].lower()}{cleaned[1:]}"
            elif lang == "ta" and not ("दय" in cleaned or "தயவுசெய்து" in cleaned):
                if cleaned.endswith("?"):
                    cleaned = f"தயவுசெய்து {cleaned}"
            elif lang == "te" and "దయచేసి" not in cleaned:
                if cleaned.endswith("?"):
                    cleaned = f"దయచేసి {cleaned}"
        return cleaned
