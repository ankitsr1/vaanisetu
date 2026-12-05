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

_PHONETIC_VARIANT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Kanpur", ("knpo", "knpoor", "kanpoor", "kanpor", "kanpu", "kanpr", "kanpur")),
    ("Chennai", ("chenai", "chennay", "chinai", "chennai")),
    ("Bengaluru", ("banglore", "bangaluru", "bengalooru", "bengaluru")),
    ("Hyderabad", ("hydrabad", "haidarabad", "hyderabad")),
    ("Lucknow", ("luckno", "lakhnow", "lucknow")),
    ("Kolkata", ("kolkatta", "calcuta", "kolkata")),
    ("Madurai", ("madrai", "madura", "madurai")),
    ("Varanasi", ("varansi", "benaras", "varanasi")),
    ("Mumbai", ("mumbay", "mumbai")),
    ("Aadhaar", ("adhar", "adhaar", "aadhar", "aadhaar")),
    ("GSTIN", ("gstin",)),
    ("IRCTC", ("irctc",)),
    ("UPI", ("upi",)),
    ("PNR", ("pnr",)),
    ("OPD", ("opd",)),
    ("KYC", ("kyc",)),
    ("EMI", ("emi",)),
)
_PHONETIC_MAP: dict[str, str] = {
    variant: canonical
    for canonical, variants in _PHONETIC_VARIANT_GROUPS
    for variant in variants
}
_PHONETIC_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:" + "|".join(sorted(_PHONETIC_MAP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_LATIN_TOKEN_RE: re.Pattern[str] = re.compile(r"[A-Za-z]{3,}")


def normalize_indian_asr_text(
    text: str,
    detected_lang: str = "en",
    domain: str = "general",
) -> str:
    """Fix common Indian city & domain phonetic ASR slips in a single O(L) pass."""
    _ = domain
    cleaned = text.strip()
    if not cleaned:
        return ""
    if detected_lang.strip().lower() != "en" and not _LATIN_TOKEN_RE.search(cleaned):
        return cleaned
    return _PHONETIC_PATTERN.sub(lambda m: _PHONETIC_MAP[m.group(0).lower()], cleaned)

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

def _compile_glossary_matcher(
    glossary: dict[str, str],
) -> tuple[re.Pattern[str], dict[str, str]]:
    """Precompile a single-pass O(L) alternation regex for canonical Indian domain terms."""
    lower_lookup = {k.lower(): v for k, v in glossary.items()}
    ordered_keys = sorted(lower_lookup, key=len, reverse=True)
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(k) for k in ordered_keys) + r")\b",
        flags=re.IGNORECASE,
    )
    return pattern, lower_lookup


_DOMAIN_GLOSSARY_MATCHERS: dict[str, tuple[re.Pattern[str], dict[str, str]]] = {
    dom: _compile_glossary_matcher(terms) for dom, terms in DOMAIN_GLOSSARIES.items()
}
_HI_POLITE_PRONOUN_MAP: dict[str, str] = {
    "तुम": "आप",
    "तुम्हारा": "आपका",
    "तुम्हें": "आपको",
}
_HI_POLITE_PRONOUN_RE: re.Pattern[str] = re.compile(
    r"\b(?:तुम|तुम्हारा|तुम्हें)\b"
)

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


_INDIC_ROMAN_TRANS_TABLE = str.maketrans(_INDIC_ROMAN_CHAR_MAP)


def transliterate_indic_to_latin(text: str) -> str:
    """Deterministic C-speed O(N) zero-dependency Romanization for Indic scripts."""
    if not text:
        return ""
    return re.sub(r"\s{2,}", " ", text.translate(_INDIC_ROMAN_TRANS_TABLE)).strip()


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
        if cleaned == "formal":
            return SpeechTone.POLITE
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
        """Preserve canonical Indian terms before MT in a single O(N) precompiled regex pass."""
        parsed_domain = self.parse_domain(domain) if domain is not None else self.default_domain
        matcher = _DOMAIN_GLOSSARY_MATCHERS.get(
            parsed_domain.value, _DOMAIN_GLOSSARY_MATCHERS["general"]
        )
        pattern, lookup = matcher
        return pattern.sub(lambda m: lookup[m.group(0).lower()], text)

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
                cleaned = _HI_POLITE_PRONOUN_RE.sub(
                    lambda m: _HI_POLITE_PRONOUN_MAP[m.group(0)], cleaned
                )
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
