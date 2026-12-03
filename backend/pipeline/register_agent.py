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
