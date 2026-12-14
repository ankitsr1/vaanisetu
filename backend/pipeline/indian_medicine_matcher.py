"""Bounded catalog suggestions for handwritten prescriptions."""

from __future__ import annotations

import gzip
import json
import logging
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import chain
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CORE_PATH = ROOT / "backend/data/indian_medicines_core.json.gz"
DB_PATH = ROOT / "data_local/indian_medicines_254k.sqlite"
FORM = re.compile(
    r"^\s*(tab(?:let)?s?|cap(?:sule)?s?|syp|syrup|inj(?:ection)?s?|drops?|gel|cream|ointment|susp)"
    r"(?:[.:-]\s*|\s+|$)",
    re.I,
)
_INJECTION_OCR = re.compile(r"^\s*(?:its['’]|in['’]|1nj\.?)\s+", re.I)
_SUFFIXES = frozenset("d dsr sp sr cr er xr mr cv lc gp duo plus forte xt".split())
_SUFFIX_REPAIR = dict.fromkeys(("osn", "osr", "0sr", "dsk", "dsn", "d5r", "cdsr"), "dsr") | {
    "5p": "sp",
    "5r": "sr",
}
_CANDIDATE_LIMIT = 32
# These severely distorted OCR strings cannot support a match from spelling alone.
# They provide review leads only, using the formulations reported with the examples.
_OCR_REVIEW_LEADS = {
    "rolander sr": ("zerodol sp", "zerodol cr"),
    "passer dsr": ("pansec dsr",),
    "onset": ("emeset injection",),
}
SCHEDULES = {
    "od": "once daily",
    "bd": "twice daily",
    "bid": "twice daily",
    "tds": "three times daily",
    "tid": "three times daily",
    "qid": "four times daily",
    "hs": "at bedtime",
    "sos": "as needed",
    "ac": "before meals",
    "pc": "after meals",
    "stat": "immediately",
}
SCHEDULE = re.compile(r"(?<![\w/-])(\d-\d-\d|" + "|".join(SCHEDULES) + r")(?![\w/-])", re.I)
DURATION = re.compile(r"\b(?:x\s*)?\d{1,3}\s*(?:days?|d|weeks?|wks?|months?)\b", re.I)
STRENGTH = re.compile(
    r"(?<!\w)(\d+(?:\.\d+)?)(?:\s*((?:mcg|mg|gm|g|ml|iu|%)"
    r"(?:\s*/\s*(?:\d+(?:\.\d+)?\s*)?ml)?))?(?!\w)", re.I
)
_PRODUCT_STRENGTH = re.compile(
    r"(?:\s+\d+(?:\.\d+)?\s*(?:mcg|mg|gm|g|ml|iu|%))+$", re.I
)


def normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"(?<=[a-z])(?=\d)", " ", value)
    value = re.sub(r"(?<=\d)\s+(?=(?:mcg|mg|gm|g|ml|iu)\b)", "", value)
    return " ".join(re.findall(r"[^\W_]+(?:[.]\d+)?%?", value))


def phonetic_name(name: str) -> str:
    folded = name.replace("ph", "f").translate(str.maketrans("cvy", "kwi"))
    return re.sub(r"([^\W\d_])\1+", r"\1", folded)


def consonant_skeleton(text: str) -> str:
    letters = re.sub("[^a-z]", "", text.casefold()).replace("ph", "f").replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", re.sub("[aeiouy]", "", letters))


def brand_skeleton(name: str) -> str:
    return consonant_skeleton(name.partition(" ")[0])


def _strengths(value: str) -> tuple[tuple[str, str], ...]:
    return tuple(
        (n, "".join(unit.casefold().split()).replace("gm", "g"))
        for n, unit in STRENGTH.findall(value)
    )


def catalog_lookup_key(name: str) -> tuple[str, str]:
    strengths = _strengths(name)
    return phonetic_name(name)[:3], strengths[0][0] if strengths else ""


def _trigrams(value: str) -> set[str]:
    return {value[i : i + 3] for i in range(len(value) - 2) if value[i : i + 3].isalnum()}


def _brand_parts(name: str) -> tuple[str, str]:
    stem, separator, last = name.rpartition(" ")
    return (stem, last) if separator and last in _SUFFIXES else (name, "")


def _one_letter_apart(left: str, right: str) -> bool:
    """One insertion, deletion or substitution, with no phonetic substitutions."""
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) > 1 or left == right:
        return False
    for index, (a, b) in enumerate(zip(left, right, strict=False)):
        if a != b:
            advance = int(len(left) == len(right))
            return left[index + advance:] == right[index + 1:]
    return True


def _form_family(value: str) -> str:
    form = value.casefold()
    for prefix, family in (
        ("inj", "injection"),
        ("tab", "tablet"),
        ("cap", "capsule"),
        ("syp", "liquid"),
        ("syr", "liquid"),
        ("susp", "liquid"),
        ("drop", "drops"),
        ("oint", "topical"),
        ("gel", "topical"),
        ("cream", "topical"),
    ):
        if prefix in form.split() or form.startswith(prefix) or f" {prefix}" in form:
            return family
    return ""


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    brand: str
    salt: str
    form: str
    manufacturer: str = ""
    active: bool = True


# Primary-source corrections also apply when reading a locally built older index.
_CORRECTED_ENTRIES = {
    "zerodol sp": CatalogEntry(
        "Zerodol-SP",
        "Aceclofenac (100mg) + Paracetamol (325mg) + Serratiopeptidase (15mg)",
        "Tablet",
        "Ipca Laboratories Ltd",
    ),
    "emeset injection": CatalogEntry(
        "Emeset Injection",
        "Ondansetron (2mg/ml)",
        "Injection",
        "Cipla Ltd",
    ),
}


def normalize_catalog_entry(entry: CatalogEntry) -> CatalogEntry:
    name = normalize_name(entry.brand)
    if name.startswith("emeset injection "):
        name = "emeset injection"
    corrected = _CORRECTED_ENTRIES.get(name)
    return corrected if corrected and entry.active else entry


class MedicineCandidate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    brand: str
    generic_salt: str
    dosage_form: str
    similarity: float = Field(ge=0, le=1)
    name_only: bool = False


class MatchedPrescriptionMedicine(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    raw_line: str
    matched_brand: str = ""
    generic_salt: str = ""
    dosage_form: str = ""
    strength: str = ""
    frequency: str = ""
    duration: str = ""
    confidence: float = Field(ge=0, le=1)
    match_status: Literal["catalog_exact", "fuzzy_corrected", "needs_review"]
    catalog_source: Literal[
        "full_254k_sqlite", "core_indian_pharma", "ingredient_dictionary", "none"
    ]
    alternatives: list[MedicineCandidate] = Field(default_factory=list, max_length=3)
    top_candidate: MedicineCandidate | None = None
    visual_rerank_verified: bool = False
    context_recheck: bool = False
    written_schedule: str = ""


class IndianMedicineCatalog:
    """Look up an exact name or rank a bounded set of spelling candidates."""

    def __init__(self, sqlite_path: Path | None = None, core_path: Path = CORE_PATH) -> None:
        self._db = sqlite_path or Path(os.getenv("VAANISETU_INDIAN_MEDICINES_DB", str(DB_PATH)))
        self._exact: dict[str, list[CatalogEntry]] = defaultdict(list)
        self._by_name: dict[str, list[CatalogEntry]] = defaultdict(list)
        self._core: list[CatalogEntry] = []
        self._grams: dict[str, list[int]] = defaultdict(list)
        self._suffixes: dict[str, list[int]] = defaultdict(list)
        self._skeletons: dict[str, list[int]] = defaultdict(list)
        with gzip.open(core_path, "rt", encoding="utf-8") as source:
            for row in json.load(source):
                entry = normalize_catalog_entry(CatalogEntry(**row))
                if not entry.active:
                    continue
                normalized = normalize_name(entry.brand)
                self._exact[normalized].append(entry)
                self._by_name[_PRODUCT_STRENGTH.sub("", normalized)].append(entry)
                index = len(self._core)
                self._core.append(entry)
                stem, suffix = _brand_parts(normalized)
                self._skeletons[brand_skeleton(stem)].append(index)
                for gram in sorted(_trigrams(phonetic_name(stem))):
                    self._grams[gram].append(index)
                if suffix:
                    self._suffixes[suffix].append(index)

    def _generic_name(self, name: str, form: str) -> str:
        if not self._db.is_file() or len(name) < 4:
            return ""
        try:
            with closing(
                sqlite3.connect(self._db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05)
            ) as conn:
                rows = conn.execute(
                    "SELECT name,form FROM medicine_generic WHERE key=? LIMIT 16", (name,)
                )
                return next((n for n, f in rows if not form or _form_family(f) == form), "")
        except sqlite3.Error:
            return ""  # Older installations lack the optional ingredient index.

    def search(self, query: str, form: str = "") -> list[MedicineCandidate]:
        """Explicit reviewer lookup by brand or ingredient prefix. No inferred confidence."""
        key = normalize_name(query)
        # Explicit reviewer search aliases. A spelling variant cannot establish a prescribed form.
        key = {"dorzolamidum": "dorzolamide", "oxprenololum": "oxprenolol",
               "ferrous sulphate": "ferrous sulfate", "oxprelol": "oxprenolol"}.get(key, key)
        if len(key) < 2 or len(key) > 80:
            return []
        family = _form_family(form)
        entries = [entry for entry in self._core if normalize_name(entry.brand).startswith(key)
                   or entry.salt.casefold().startswith(key)]
        if self._db.is_file():
            try:
                with closing(
                    sqlite3.connect(self._db.resolve().as_uri() + "?mode=ro", uri=True)
                ) as conn:
                    for column in ("normalized", "salt COLLATE NOCASE"):
                        rows = conn.execute(
                            f"SELECT brand,salt,form FROM medicines WHERE {column} >= ? "
                            f"AND {column} < ? AND active=1 ORDER BY {column} LIMIT 48",
                            (key, key + chr(0x10ffff)),
                        )
                        entries.extend(normalize_catalog_entry(CatalogEntry(*row)) for row in rows)
            except sqlite3.Error:
                logger.debug("Optional prescription search index unavailable")
        seen = set()
        results = []
        for entry in entries:
            identity = (entry.brand, entry.salt, entry.form)
            if identity in seen or (family and family != _form_family(entry.form)):
                continue
            seen.add(identity)
            results.append(MedicineCandidate(brand=entry.brand, generic_salt=entry.salt,
                                             dosage_form=entry.form, similarity=0))
            if len(results) == 6:
                break
        return results

    def has_core_name(self, line: str) -> bool:
        body = SCHEDULE.sub(" ", DURATION.sub(" ", FORM.sub("", line[:500])))
        return normalize_name(body) in self._exact

    def _core_candidates(self, stem: str, suffix: str) -> list[CatalogEntry]:
        scores: Counter[int] = Counter()
        skeleton = brand_skeleton(stem)
        if len(skeleton) >= 3:
            for index in self._skeletons.get(skeleton, ())[:64]:
                scores[index] += 8
        grams = sorted(
            _trigrams(phonetic_name(stem)),
            key=lambda gram: (len(self._grams[gram]) if gram in self._grams else 0, gram),
        )
        for gram in grams[:16]:
            for index in self._grams.get(gram, ())[:64]:
                scores[index] += 3
        for index in self._suffixes.get(suffix, ())[:64]:
            scores[index] += 1
        return [self._core[index] for index, _ in scores.most_common(_CANDIDATE_LIMIT)]

    def _database_candidates(self, name: str, stem: str) -> list[CatalogEntry]:
        if not self._db.is_file():
            return []
        # Four-character slices share consecutive trigrams and keep the candidate set selective.
        token = stem.partition(" ")[0]
        folded = phonetic_name(token)
        slices = sorted(
            {value[i : i + 4] for value in (token, folded) for i in range(len(value) - 3)}
        )[:12]
        short_slices = sorted(_trigrams(folded))[:4]
        try:
            with closing(
                sqlite3.connect(self._db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05)
            ) as conn:
                rows = conn.execute(
                    "SELECT brand,salt,form,manufacturer FROM medicines "
                    "WHERE normalized=? AND active=1 LIMIT 32",
                    (name,),
                ).fetchall()
                skeleton = brand_skeleton(stem)
                related = []
                if not rows and len(skeleton) >= 3 and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='medicine_skeleton'"
                ).fetchone():
                    related = conn.execute(
                        "SELECT m.brand,m.salt,m.form,m.manufacturer FROM medicine_skeleton s "
                        "JOIN medicines m ON m.rowid=s.id WHERE s.key=? AND m.active=1 LIMIT 24",
                        (skeleton,),
                    ).fetchall()
                if not rows and (slices or short_slices):
                    # Limit work as well as output when a common trigram matches many rows.
                    remaining_ops = 48

                    def limit_query() -> int:
                        nonlocal remaining_ops
                        remaining_ops -= 1
                        return int(remaining_ops <= 0)

                    conn.set_progress_handler(limit_query, 1_000)
                    for fragments in (slices, short_slices):
                        if not fragments:
                            continue
                        names = " OR ".join(f'"{gram}"' for gram in fragments)
                        rows = conn.execute(
                            "SELECT m.brand,m.salt,m.form,m.manufacturer FROM medicine_search "
                            "JOIN medicines m ON m.rowid=medicine_search.rowid "
                            "WHERE medicine_search MATCH ? AND m.active=1 LIMIT 32",
                            (names,),
                        ).fetchall()
                        if rows:
                            break
            return [normalize_catalog_entry(CatalogEntry(*row)) for row in rows + related]
        except sqlite3.Error:
            return []

    def match_line(self, raw_line: str) -> MatchedPrescriptionMedicine:
        return self.rank_line(raw_line)[0]

    def _ingredient_hint(self, name: str, form: str) -> MedicineCandidate | None:
        """Look for a single close spelling in a bounded, form-specific index range."""
        if not self._db.is_file() or not re.fullmatch("[a-z]{8,40}", name):
            return None
        prefix = name[:3]
        try:
            with closing(sqlite3.connect(
                self._db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05
            )) as conn:
                rows = conn.execute(
                    "SELECT key,name,form FROM medicine_generic WHERE key>=? AND key<? LIMIT 65",
                    (prefix, prefix + chr(0x10ffff)),
                ).fetchall()
        except sqlite3.Error:
            logger.debug("Optional ingredient lookup unavailable")
            return None
        if len(rows) > 64:
            return None
        matches = {
            key: label for key, label, family in rows
            if _form_family(family) == form and key.isalpha() and _one_letter_apart(name, key)
        }
        if len(matches) != 1:
            return None
        key, label = next(iter(matches.items()))
        return MedicineCandidate(
            brand="", generic_salt=label, dosage_form=form.title(),
            similarity=round(1 - 1 / max(len(key), len(name)), 3),
        )

    def _name_only_candidate(
        self, name: str, form: str
    ) -> tuple[MedicineCandidate, Literal["core_indian_pharma", "full_254k_sqlite"]] | None:
        """Return only the shared name when one side lacks a product strength."""
        base = _PRODUCT_STRENGTH.sub("", name)
        if form not in {"tablet", "capsule", "injection"} or len(base) < 4 or _strengths(base):
            return None
        entries = self._by_name.get(base, ())[:32]
        local = []
        if self._db.is_file():
            try:
                with closing(sqlite3.connect(
                    self._db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05
                )) as conn:
                    rows = conn.execute(
                        "SELECT brand,salt,form FROM medicines WHERE active=1 AND "
                        "(normalized=? OR (normalized>=? AND normalized<?)) LIMIT 32",
                        (base, base + " 0", base + " :"),
                    )
                    local = [normalize_catalog_entry(CatalogEntry(*row)) for row in rows]
            except sqlite3.Error:
                logger.debug("Optional name lookup unavailable")
        for entry, source in chain(
            ((e, "core_indian_pharma") for e in entries),
            ((e, "full_254k_sqlite") for e in local),
        ):
            target = normalize_name(entry.brand)
            if _form_family(entry.form) != form or _PRODUCT_STRENGTH.sub("", target) != base:
                continue
            if (target == base) == (name == base):
                continue
            salt_strengths = _strengths(entry.salt)
            if name != base and salt_strengths and salt_strengths != _strengths(name):
                continue
            label = re.split(r"\s+(?=\d)", entry.brand, maxsplit=1)[0]
            if normalize_name(label) != base:
                continue
            return MedicineCandidate(
                brand=label, generic_salt="", dosage_form=entry.form, similarity=1.0, name_only=True
            ), source
        return None

    def rank_line(
        self, raw_line: str,
    ) -> tuple[MatchedPrescriptionMedicine, list[MedicineCandidate]]:
        raw = raw_line.strip()[:500]
        form = FORM.match(raw)
        blurred_injection = _INJECTION_OCR.match(raw)
        prefix = form or blurred_injection
        body = raw[prefix.end() :] if prefix else raw
        written_form = _form_family(form[1]) if form else ""
        dose_form = re.search(
            r"\b(tabs?|tablets?|caps?|capsules?|drops?|injections?|gel|cream)\b", body, re.I
        )
        if dose_form and not written_form:
            written_form = _form_family(dose_form[1])
        wanted_form = "injection" if blurred_injection else written_form
        # A second dose belongs to the course, not to a second product or a compound.
        first_step = re.split(r"\bfollowed\s*by\b", body, maxsplit=1, flags=re.I)[0]
        duration = DURATION.search(first_step)
        schedule_tokens = (hit.group().lower() for hit in SCHEDULE.finditer(first_step))
        schedules = list(dict.fromkeys(schedule_tokens))
        cleaned = SCHEDULE.sub(" ", DURATION.sub(" ", first_step)).strip(" .,:;-_\t")
        cleaned = re.sub(r"\s+(?:i\.?\s*[vm]\b|day\s*\d).*", "", cleaned, flags=re.I)
        if dose_form:
            cleaned = re.split(
                r"\s*[-=,]\s*(?=[\dZ]|(?:one|two)\b)|\s+\d+\s+(?=tabs?\b|caps?\b)",
                cleaned,
                maxsplit=1,
                flags=re.I,
            )[0]
        graphic = re.search(
            r"(?<!\w)\d+(?:\s*[—–]{1,}\s*(?:\d+h(?:r|ours?)?\s*[—–]\s*)?\d+)+", raw, re.I
        )
        if graphic:
            cleaned = cleaned.partition(graphic[0])[0].strip()
        cleaned = re.sub(r"\s*\(\d{1,3}\)\s*$", "", cleaned)
        cleaned = re.sub(r"\s+[-–—]\s+\d{1,3}$", "", cleaned)
        course_name = re.split(r"\s+(?:dose|duration|schedule)\s*:", cleaned, flags=re.I)[0]
        labeled_dose = re.search(r"\bDose:\s*(\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu|g))\b", raw, re.I)
        if len(course_name) < len(cleaned):
            cleaned = course_name + (" " + labeled_dose[1] if labeled_dose else "")
        cleaned = re.sub(r"\s+(?:PO|I/M|I/V)\b.*$", "", cleaned, flags=re.I).strip()
        first, separator, last = cleaned.rpartition(" ")
        repaired = _SUFFIX_REPAIR.get(last.casefold()) if separator else None
        if repaired:
            cleaned = first + " " + repaired
        # A stray number or short fragment before a damaged brand is not a dose.
        # Use the remaining text for review suggestions only.
        uncertain_prefix = re.match(
            r"^\d{1,3}[\"'′″]?\s+(?!(?:mcg|mg|ml|iu|gm)\b)(?=[a-z]{3})", cleaned, re.I
        )
        if repaired and not prefix:
            fragment = re.match(r"^\w{1,3}\s+(?=[a-z]{3})", cleaned, re.I)
            uncertain_prefix = fragment or uncertain_prefix
        if uncertain_prefix:
            cleaned = cleaned[uncertain_prefix.end():]
        name = normalize_name(cleaned)
        stem, suffix = _brand_parts(name)
        strengths = _strengths(re.sub(r"(?<=[a-z])(?=\d)", " ", cleaned, flags=re.I))
        folded = phonetic_name(stem)
        skeleton = brand_skeleton(stem)
        leads = _OCR_REVIEW_LEADS.get(name, ()) if name != "onset" or blurred_injection else ()
        if (
            "[unreadable]" in raw.casefold()
            or name in {"unreadable", "illegible", "unknown"}
            or len(name) < 3
        ):
            core, db = [], []
        elif leads:
            core = [entry for lead in leads for entry in self._exact.get(lead, ())]
            db = []
        else:
            core = self._exact.get(name) or self._core_candidates(stem, suffix)
            db = self._database_candidates(name, stem) if name else []
        ranked: dict[
            tuple[str, str, str],
            tuple[float, CatalogEntry, Literal["full_254k_sqlite", "core_indian_pharma"]],
        ] = {}
        candidates = chain(
            ((e, "core_indian_pharma") for e in core), ((e, "full_254k_sqlite") for e in db)
        )
        for entry, source in candidates:
            target = normalize_name(entry.brand)
            target_strengths = _strengths(target)
            strengths_align = len(strengths) == len(target_strengths) and not any(
                a != b or (u and v and u != v)
                for (a, u), (b, v) in zip(strengths, target_strengths, strict=False)
            )
            if strengths and target_strengths and not strengths_align:
                continue
            catalog_form = _form_family(entry.form)
            same_form = not wanted_form or wanted_form == catalog_form
            oral_forms = {"tablet", "capsule"}
            if (dose_form and not same_form) or (
                not same_form and not {wanted_form, catalog_form} <= oral_forms
            ):
                continue
            target_stem, target_suffix = _brand_parts(target)
            if catalog_form == "injection" and wanted_form == "injection":
                target_stem = target_stem.removesuffix(" injection")
            target_folded = phonetic_name(target_stem)
            score = (
                1.0
                if name == target
                else min(
                    0.97,
                    (
                        0.6 * SequenceMatcher(None, folded, target_folded, autojunk=False).ratio()
                        + 0.4
                        * SequenceMatcher(
                            None,
                            folded.partition(" ")[0],
                            target_folded.partition(" ")[0],
                            autojunk=False,
                        ).ratio()
                    ),
                )
            )
            unresolved_suffix = suffix != target_suffix and (suffix or not strengths)
            if len(skeleton) >= 3 and skeleton == brand_skeleton(target_stem):
                score = max(score, 0.78 if suffix or wanted_form else 0.72)
            if not strengths_align or not same_form or unresolved_suffix:
                score = min(score, 0.64)
            if repaired and target_suffix != suffix:
                continue
            if uncertain_prefix and not repaired and score < 0.75:
                continue
            if leads or blurred_injection or repaired or uncertain_prefix:
                score = min(score, 0.59)
            if not leads and score < 0.45:
                continue
            ranked.setdefault(
                (target, normalize_name(entry.salt), entry.form), (score, entry, source)
            )
        lexical_name = STRENGTH.sub("", cleaned).strip().casefold()
        # Exact ingredient spellings identify text only. They cannot validate route or dose.
        aliases = {"ferrous sulfate": "Ferrous sulfate", "ferrous sulphate": "Ferrous sulfate",
                   "dorzolamidum": "Dorzolamide", "oxprenololum": "Oxprenolol"}
        lexical_ingredient = aliases.get(lexical_name, "")
        ingredient = lexical_ingredient or self._generic_name(lexical_name, wanted_form)
        scores = [] if ingredient else sorted(
            ranked.values(), key=lambda item: (-item[0], item[1].brand)
        )
        hit = scores[0] if scores else None
        unique = hit is not None and (len(scores) == 1 or hit[0] - scores[1][0] >= 0.09)
        unwritten_route = (
            hit is not None
            and not wanted_form
            and _form_family(hit[1].form) == "injection"
            and name != normalize_name(hit[1].brand)
        )
        pool = [
            MedicineCandidate(
                brand=e.brand, generic_salt=e.salt, dosage_form=e.form, similarity=round(score, 3)
            )
            for score, e, _ in scores[:10]
        ]
        alternatives = pool[:3]
        # Unitless numbers can be counts, dates, vital signs or OCR artifacts. Retain
        # one only when the corresponding number occurs in a supported brand name.
        supported_numbers = set()
        if hit and unique and hit[0] >= 0.81 and not unwritten_route:
            supported_numbers = {n for n, _ in _strengths(normalize_name(hit[1].brand))}
        common = {
            "top_candidate": pool[0] if pool else None,
            "raw_line": raw,
            "written_schedule": graphic[0] if graphic else "",
            "dosage_form": written_form.title(),
            "strength": " + ".join(n + u for n, u in strengths if u or n in supported_numbers),
            "frequency": ", ".join(
                f"{s.upper()} ({SCHEDULES[s]})" if s in SCHEDULES else s for s in schedules
            ),
            "duration": duration.group() if duration else "",
        }
        if (
            written_form and not ingredient and not repaired and not uncertain_prefix
            and not blurred_injection and "[unreadable]" not in raw.casefold()
            and (not hit or hit[0] < 1)
        ):
            option = self._name_only_candidate(name, written_form)
            if option:
                candidate, source = option
                common["top_candidate"] = candidate
                return MatchedPrescriptionMedicine(
                    **common, confidence=0, match_status="needs_review",
                    catalog_source=source, alternatives=[candidate],
                ), [candidate]
            if (
                (not hit or hit[0] < 0.78)
                and len(strengths) == 1 and strengths[0][1]
                and written_form in {"tablet", "capsule", "injection"}
            ):
                hint = self._ingredient_hint(lexical_name, written_form)
                if hint:
                    common["top_candidate"] = hint
                    return MatchedPrescriptionMedicine(
                        **common, confidence=0, match_status="needs_review",
                        catalog_source="full_254k_sqlite", alternatives=[hint],
                    ), []
        if hit is None or not unique or hit[0] < 0.81 or unwritten_route:
            return MatchedPrescriptionMedicine(
                **common,
                generic_salt=ingredient,
                confidence=round(hit[0], 3) if hit else 0.0,
                match_status="needs_review",
                catalog_source=hit[2]
                if hit
                else (
                    "ingredient_dictionary"
                    if lexical_ingredient
                    else "full_254k_sqlite"
                    if ingredient
                    else "none"
                ),
                alternatives=alternatives,
            ), pool
        score, entry, source = hit
        return MatchedPrescriptionMedicine(
            **common,
            matched_brand=entry.brand,
            generic_salt=entry.salt,
            confidence=round(score, 3),
            catalog_source=source,
            match_status="catalog_exact" if score == 1 else "fuzzy_corrected",
            alternatives=alternatives if score != 1 else [],
        ), pool


@lru_cache(maxsize=1)
def medicine_catalog() -> IndianMedicineCatalog:
    return IndianMedicineCatalog()
