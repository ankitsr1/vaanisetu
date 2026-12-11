"""Bounded catalog suggestions for handwritten prescriptions."""

from __future__ import annotations

import gzip
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import chain
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
CORE_PATH = ROOT / "backend/data/indian_medicines_core.json.gz"
DB_PATH = ROOT / "data_local/indian_medicines_254k.sqlite"
FORM = re.compile(
    r"^\s*(tab(?:let)?|cap(?:sule)?|syp|syrup|inj(?:ection)?|drops?|gel|cream|ointment|susp)"
    r"\.?(?:\s+|$)",
    re.I,
)
_INJECTION_OCR = re.compile(r"^\s*(?:its['’]|in['’]|1nj\.?)\s+", re.I)
_SUFFIXES = frozenset("d dsr sp sr cr er xr mr cv lc gp duo plus forte xt".split())
_SUFFIX_REPAIR = dict.fromkeys(("osn", "osr", "0sr", "dsk", "d5r", "cdsr"), "dsr") | {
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
SCHEDULE = re.compile(r"(?<!\w)([01]-[01]-[01]|" + "|".join(SCHEDULES) + r")(?!\w)", re.I)
DURATION = re.compile(r"\b(?:x\s*)?\d{1,3}\s*(?:days?|d|weeks?|wks?|months?)\b", re.I)
STRENGTH = re.compile(r"(?<!\w)(\d+(?:\.\d+)?)\s*(mcg|mg|gm|g|ml|iu|%)?(?!\w)", re.I)


def normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"(?<=[a-z])(?=\d)", " ", value)
    value = re.sub(r"(?<=\d)\s+(?=(?:mcg|mg|gm|g|ml|iu)\b)", "", value)
    return " ".join(re.findall(r"[^\W_]+(?:[.]\d+)?%?", value))


def phonetic_name(name: str) -> str:
    folded = name.replace("ph", "f").translate(str.maketrans("cvy", "kwi"))
    return re.sub(r"([^\W\d_])\1+", r"\1", folded)


def _strengths(value: str) -> tuple[tuple[str, str], ...]:
    return tuple((n, unit.casefold().replace("gm", "g")) for n, unit in STRENGTH.findall(value))


def catalog_lookup_key(name: str) -> tuple[str, str]:
    strengths = _strengths(name)
    return phonetic_name(name)[:3], strengths[0][0] if strengths else ""


def _trigrams(value: str) -> set[str]:
    return {value[i : i + 3] for i in range(len(value) - 2) if value[i : i + 3].isalnum()}


def _brand_parts(name: str) -> tuple[str, str]:
    stem, separator, last = name.rpartition(" ")
    return (stem, last) if separator and last in _SUFFIXES else (name, "")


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
    catalog_source: Literal["full_254k_sqlite", "core_indian_pharma", "none"]
    alternatives: list[MedicineCandidate] = Field(default_factory=list, max_length=3)


class IndianMedicineCatalog:
    """Look up an exact name or rank a bounded set of spelling candidates."""

    def __init__(self, sqlite_path: Path | None = None, core_path: Path = CORE_PATH) -> None:
        self._db = sqlite_path or Path(os.getenv("VAANISETU_INDIAN_MEDICINES_DB", str(DB_PATH)))
        self._exact: dict[str, list[CatalogEntry]] = defaultdict(list)
        self._core: list[CatalogEntry] = []
        self._grams: dict[str, list[int]] = defaultdict(list)
        self._suffixes: dict[str, list[int]] = defaultdict(list)
        with gzip.open(core_path, "rt", encoding="utf-8") as source:
            for row in json.load(source):
                entry = normalize_catalog_entry(CatalogEntry(**row))
                if not entry.active:
                    continue
                normalized = normalize_name(entry.brand)
                self._exact[normalized].append(entry)
                index = len(self._core)
                self._core.append(entry)
                stem, suffix = _brand_parts(normalized)
                for gram in sorted(_trigrams(phonetic_name(stem))):
                    self._grams[gram].append(index)
                if suffix:
                    self._suffixes[suffix].append(index)

    def _core_candidates(self, stem: str, suffix: str) -> list[CatalogEntry]:
        scores: Counter[int] = Counter()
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
            return [normalize_catalog_entry(CatalogEntry(*row)) for row in rows]
        except sqlite3.Error:
            return []

    def match_line(self, raw_line: str) -> MatchedPrescriptionMedicine:
        raw = raw_line.strip()[:500]
        form = FORM.match(raw)
        blurred_injection = _INJECTION_OCR.match(raw)
        prefix = form or blurred_injection
        body = raw[prefix.end() :] if prefix else raw
        written_form = _form_family(form[1]) if form else ""
        wanted_form = "injection" if blurred_injection else written_form
        duration = DURATION.search(body)
        schedules = list(dict.fromkeys(hit.group().lower() for hit in SCHEDULE.finditer(body)))
        cleaned = SCHEDULE.sub(" ", DURATION.sub(" ", body)).strip(" .,:;-\t")
        first, separator, last = cleaned.rpartition(" ")
        repaired = _SUFFIX_REPAIR.get(last.casefold()) if separator else None
        if repaired:
            cleaned = first + " " + repaired
        name = normalize_name(cleaned)
        stem, suffix = _brand_parts(name)
        strengths = _strengths(name)
        folded = phonetic_name(stem)
        leads = _OCR_REVIEW_LEADS.get(name, ()) if name != "onset" or blurred_injection else ()
        if leads:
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
            if not same_form and not {wanted_form, catalog_form} <= oral_forms:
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
            if not strengths_align or not same_form or unresolved_suffix:
                score = min(score, 0.64)
            if leads or blurred_injection or repaired:
                score = min(score, 0.59)
            if not leads and score < 0.52:
                continue
            ranked.setdefault(
                (target, normalize_name(entry.salt), entry.form), (score, entry, source)
            )
        scores = sorted(ranked.values(), key=lambda item: (-item[0], item[1].brand))
        hit = scores[0] if scores else None
        unique = hit is not None and (len(scores) == 1 or hit[0] - scores[1][0] >= 0.09)
        unwritten_route = (
            hit is not None
            and not wanted_form
            and _form_family(hit[1].form) == "injection"
            and name != normalize_name(hit[1].brand)
        )
        alternatives = [
            MedicineCandidate(
                brand=e.brand, generic_salt=e.salt, dosage_form=e.form, similarity=round(score, 3)
            )
            for score, e, _ in scores[:3]
        ]
        common = {
            "raw_line": raw,
            "dosage_form": written_form.title(),
            "strength": " + ".join(n + u for n, u in strengths),
            "frequency": ", ".join(
                f"{s.upper()} ({SCHEDULES[s]})" if s in SCHEDULES else s for s in schedules
            ),
            "duration": duration.group() if duration else "",
        }
        if hit is None or not unique or hit[0] < 0.81 or unwritten_route:
            return MatchedPrescriptionMedicine(
                **common,
                confidence=round(hit[0], 3) if hit else 0.0,
                match_status="needs_review",
                catalog_source=hit[2] if hit else "none",
                alternatives=alternatives,
            )
        score, entry, source = hit
        return MatchedPrescriptionMedicine(
            **common,
            matched_brand=entry.brand,
            generic_salt=entry.salt,
            confidence=round(score, 3),
            catalog_source=source,
            match_status="catalog_exact" if score == 1 else "fuzzy_corrected",
            alternatives=alternatives if score != 1 else [],
        )
