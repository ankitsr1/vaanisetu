"""Bounded catalog suggestions for handwritten prescriptions."""

from __future__ import annotations

import gzip
import json
import os
import re
import sqlite3
import unicodedata
from collections import defaultdict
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
    r"^\s*(tab(?:let)?|cap(?:sule)?|syp|syrup|inj(?:ection)?|drops?|gel|cream|ointment|susp)\.?\s+",
    re.I,
)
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


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    brand: str
    salt: str
    form: str
    manufacturer: str = ""
    active: bool = True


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
    match_status: Literal["catalog_exact", "fuzzy_corrected", "unverified_handwritten"]
    catalog_source: Literal["full_254k_sqlite", "core_indian_pharma", "none"]


class IndianMedicineCatalog:
    """Look up an exact name or rank a bounded set of spelling candidates."""

    def __init__(self, sqlite_path: Path | None = None, core_path: Path = CORE_PATH) -> None:
        self._db = sqlite_path or Path(os.getenv("VAANISETU_INDIAN_MEDICINES_DB", str(DB_PATH)))
        self._exact: dict[str, list[CatalogEntry]] = defaultdict(list)
        self._buckets: dict[str, list[CatalogEntry]] = defaultdict(list)
        with gzip.open(core_path, "rt", encoding="utf-8") as source:
            for row in json.load(source):
                entry = CatalogEntry(**row)
                normalized = normalize_name(entry.brand)
                self._exact[normalized].append(entry)
                bucket = self._buckets[phonetic_name(normalized)[:2]]
                if len(bucket) < 64:
                    bucket.append(entry)

    def _database_candidates(self, name: str) -> list[CatalogEntry]:
        if not self._db.is_file():
            return []
        grams = list(
            dict.fromkeys(
                name[i : i + 3] for i in range(len(name) - 2) if name[i : i + 3].isalnum()
            )
        )[:16]
        try:
            with closing(
                sqlite3.connect(self._db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05)
            ) as conn:
                rows = conn.execute(
                    "SELECT brand,salt,form,manufacturer FROM medicines "
                    "WHERE normalized=? AND active=1 LIMIT 32",
                    (name,),
                ).fetchall()
                if not rows:
                    rows = conn.execute(
                        "SELECT brand,salt,form,manufacturer FROM medicines "
                        "WHERE prefix=? AND strength=? AND active=1 LIMIT 32",
                        catalog_lookup_key(name),
                    ).fetchall()
                if not rows and grams:
                    names = " OR ".join(f'"{gram}"' for gram in grams)
                    rows = conn.execute(
                        "SELECT m.brand,m.salt,m.form,m.manufacturer FROM medicine_search "
                        "JOIN medicines m ON m.rowid=medicine_search.rowid "
                        "WHERE medicine_search MATCH ? AND m.active=1 ORDER BY rank LIMIT 32",
                        (names,),
                    ).fetchall()
            return [CatalogEntry(*row) for row in rows]
        except sqlite3.Error:
            return []

    def match_line(self, raw_line: str) -> MatchedPrescriptionMedicine:
        raw = raw_line.strip()[:500]
        form = FORM.match(raw)
        body = FORM.sub("", raw, count=1)
        duration = DURATION.search(body)
        schedules = list(dict.fromkeys(hit.group().lower() for hit in SCHEDULE.finditer(body)))
        name = normalize_name(SCHEDULE.sub(" ", DURATION.sub(" ", body)))
        strengths = _strengths(name)
        folded = phonetic_name(name)
        core = self._exact.get(name) or self._buckets.get(folded[:2], [])
        db = self._database_candidates(name) if name else []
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
            if len(strengths) != len(target_strengths) or any(
                a != b or (u and v and u != v)
                for (a, u), (b, v) in zip(strengths, target_strengths, strict=True)
            ):
                continue
            if form and entry.form and form.group(1).lower()[:3] != entry.form.lower()[:3]:
                continue
            target_folded = phonetic_name(target)
            score = (
                1.0
                if name == target
                else min(
                    0.97,
                    (
                        0.6 * SequenceMatcher(None, folded, target_folded, autojunk=False).ratio()
                        + 0.4
                        * SequenceMatcher(
                            None, folded.split()[0], target_folded.split()[0], autojunk=False
                        ).ratio()
                    ),
                )
            )
            ranked.setdefault(
                (target, normalize_name(entry.salt), entry.form), (score, entry, source)
            )
        scores = sorted(ranked.values(), key=lambda item: item[0], reverse=True)
        hit = scores[0] if scores else None
        unique = hit is not None and (len(scores) == 1 or hit[0] - scores[1][0] >= 0.09)
        common = {
            "raw_line": raw,
            "dosage_form": form.group(1) if form else "",
            "strength": " + ".join(n + u for n, u in strengths),
            "frequency": ", ".join(
                f"{s.upper()} ({SCHEDULES[s]})" if s in SCHEDULES else s for s in schedules
            ),
            "duration": duration.group() if duration else "",
        }
        if hit is None or not unique or hit[0] < 0.81:
            return MatchedPrescriptionMedicine(
                **common,
                confidence=0.0,
                match_status="unverified_handwritten",
                catalog_source="none",
            )
        score, entry, source = hit
        return MatchedPrescriptionMedicine(
            **common,
            matched_brand=entry.brand,
            generic_salt=entry.salt,
            confidence=round(score, 3),
            catalog_source=source,
            match_status="catalog_exact" if score == 1 else "fuzzy_corrected",
        )
