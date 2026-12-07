"""Thread-safe SQLite WAL dynamic document category registry with O(1) lookup."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from backend.storage.sqlite_store import resolve_default_state_db_path

BUILTIN_DOCUMENT_CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "opd_prescription",
        "OPD Prescription",
        ("hospital_name", "patient_name", "diagnosis", "medications", "follow_up_date"),
    ),
    (
        "discharge_summary",
        "Discharge Summary",
        (
            "hospital_name",
            "patient_name",
            "admission_date",
            "discharge_date",
            "diagnosis",
            "medications",
        ),
    ),
    (
        "gst_tax_invoice",
        "GST Tax Invoice",
        (
            "invoice_number",
            "invoice_date",
            "supplier_name",
            "supplier_gstin",
            "buyer_name",
            "buyer_gstin",
            "total_amount",
        ),
    ),
    (
        "lorry_receipt",
        "Lorry Receipt (LR)",
        (
            "lr_number",
            "dispatch_date",
            "consignor_name",
            "consignee_name",
            "vehicle_number",
            "freight_amount",
        ),
    ),
    (
        "aadhaar_pan_kyc",
        "Aadhaar / PAN KYC",
        (
            "document_type",
            "issuing_authority",
            "pan_number",
            "holder_name",
            "father_name",
            "date_of_birth",
        ),
    ),
    (
        "bank_passbook",
        "Bank Passbook",
        (
            "bank_name",
            "account_holder_name",
            "account_number",
            "ifsc_code",
            "branch_name",
        ),
    ),
    (
        "railway_ticket_pnr",
        "Railway Ticket / PNR",
        (
            "pnr_number",
            "train_number",
            "passenger_name",
            "journey_date",
            "from_station",
            "to_station",
        ),
    ),
    (
        "court_circular",
        "Court Circular",
        ("court_name", "case_number", "order_date", "petitioner", "respondent"),
    ),
    (
        "lab_diagnostic_report",
        "Lab Diagnostic Report",
        ("lab_name", "patient_name", "report_date", "test_name", "test_result"),
    ),
    (
        "insurance_claim_form",
        "Insurance Claim Form",
        ("insurer_name", "policy_number", "claimant_name", "claim_amount", "incident_date"),
    ),
    (
        "utility_electricity_bill",
        "Utility Electricity Bill",
        (
            "provider_name",
            "consumer_number",
            "consumer_name",
            "bill_date",
            "due_date",
            "total_amount",
        ),
    ),
    (
        "rental_lease_deed",
        "Rental / Lease Deed",
        (
            "landlord_name",
            "tenant_name",
            "property_address",
            "monthly_rent",
            "lease_start_date",
        ),
    ),
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
MAX_CUSTOM_CATEGORIES = 64
MAX_CATEGORY_SCHEMA_FIELDS = 16


def resolve_default_categories_db_path() -> Path | str:
    """Resolve persistent SQLite categories DB path outside repo workspace."""
    env_path = os.environ.get("VAANISETU_CATEGORIES_DB_PATH", "").strip()
    if env_path:
        return env_path
    state_default = resolve_default_state_db_path()
    if str(state_default).strip() == ":memory:":
        return ":memory:"
    return Path(state_default).with_name("vaanisetu_categories.db")


@dataclass(frozen=True)
class DocumentCategoryRecord:
    slug: str
    label: str
    schema_fields: list[str]
    is_builtin: bool
    usage_count: int
    created_at: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_category_slug(label: str) -> str:
    cleaned = _SLUG_RE.sub("_", (label or "").strip().lower()).strip("_")
    return cleaned[:48] or "general_document"


def format_category_label(raw: str) -> str:
    text = re.sub(r"[_\-]+", " ", (raw or "").strip())
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "General Document"
    acronyms = {"pan", "kyc", "gst", "opd", "lr", "pnr", "dl", "rc", "id", "epic"}
    words = [w.upper() if w.lower() in acronyms else w.capitalize() for w in text.split(" ")]
    return " ".join(words)[:64]


class DocumentCategoryStore:
    """Persistent SQLite WAL store for built-in + dynamically discovered document categories."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        raw_path = db_path if db_path is not None else resolve_default_categories_db_path()
        self._is_memory = str(raw_path).strip() == ":memory:"
        self._db_path = ":memory:" if self._is_memory else str(Path(raw_path))
        self._lock = threading.RLock()
        self._conn_lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = None
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._by_slug: dict[str, DocumentCategoryRecord] = {}
        self._by_label_lower: dict[str, DocumentCategoryRecord] = {}

        if not self._is_memory:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_builtins()
        self._reload_cache()

    def _get_conn(self) -> sqlite3.Connection:
        if self._is_memory:
            with self._conn_lock:
                if self._mem_conn is None:
                    self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                    self._mem_conn.row_factory = sqlite3.Row
                return self._mem_conn
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._db_path, check_same_thread=False, timeout=15.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            self._local.conn = conn
            with self._conn_lock:
                self._connections.append(conn)
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._get_conn()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS document_categories (
                    slug TEXT PRIMARY KEY,
                    label TEXT NOT NULL UNIQUE,
                    schema_fields_json TEXT NOT NULL,
                    is_builtin INTEGER NOT NULL DEFAULT 0,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute("DELETE FROM document_categories WHERE slug = 'general_document'")
            conn.commit()

    def _seed_builtins(self) -> None:
        now = time.time()
        with self._lock:
            conn = self._get_conn()
            for slug, label, fields in BUILTIN_DOCUMENT_CATEGORIES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO document_categories
                        (slug, label, schema_fields_json, is_builtin, usage_count, created_at)
                    VALUES (?, ?, ?, 1, 0, ?)
                    """,
                    (slug, label, json.dumps(list(fields)), now),
                )
            conn.commit()

    def _reload_cache(self) -> None:
        with self._lock:
            conn = self._get_conn()
            rows = conn.execute(
                """
                SELECT slug, label, schema_fields_json, is_builtin, usage_count, created_at
                FROM document_categories
                ORDER BY is_builtin DESC, created_at ASC
                """
            ).fetchall()
            self._by_slug.clear()
            self._by_label_lower.clear()
            for row in rows:
                rec = DocumentCategoryRecord(
                    slug=str(row["slug"]),
                    label=str(row["label"]),
                    schema_fields=list(json.loads(row["schema_fields_json"])),
                    is_builtin=bool(row["is_builtin"]),
                    usage_count=int(row["usage_count"]),
                    created_at=float(row["created_at"]),
                )
                self._by_slug[rec.slug] = rec
                self._by_label_lower[rec.label.lower()] = rec

    def list_categories(self) -> list[dict[str, Any]]:
        with self._lock:
            return [rec.to_dict() for rec in self._by_slug.values()]

    def get_by_slug(self, slug: str) -> DocumentCategoryRecord | None:
        with self._lock:
            return self._by_slug.get(normalize_category_slug(slug))

    def resolve_or_create_category(
        self,
        label_or_slug: str,
        inferred_fields: list[str] | None = None,
    ) -> tuple[DocumentCategoryRecord, bool]:
        """Return existing category in O(1), or create & persist a new category in SQLite."""
        raw = (label_or_slug or "").strip()
        slug = normalize_category_slug(raw)
        pretty_label = format_category_label(raw)

        # Never pollute dynamic category bar or SQLite with fallback "General Document"
        if slug == "general_document" or pretty_label.lower() == "general document":
            schema = [
                normalize_category_slug(f)
                for f in (inferred_fields or ["title", "date", "reference_number", "summary_text"])
                if f and normalize_category_slug(f)
            ] or ["title", "date", "reference_number", "summary_text"]
            return (
                DocumentCategoryRecord(
                    slug="general_document",
                    label="General Document",
                    schema_fields=schema,
                    is_builtin=False,
                    usage_count=0,
                    created_at=time.time(),
                ),
                False,
            )

        with self._lock:
            existing = self._by_slug.get(slug) or self._by_label_lower.get(pretty_label.lower())
            conn = self._get_conn()
            if existing is not None:
                conn.execute(
                    "UPDATE document_categories SET usage_count = usage_count + 1 WHERE slug = ?",
                    (existing.slug,),
                )
                conn.commit()
                updated = DocumentCategoryRecord(
                    slug=existing.slug,
                    label=existing.label,
                    schema_fields=existing.schema_fields,
                    is_builtin=existing.is_builtin,
                    usage_count=existing.usage_count + 1,
                    created_at=existing.created_at,
                )
                self._by_slug[updated.slug] = updated
                self._by_label_lower[updated.label.lower()] = updated
                return updated, False

            schema = [
                normalize_category_slug(f)
                for f in (
                    inferred_fields
                    or ["document_type", "holder_name", "id_number", "issue_date"]
                )[:MAX_CATEGORY_SCHEMA_FIELDS]
                if f and normalize_category_slug(f)
            ]
            if not schema:
                schema = ["document_type", "holder_name", "id_number", "issue_date"]

            custom_recs = [r for r in self._by_slug.values() if not r.is_builtin]
            if len(custom_recs) >= MAX_CUSTOM_CATEGORIES:
                victim = min(custom_recs, key=lambda r: (r.usage_count, r.created_at))
                conn.execute("DELETE FROM document_categories WHERE slug = ?", (victim.slug,))
                self._by_slug.pop(victim.slug, None)
                self._by_label_lower.pop(victim.label.lower(), None)

            now = time.time()
            conn.execute(
                """
                INSERT INTO document_categories
                    (slug, label, schema_fields_json, is_builtin, usage_count, created_at)
                VALUES (?, ?, ?, 0, 1, ?)
                """,
                (slug, pretty_label, json.dumps(schema), now),
            )
            conn.commit()
            created = DocumentCategoryRecord(
                slug=slug,
                label=pretty_label,
                schema_fields=schema,
                is_builtin=False,
                usage_count=1,
                created_at=now,
            )
            self._by_slug[created.slug] = created
            self._by_label_lower[created.label.lower()] = created
            return created, True

    def __enter__(self) -> DocumentCategoryStore:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        with self._lock, self._conn_lock:
            if self._mem_conn is not None:
                self._mem_conn.close()
                self._mem_conn = None
            for conn in self._connections:
                conn.close()
            self._connections.clear()
            self._local = threading.local()
