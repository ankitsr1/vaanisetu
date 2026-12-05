"""Indian hometown, PIN code, and 22+1 language resolver for VaaniSetu S2S.

Users only pick their hometown, PIN code, or preferred output language — never
an input language.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "hometown_to_lang_india.json"
)


@dataclass(frozen=True)
class LanguageInfo:
    """Metadata and default Bodhan Indic-Speak voices for one supported language."""

    code: str
    name: str
    native_name: str
    indicvoices_config: str
    flores_code: str
    script: str
    rtl: bool
    tier: str
    female_voice: str
    male_voice: str

    def pick_voice(self, gender: str = "female") -> str:
        """Select verified male or female voice name for this language."""
        return self.male_voice if gender.strip().lower() == "male" else self.female_voice

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return {
            "code": self.code,
            "name": self.name,
            "native_name": self.native_name,
            "indicvoices_config": self.indicvoices_config,
            "flores_code": self.flores_code,
            "script": self.script,
            "rtl": self.rtl,
            "tier": self.tier,
            "voices": {"female": self.female_voice, "male": self.male_voice},
        }


@dataclass(frozen=True)
class HometownEntry:
    """City/district/state mapping row from hometown dataset."""

    city: str
    district: str
    state: str
    pin_prefixes: tuple[str, ...]
    lang: str
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return {
            "city": self.city,
            "district": self.district,
            "state": self.state,
            "pin_prefixes": list(self.pin_prefixes),
            "lang": self.lang,
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True)
class HometownMatch:
    """Resolved output language paired with optional matched hometown metadata."""

    language: LanguageInfo
    matched_by: str
    score: float
    hometown: HometownEntry | None = None
    pin_prefix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize resolution outcome for REST/WebSocket payloads."""
        return {
            "language": self.language.to_dict(),
            "matched_by": self.matched_by,
            "score": round(self.score, 4),
            "hometown": self.hometown.to_dict() if self.hometown else None,
            "pin_prefix": self.pin_prefix,
        }


_PIN_RE = re.compile(r"^\d{2,6}$")
_LOCALE_TAG_RE = re.compile(r"^([a-z]{2,3})[-_][a-z0-9]{2,8}(?:[-_][a-z0-9]{2,8})*$")


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


class HometownResolver:
    """Searchable Indian hometown, PIN, and 22-language + English resolver."""

    def __init__(self, dataset_path: Path | None = None) -> None:
        path = dataset_path or DEFAULT_DATASET_PATH
        raw = json.loads(path.read_text(encoding="utf-8"))

        self._languages: dict[str, LanguageInfo] = {}
        self._lang_lookup: dict[str, LanguageInfo] = {}
        for row in raw["languages"]:
            info = LanguageInfo(
                code=row["code"],
                name=row["name"],
                native_name=row["native_name"],
                indicvoices_config=row["indicvoices_config"],
                flores_code=row["flores_code"],
                script=row["script"],
                rtl=bool(row["rtl"]),
                tier=row["tier"],
                female_voice=row["voices"]["female"],
                male_voice=row["voices"]["male"],
            )
            self._languages[info.code.lower()] = info
            for key in (
                info.code,
                info.name,
                info.native_name,
                info.indicvoices_config,
                info.flores_code,
            ):
                self._lang_lookup[_norm(key)] = info

        # Common English/ISO aliases for seamless matching.
        self._lang_lookup["english"] = self._languages["en"]
        self._lang_lookup["gom"] = self._languages["kok"]

        self._pin2: dict[str, str] = {
            str(k): str(v) for k, v in raw.get("pin_prefixes", {}).items()
        }
        self._pin3: dict[str, str] = {
            str(k): str(v) for k, v in raw.get("pin3_overrides", {}).items()
        }
        self._hometowns: tuple[HometownEntry, ...] = tuple(
            HometownEntry(
                city=item["city"],
                district=item["district"],
                state=item["state"],
                pin_prefixes=tuple(str(p) for p in item.get("pin_prefixes", [])),
                lang=item["lang"],
                aliases=tuple(item.get("aliases", [])),
            )
            for item in raw["hometowns"]
        )
        # Pre-built O(1) lookup tables so exact PIN, city, alias, and language queries never scan.
        self._pin3_entries: dict[tuple[str, str], HometownEntry] = {}
        self._pin2_entries: dict[str, HometownEntry] = {}
        self._exact_hometown_index: dict[str, HometownEntry] = {}
        for entry in self._hometowns:
            for pfx in entry.pin_prefixes:
                self._pin3_entries.setdefault((pfx, entry.lang), entry)
                if len(pfx) >= 2:
                    self._pin2_entries.setdefault(pfx[:2], entry)
            for weight, label in (
                (1.0, entry.city),
                *[(0.97, alias) for alias in entry.aliases],
                (0.92, entry.district),
                (0.90, entry.state),
            ):
                _ = weight
                nk = _norm(label)
                if nk:
                    self._exact_hometown_index.setdefault(nk, entry)

    def list_languages(self) -> list[LanguageInfo]:
        """Return all 23 supported languages ordered consistently."""
        return list(self._languages.values())

    def _lookup_lang_tag(self, raw_norm: str) -> LanguageInfo | None:
        direct = self._lang_lookup.get(raw_norm)
        if direct is not None:
            return direct
        m = _LOCALE_TAG_RE.match(raw_norm)
        if m:
            return self._lang_lookup.get(m.group(1))
        return None

    def get_language(self, code_or_name: str) -> LanguageInfo:
        """Resolve an explicit ISO code, name, BCP-47 locale, or FLORES tag in O(1)."""
        info = self._lookup_lang_tag(_norm(code_or_name))
        if info is None:
            supported = ", ".join(sorted(self._languages))
            raise ValueError(f"Unsupported language {code_or_name!r}. Supported: {supported}")
        return info

    def resolve_pin(self, pin_query: str) -> HometownMatch:
        """Resolve a 2-digit, 3-digit, or 6-digit Indian PIN code in O(1)."""
        digits = pin_query.strip()
        if not _PIN_RE.match(digits):
            raise ValueError(f"Invalid Indian PIN query {pin_query!r}")

        lang_code: str | None = None
        prefix_used: str | None = None
        if len(digits) >= 3 and digits[:3] in self._pin3:
            prefix_used = digits[:3]
            lang_code = self._pin3[prefix_used]
        elif digits[:2] in self._pin2:
            prefix_used = digits[:2]
            lang_code = self._pin2[prefix_used]

        if lang_code is None:
            raise ValueError(f"No Indian region language mapped for PIN {pin_query!r}")

        matched_entry = self._pin3_entries.get((digits[:3], lang_code))
        if matched_entry is None and prefix_used is not None:
            matched_entry = self._pin2_entries.get(prefix_used[:2])

        return HometownMatch(
            language=self._languages[lang_code],
            matched_by="pin",
            score=1.0,
            hometown=matched_entry,
            pin_prefix=prefix_used,
        )

    def search(self, query: str, limit: int = 10) -> list[HometownMatch]:
        """Return ranked hometown, PIN, and language matches for autocomplete UX."""
        cleaned = _norm(query)
        if not cleaned:
            return [
                HometownMatch(
                    language=self._languages[h.lang],
                    matched_by="hometown",
                    score=1.0,
                    hometown=h,
                )
                for h in self._hometowns[:limit]
            ]

        if _PIN_RE.match(cleaned):
            try:
                return [self.resolve_pin(cleaned)]
            except ValueError:
                return []

        results: list[HometownMatch] = []
        seen: set[tuple[str, str]] = set()

        # Check direct language name/code/locale match first.
        direct_lang = self._lookup_lang_tag(cleaned)
        if direct_lang is not None:
            results.append(
                HometownMatch(language=direct_lang, matched_by="language", score=1.0)
            )
            seen.add(("lang", direct_lang.code))

        # Score hometown entries by city, alias, district, and state.
        scored: list[tuple[float, str, HometownEntry]] = []
        for entry in self._hometowns:
            candidates = [entry.city, entry.district, entry.state, *entry.aliases]
            best_score = 0.0
            mode = "fuzzy"
            for idx, label in enumerate(candidates):
                nl = _norm(label)
                if nl == cleaned:
                    weight = 1.0 if idx == 0 else (0.97 if idx >= 3 else 0.92)
                    best_score = max(best_score, weight)
                    mode = "exact"
                elif nl.startswith(cleaned):
                    weight = 0.90 if idx == 0 else 0.85
                    best_score = max(best_score, weight)
                    if mode == "fuzzy":
                        mode = "prefix"
                elif cleaned in nl:
                    best_score = max(best_score, 0.78 if idx <= 1 else 0.70)
                    if mode == "fuzzy":
                        mode = "substring"
                else:
                    ratio = difflib.SequenceMatcher(None, cleaned, nl).ratio()
                    if ratio >= 0.62:
                        best_score = max(best_score, ratio * 0.75)

            if best_score > 0.0:
                scored.append((best_score, mode, entry))

        scored.sort(key=lambda item: (-item[0], item[2].city))
        for score, mode, entry in scored:
            key = (entry.city, entry.lang)
            if key in seen:
                continue
            seen.add(key)
            results.append(
                HometownMatch(
                    language=self._languages[entry.lang],
                    matched_by=mode,
                    score=score,
                    hometown=entry,
                    pin_prefix=entry.pin_prefixes[0] if entry.pin_prefixes else None,
                )
            )
            if len(results) >= limit:
                break

        return results[:limit]

    def resolve(self, query: str) -> HometownMatch:
        """Resolve an Indian hometown, city, state, PIN, or language in O(1) exact time."""
        cleaned = _norm(query)
        if not cleaned:
            raise ValueError("Hometown or target language query cannot be empty")
        if _PIN_RE.match(cleaned):
            return self.resolve_pin(cleaned)

        exact_lang = self._lookup_lang_tag(cleaned)
        if exact_lang is not None:
            return HometownMatch(language=exact_lang, matched_by="language", score=1.0)

        exact_entry = self._exact_hometown_index.get(cleaned)
        if exact_entry is not None:
            return HometownMatch(
                language=self._languages[exact_entry.lang],
                matched_by="exact",
                score=1.0,
                hometown=exact_entry,
                pin_prefix=exact_entry.pin_prefixes[0] if exact_entry.pin_prefixes else None,
            )

        matches = self.search(query, limit=5)
        if not matches:
            raise ValueError(f"Could not resolve Indian hometown or language: {query!r}")
        best = matches[0]
        if best.score < 0.50:
            raise ValueError(f"Low-confidence match ({best.score:.2f}) for query: {query!r}")
        return best
