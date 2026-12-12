"""Build the optional local Indian medicine catalog from a CSV stream."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import TextIO
from urllib.request import urlopen

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.pipeline.indian_medicine_matcher import (  # noqa: E402
    CORE_PATH,
    DB_PATH,
    CatalogEntry,
    brand_skeleton,
    catalog_lookup_key,
    normalize_catalog_entry,
    normalize_name,
)

SOURCE_URL = (
    "https://raw.githubusercontent.com/junioralive/Indian-Medicine-Dataset/"
    "7c06a889dc949d3b6a9be28c448f4aa1e7a2848f/DATA/indian_medicine_data.csv"
)
FORM_SUFFIX = re.compile(
    r"\s+(tablet|capsule|syrup|injection|drops?|gel|cream|ointment|suspension)"
    r"(\s+(?:PR|SR|ER|CR|XR|MR|DR))?$",
    re.I,
)
CORE_BRANDS = frozenset(
    {
        "dolo 650",
        "augmentin 625 duo",
        "pan d",
        "azithral 500",
        "telma 40",
        "glycomet gp 1",
        "montair lc",
        "zerodol sp",
        "zerodol cr",
        "pansec dsr",
        "pantop dsr",
        "razo d",
        "rabekind dsr",
        "emeset injection",
        "shelcal 500",
        "thyronorm 50mcg",
        "clavam 625",
        "ecosprin 75",
    }
)
CORE_ADDITIONS = (
    # Manufacturer's product information and PMBJP Lok Sabha annexure AU1193, respectively.
    CatalogEntry(
        "Shelcal 500",
        "Elemental Calcium (500mg) + Vitamin D3 (250 IU)",
        "Tablet",
        "Torrent Pharmaceuticals",
    ),
    CatalogEntry("Aceclofenac 100mg", "Aceclofenac (100mg)", "Tablet", "PMBJP generic"),
    CatalogEntry("Pregabalin 75mg", "Pregabalin (75mg)", "Capsule", "PMBJP generic"),
    CatalogEntry("Aspirin 150mg", "Aspirin (150mg)", "Gastro-resistant Tablet", "PMBJP generic"),
    CatalogEntry(
        "Pantop DSR",
        "Pantoprazole (40mg) + Domperidone (30mg)",
        "Capsule SR",
        "Aristo Pharmaceuticals Pvt Ltd",
    ),
)


def read_entries(source: TextIO) -> Iterator[CatalogEntry]:
    reader = csv.DictReader(source)
    if not reader.fieldnames or not {"brand", "name"}.intersection(reader.fieldnames):
        raise ValueError("CSV requires a brand or name column")
    for row in reader:
        active = (row.get("Is_discontinued") or "").casefold() != "true"
        name = (row.get("brand") or row.get("name") or "").strip()
        match = FORM_SUFFIX.search(name)
        brand = FORM_SUFFIX.sub("", name)
        salt = (
            row.get("salt")
            or " + ".join(
                part
                for part in (
                    row.get("short_composition1"),
                    row.get("short_composition2"),
                )
                if part
            )
        ).strip()
        if not brand or not salt or len(brand) > 150 or len(salt) > 350:
            continue
        manufacturer = (row.get("manufacturer") or row.get("manufacturer_name") or "")[:200]
        inferred_form = match.group(1).title() + (match.group(2) or "").upper() if match else ""
        form = row.get("form") or inferred_form
        yield normalize_catalog_entry(CatalogEntry(brand, salt, form, manufacturer, active))


def write_core(entries: Iterator[CatalogEntry]) -> int:
    records = {normalize_name(entry.brand): entry for entry in CORE_ADDITIONS}
    for entry in entries:
        key = normalize_name(entry.brand)
        if entry.active and (len(records) < 700 or key in CORE_BRANDS):
            records.setdefault(key, entry)
    if len(records) < 500 or not CORE_BRANDS.issubset(records):
        missing = ", ".join(sorted(CORE_BRANDS - records.keys()))
        raise ValueError(f"Insufficient core coverage. Missing named products: {missing}")
    with (
        CORE_PATH.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as result,
    ):
        result.write(
            json.dumps(
                [asdict(entry) for entry in records.values()],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
    return len(records)


def index_skeletons(conn: sqlite3.Connection) -> None:
    """Build the secondary index transactionally on new and pre-existing catalogs."""
    conn.create_function("brand_skeleton", 1, brand_skeleton, deterministic=True)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS medicine_salt_prefix ON medicines(salt COLLATE NOCASE, active)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS medicine_skeleton (key TEXT, id INTEGER PRIMARY KEY)")
    conn.execute(
        "INSERT OR REPLACE INTO medicine_skeleton "
        "SELECT brand_skeleton(normalized),rowid FROM medicines WHERE active=1"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS skeleton_key ON medicine_skeleton(key)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS medicine_generic (key TEXT, name TEXT, form TEXT, "
        "PRIMARY KEY (key,form)) WITHOUT ROWID"
    )
    conn.execute(
        "INSERT OR IGNORE INTO medicine_generic "
        "SELECT lower(trim(substr(salt,1,instr(salt,'(')-1))), "
        "trim(substr(salt,1,instr(salt,'(')-1)), form FROM medicines "
        "WHERE active=1 AND instr(salt,'(')>4 AND instr(salt,'+')=0"
    )


def write_database(entries: Iterator[CatalogEntry], output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = output.with_suffix(".building.sqlite")
    if staging.exists():
        raise FileExistsError(f"Catalog build already present at {staging}")
    with staging.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(staging)) as conn, conn:
            conn.executescript("""
                CREATE TABLE medicines (normalized TEXT NOT NULL, prefix TEXT NOT NULL,
                    strength TEXT NOT NULL, brand TEXT NOT NULL, salt TEXT NOT NULL,
                    form TEXT NOT NULL, manufacturer TEXT NOT NULL, active INTEGER NOT NULL);
                CREATE INDEX medicine_name ON medicines(normalized, active);
                CREATE INDEX medicine_prefix ON medicines(prefix, strength, active);
                CREATE VIRTUAL TABLE medicine_search USING fts5(normalized,
                    content='medicines', tokenize='trigram');
            """)
            cursor = conn.executemany(
                "INSERT INTO medicines VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    (
                        name,
                        *catalog_lookup_key(name),
                        entry.brand,
                        entry.salt,
                        entry.form,
                        entry.manufacturer,
                        entry.active,
                    )
                    for entry in entries
                    if (name := normalize_name(entry.brand))
                ),
            )
            count = cursor.rowcount
            if not count:
                raise ValueError("CSV contained zero usable medicine entries")
            conn.execute(
                "INSERT INTO medicine_search(rowid, normalized) "
                "SELECT rowid, normalized FROM medicines WHERE active=1"
            )
            index_skeletons(conn)
        staging.replace(output)
        return count
    finally:
        staging.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv", type=Path, nargs="?", help="Local CSV. Defaults to the pinned MIT catalog."
    )
    parser.add_argument("--output", type=Path, default=DB_PATH)
    parser.add_argument("--build-core", action="store_true")
    args = parser.parse_args()
    source = (
        args.csv.open(encoding="utf-8-sig", newline="")
        if args.csv
        else io.TextIOWrapper(urlopen(SOURCE_URL, timeout=30), encoding="utf-8-sig", newline="")
    )
    with source:
        entries = read_entries(source)
        count = write_core(entries) if args.build_core else write_database(entries, args.output)
    print(f"Catalog entries written: {count:,}")


if __name__ == "__main__":
    main()
