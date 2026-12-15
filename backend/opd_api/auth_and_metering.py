"""Zero-trust API key auth, atomic credit metering, GST billing & zero-PHI audit store."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from backend.security.guard import _is_blocked_outbound_ip

OPD_SCOPES: frozenset[str] = frozenset(
    {"opd:extract", "opd:batch", "opd:confirm", "opd:speak", "catalog:read"}
)

OPD_INTENDED_USE_NOTICE = (
    "Pharmacist-in-the-Loop Data Management & Transcription Co-Pilot — "
    "not an autonomous medical device (CDSCO MDSW workflow software boundary)."
)

OPD_PRICING_TIERS: tuple[dict[str, Any], ...] = (
    {
        "plan": "developer",
        "display_name": "Developer / Sandbox",
        "monthly_base_inr": 0,
        "included_imgs": 250,
        "overage_per_img_inr": 1.50,
        "voice_addon_per_rx_inr": 0.75,
        "target": "Healthtech startups, indie clinics, integration testing",
    },
    {
        "plan": "growth",
        "display_name": "Growth API (Clinics & E-Pharmacies)",
        "monthly_base_inr": 15_000,
        "included_imgs": 20_000,
        "overage_per_img_inr": 0.65,
        "voice_addon_per_rx_inr": 0.50,
        "target": "Telemedicine apps, pharmacy chains, HMIS/EMR platforms",
    },
    {
        "plan": "enterprise",
        "display_name": "Enterprise Sovereign (Hospitals & Insurers)",
        "monthly_base_inr": 75_000,
        "included_imgs": 150_000,
        "overage_per_img_inr": 0.40,
        "voice_addon_per_rx_inr": 0.35,
        "target": "Hospital chains, TPAs/Health Insurers, ABDM integrators",
    },
    {
        "plan": "batch_offpeak",
        "display_name": "High-Volume Batch / Async API (Off-Peak)",
        "monthly_base_inr": 50_000,
        "included_imgs": 200_000,
        "overage_per_img_inr": 0.22,
        "voice_addon_per_rx_inr": 0.30,
        "target": "Insurance claims back-office, clinical research archives",
    },
)

PLAN_UNIT_OVERAGE_INR: dict[str, float] = {
    tier["plan"]: float(tier["overage_per_img_inr"]) for tier in OPD_PRICING_TIERS
}
SAC_CODE_AI_SAAS = "998314"
INDIA_GST_RATE = 0.18
AUDIT_RETENTION_DAYS = 365


class OpdAuthError(Exception):
    """Authentication, scope, or IP allowlist violation."""

    def __init__(self, detail: str, *, status_code: int = 401) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class OpdBillingError(Exception):
    """Credit exhaustion, cap overflow, or idempotency conflict."""

    def __init__(self, detail: str, *, status_code: int = 402) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class AuthenticatedTenantKey:
    """Verified scoped API key identity for a tenant."""

    key_id: str
    tenant_id: str
    plan: str
    scopes: frozenset[str]
    key_prefix: str
    unit_price_inr: float


@dataclass(frozen=True, slots=True)
class ReservationResult:
    """Outcome of an atomic two-phase credit reservation."""

    replayed: bool
    credits_remaining: int
    response_payload: dict[str, Any] | None = None
    http_status: int = 200


def resolve_default_opd_db_path() -> Path | str:
    """Resolve configurable SQLite WAL path for metered OPD API state."""
    env_path = os.environ.get("VAANISETU_OPD_DB_PATH", "").strip()
    if env_path:
        return env_path
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_STATE_HOME")
        or str(Path.home() / ".local" / "state")
    )
    return Path(base) / "VaaniSetu" / "state" / "vaanisetu_opd_api.db"


def _hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _current_month_key(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(time.time() if ts is None else ts, tz=UTC)
    return dt.strftime("%Y-%m")


def is_safe_webhook_url(endpoint: str) -> bool:
    """Strictly require public HTTPS webhook URLs; block metadata/loopback/RFC1918 (CWE-918)."""
    if not endpoint or len(endpoint) > 1024:
        return False
    try:
        parsed = urlparse(endpoint.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or parsed.username or parsed.password:
        return False
    raw_host = (parsed.hostname or "").strip().lower()
    if not raw_host or raw_host.endswith("."):
        return False
    host = raw_host.strip("[]")
    if (
        host in {"localhost", "metadata.google.internal", "metadata", "0.0.0.0", "::", "::1"}
        or host.endswith((".localhost", ".local", ".internal", ".arpa"))
    ):
        return False
    try:
        raw_ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        raw_ip = None
    if raw_ip is not None:
        return not _is_blocked_outbound_ip(raw_ip, allow_loopback=False)
    try:
        addr_infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    if not addr_infos:
        return False
    for info in addr_infos:
        resolved_raw = str(info[4][0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(resolved_raw)
        except ValueError:
            return False
        if _is_blocked_outbound_ip(resolved_ip, allow_loopback=False):
            return False
    return True


def sign_webhook_payload(
    secret_primary: str,
    payload_bytes: bytes,
    *,
    secret_secondary: str = "",
    timestamp: int | None = None,
) -> tuple[str, int]:
    """Sign webhook payload with rolling dual-secret HMAC-SHA256 header."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    signed_msg = f"{ts}.".encode() + payload_bytes
    sig1 = hmac.new(secret_primary.encode("utf-8"), signed_msg, hashlib.sha256).hexdigest()
    parts = [f"t={ts}", f"v1={sig1}"]
    if secret_secondary.strip():
        sig2 = hmac.new(
            secret_secondary.strip().encode("utf-8"), signed_msg, hashlib.sha256
        ).hexdigest()
        parts.append(f"v2={sig2}")
    return ",".join(parts), ts


def verify_webhook_signature(
    header_value: str,
    payload_bytes: bytes,
    secrets_pool: tuple[str, ...],
    *,
    max_skew_sec: int = 300,
    now_ts: int | None = None,
) -> bool:
    """Verify rolling HMAC-SHA256 webhook signature within replay skew window."""
    if not header_value or not secrets_pool:
        return False
    kv: dict[str, list[str]] = {}
    for part in header_value.split(","):
        k, sep, v = part.strip().partition("=")
        if sep and k and v:
            kv.setdefault(k, []).append(v)
    ts_list = kv.get("t", [])
    if not ts_list or not ts_list[0].isdigit():
        return False
    ts = int(ts_list[0])
    cur = int(time.time()) if now_ts is None else int(now_ts)
    if abs(cur - ts) > max_skew_sec:
        return False
    sigs = kv.get("v1", []) + kv.get("v2", [])
    if not sigs:
        return False
    signed_msg = f"{ts}.".encode() + payload_bytes
    for secret in secrets_pool:
        if not secret:
            continue
        expected = hmac.new(secret.encode("utf-8"), signed_msg, hashlib.sha256).hexdigest()
        if any(hmac.compare_digest(candidate, expected) for candidate in sigs):
            return True
    return False


class OpdApiMeteringStore:
    """Thread-safe SQLite WAL repository for OPD API keys, atomic credits & zero-PHI audits."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        raw = db_path if db_path is not None else resolve_default_opd_db_path()
        self.is_memory = str(raw).strip() == ":memory:"
        self.db_path = ":memory:" if self.is_memory else str(Path(raw))
        self._lock = threading.RLock()
        self._conn_lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = None
        self._local = threading.local()
        self._disk_conns: list[sqlite3.Connection] = []
        if not self.is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        if self.is_memory:
            with self._conn_lock:
                if self._mem_conn is None:
                    self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                    self._mem_conn.row_factory = sqlite3.Row
                return self._mem_conn
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        conn = sqlite3.connect(
            self.db_path,
            timeout=10.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        self._local.conn = conn
        with self._conn_lock:
            self._disk_conns.append(conn)
        return conn

    def close(self) -> None:
        """Close all managed SQLite connections cleanly."""
        with self._lock, self._conn_lock:
            if self._mem_conn is not None:
                self._mem_conn.close()
                self._mem_conn = None
            for conn in self._disk_conns:
                conn.close()
            self._disk_conns.clear()
            self._local = threading.local()

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            if not self.is_memory:
                conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS opd_tenants (
                    tenant_id TEXT PRIMARY KEY,
                    plan TEXT NOT NULL,
                    credits_balance INTEGER NOT NULL DEFAULT 0,
                    monthly_spend_cap_inr REAL NOT NULL DEFAULT 0.0,
                    gstin TEXT NOT NULL DEFAULT '',
                    sac_code TEXT NOT NULL DEFAULT '998314',
                    gst_rate REAL NOT NULL DEFAULT 0.18,
                    webhook_secret_primary TEXT NOT NULL DEFAULT '',
                    webhook_secret_secondary TEXT NOT NULL DEFAULT '',
                    webhook_url TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS opd_api_keys (
                    key_id TEXT PRIMARY KEY,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    tenant_id TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    allowed_cidrs_json TEXT NOT NULL,
                    monthly_cap_inr REAL NOT NULL DEFAULT 0.0,
                    spent_month_inr REAL NOT NULL DEFAULT 0.0,
                    month_key TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES opd_tenants(tenant_id)
                );
                CREATE INDEX IF NOT EXISTS idx_opd_keys_hash ON opd_api_keys(key_hash);
                CREATE TABLE IF NOT EXISTS opd_idempotency_ledger (
                    tenant_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    credits_reserved INTEGER NOT NULL,
                    amount_inr REAL NOT NULL,
                    response_json TEXT NOT NULL DEFAULT '',
                    http_status INTEGER NOT NULL DEFAULT 200,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS opd_batch_jobs (
                    batch_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    item_count INTEGER NOT NULL,
                    completed_count INTEGER NOT NULL DEFAULT 0,
                    webhook_url TEXT NOT NULL DEFAULT '',
                    result_summary_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_opd_batch_tenant
                    ON opd_batch_jobs(tenant_id, batch_id);
                CREATE TABLE IF NOT EXISTS opd_confirmations (
                    confirmation_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    extract_id TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0,
                    confirmed_at REAL NOT NULL DEFAULT 0.0,
                    signature_hmac TEXT NOT NULL DEFAULT '',
                    UNIQUE(tenant_id, extract_id)
                );
                CREATE TABLE IF NOT EXISTS opd_compliance_audit (
                    audit_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    image_sha256 TEXT NOT NULL,
                    credits_charged INTEGER NOT NULL,
                    status_code INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    timestamp_utc TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_opd_audit_tenant_ts
                    ON opd_compliance_audit(tenant_id, created_at);
                """
            )
            if self.is_memory:
                conn.commit()

    def provision_tenant(
        self,
        *,
        tenant_id: str,
        plan: str = "growth",
        credits_balance: int = 20_000,
        monthly_spend_cap_inr: float = 0.0,
        gstin: str = "",
        webhook_url: str = "",
        webhook_secret_primary: str = "",
        webhook_secret_secondary: str = "",
    ) -> dict[str, Any]:
        """Create or update a tenant account with atomic balance and GST metadata."""
        clean_plan = plan if plan in PLAN_UNIT_OVERAGE_INR else "growth"
        if webhook_url and not is_safe_webhook_url(webhook_url):
            raise ValueError("Unsafe webhook_url rejected (SSRF / non-HTTPS guard)")
        now = time.time()
        secret1 = webhook_secret_primary or secrets.token_hex(24)
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO opd_tenants (
                        tenant_id, plan, credits_balance, monthly_spend_cap_inr,
                        gstin, sac_code, gst_rate, webhook_secret_primary,
                        webhook_secret_secondary, webhook_url, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(tenant_id) DO UPDATE SET
                        plan = excluded.plan,
                        credits_balance = excluded.credits_balance,
                        monthly_spend_cap_inr = excluded.monthly_spend_cap_inr,
                        gstin = excluded.gstin,
                        webhook_secret_primary = excluded.webhook_secret_primary,
                        webhook_secret_secondary = excluded.webhook_secret_secondary,
                        webhook_url = excluded.webhook_url
                    """,
                    (
                        tenant_id[:64],
                        clean_plan,
                        max(0, int(credits_balance)),
                        max(0.0, float(monthly_spend_cap_inr)),
                        gstin.strip().upper()[:20],
                        SAC_CODE_AI_SAAS,
                        INDIA_GST_RATE,
                        secret1,
                        webhook_secret_secondary.strip(),
                        webhook_url.strip(),
                        now,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return {
            "tenant_id": tenant_id[:64],
            "plan": clean_plan,
            "credits_balance": max(0, int(credits_balance)),
            "sac_code": SAC_CODE_AI_SAAS,
            "gst_rate": INDIA_GST_RATE,
        }

    def issue_api_key(
        self,
        *,
        tenant_id: str,
        environment: str = "live",
        scopes: tuple[str, ...] | frozenset[str] = tuple(sorted(OPD_SCOPES)),
        allowed_cidrs: tuple[str, ...] = (),
        monthly_cap_inr: float = 0.0,
        ttl_days: int = 90,
    ) -> tuple[str, dict[str, Any]]:
        """Mint a prefix-typed scoped API key storing only its SHA-256 hash."""
        prefix = "vs_test_" if environment == "test" else "vs_live_"
        raw_key = prefix + secrets.token_urlsafe(24)
        key_hash = _hash_api_key(raw_key)
        key_id = "key_" + uuid.uuid4().hex[:16]
        valid_scopes = sorted(s for s in scopes if s in OPD_SCOPES)
        if not valid_scopes:
            raise ValueError("At least one valid OPD scope is required")
        normalized_cidrs = [
            str(ipaddress.ip_network(c.strip(), strict=False)) for c in allowed_cidrs
        ]
        now = time.time()
        expires_at = now + max(1, int(ttl_days)) * 86400.0
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO opd_api_keys (
                        key_id, key_prefix, key_hash, tenant_id, scopes_json,
                        allowed_cidrs_json, monthly_cap_inr, spent_month_inr,
                        month_key, expires_at, revoked, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, 0, ?)
                    """,
                    (
                        key_id,
                        raw_key[:14],
                        key_hash,
                        tenant_id[:64],
                        json.dumps(valid_scopes),
                        json.dumps(normalized_cidrs),
                        max(0.0, float(monthly_cap_inr)),
                        _current_month_key(now),
                        expires_at,
                        now,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return raw_key, {
            "key_id": key_id,
            "key_prefix": raw_key[:14],
            "tenant_id": tenant_id[:64],
            "scopes": valid_scopes,
            "allowed_cidrs": normalized_cidrs,
            "expires_at": expires_at,
        }

    def revoke_api_key(self, *, key_id: str, tenant_id: str) -> bool:
        """Immediately revoke an API key belonging to a tenant."""
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    "UPDATE opd_api_keys SET revoked = 1 WHERE key_id = ? AND tenant_id = ?",
                    (key_id, tenant_id),
                )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def authenticate_key(
        self,
        raw_key: str | None,
        *,
        client_ip: str,
        required_scope: str,
    ) -> AuthenticatedTenantKey:
        """Validate SHA-256 hashed key, rotation expiry, CIDR IP allowlist & scope."""
        if not raw_key or not raw_key.strip().startswith(("vs_live_", "vs_test_")):
            raise OpdAuthError(
                "Valid OPD API key required (vs_live_ or vs_test_).", status_code=401
            )
        cleaned = raw_key.strip()
        candidate_hash = _hash_api_key(cleaned)
        with self._lock:
            conn = self._connect()
            row = conn.execute(
                """
                SELECT k.key_id, k.key_prefix, k.key_hash, k.tenant_id, k.scopes_json,
                       k.allowed_cidrs_json, k.expires_at, k.revoked, t.plan
                FROM opd_api_keys k
                JOIN opd_tenants t ON t.tenant_id = k.tenant_id
                WHERE k.key_hash = ?
                """,
                (candidate_hash,),
            ).fetchone()
        if row is None or not hmac.compare_digest(str(row["key_hash"]), candidate_hash):
            raise OpdAuthError("Invalid OPD API key.", status_code=401)
        if int(row["revoked"]) != 0 or float(row["expires_at"]) <= time.time():
            raise OpdAuthError("OPD API key is revoked or expired.", status_code=401)

        allowed_cidrs = json.loads(str(row["allowed_cidrs_json"]))
        if allowed_cidrs:
            try:
                parsed_ip = ipaddress.ip_address(client_ip.split("%", 1)[0])
            except ValueError as exc:
                raise OpdAuthError("Client IP not permitted for API key.", status_code=403) from exc
            if not any(parsed_ip in ipaddress.ip_network(c, strict=False) for c in allowed_cidrs):
                raise OpdAuthError("Client IP outside key CIDR allowlist.", status_code=403)

        scopes = frozenset(json.loads(str(row["scopes_json"])))
        if required_scope not in scopes:
            raise OpdAuthError(f"API key lacks required scope: {required_scope}", status_code=403)

        plan = str(row["plan"])
        return AuthenticatedTenantKey(
            key_id=str(row["key_id"]),
            tenant_id=str(row["tenant_id"]),
            plan=plan,
            scopes=scopes,
            key_prefix=str(row["key_prefix"]),
            unit_price_inr=PLAN_UNIT_OVERAGE_INR.get(plan, 0.65),
        )

    def reserve_credit(
        self,
        *,
        tenant_id: str,
        key_id: str,
        idempotency_key: str,
        request_hash: str,
        credits_needed: int = 1,
        amount_inr: float = 0.65,
    ) -> ReservationResult:
        """Atomically reserve credits inside BEGIN IMMEDIATE, enforcing idempotency (CWE-362)."""
        idem = idempotency_key.strip()[:128]
        if not idem:
            raise OpdBillingError("Idempotency-Key header is required.", status_code=400)
        needed = max(1, int(credits_needed))
        charge_inr = round(max(0.0, float(amount_inr)), 4)
        cur_month = _current_month_key()
        now = time.time()

        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    """
                    SELECT request_hash, status, response_json, http_status
                    FROM opd_idempotency_ledger
                    WHERE tenant_id = ? AND idempotency_key = ?
                    """,
                    (tenant_id, idem),
                ).fetchone()
                t_row = conn.execute(
                    "SELECT credits_balance, monthly_spend_cap_inr "
                    "FROM opd_tenants WHERE tenant_id = ?",
                    (tenant_id,),
                ).fetchone()
                if t_row is None:
                    conn.execute("ROLLBACK")
                    raise OpdBillingError("Tenant account not found.", status_code=404)
                balance = int(t_row["credits_balance"])

                if existing is not None:
                    if str(existing["request_hash"]) != request_hash:
                        conn.execute("ROLLBACK")
                        raise OpdBillingError(
                            "Idempotency-Key already used with a different payload.",
                            status_code=409,
                        )
                    st = str(existing["status"])
                    if st == "committed":
                        conn.execute("COMMIT")
                        payload = json.loads(str(existing["response_json"]) or "{}")
                        return ReservationResult(
                            replayed=True,
                            credits_remaining=balance,
                            response_payload=payload,
                            http_status=int(existing["http_status"]),
                        )
                    if st == "reserved":
                        conn.execute("ROLLBACK")
                        raise OpdBillingError(
                            "Concurrent request with identical Idempotency-Key is still running.",
                            status_code=409,
                        )

                k_row = conn.execute(
                    "SELECT monthly_cap_inr, spent_month_inr, month_key "
                    "FROM opd_api_keys WHERE key_id = ?",
                    (key_id,),
                ).fetchone()
                if k_row is None:
                    conn.execute("ROLLBACK")
                    raise OpdAuthError(
                        "API key missing during billing reservation.", status_code=401
                    )

                key_spent = (
                    float(k_row["spent_month_inr"])
                    if str(k_row["month_key"]) == cur_month
                    else 0.0
                )
                key_cap = float(k_row["monthly_cap_inr"])
                if key_cap > 0.0 and (key_spent + charge_inr) > key_cap + 1e-6:
                    conn.execute("ROLLBACK")
                    raise OpdBillingError(
                        "Per-key monthly spend hard cap exceeded.", status_code=402
                    )
                if balance < needed:
                    conn.execute("ROLLBACK")
                    raise OpdBillingError(
                        "Insufficient OPD API credits. Top up balance or upgrade tier.",
                        status_code=402,
                    )

                new_balance = balance - needed
                conn.execute(
                    "UPDATE opd_tenants SET credits_balance = ? WHERE tenant_id = ?",
                    (new_balance, tenant_id),
                )
                conn.execute(
                    """
                    UPDATE opd_api_keys
                    SET spent_month_inr = ?, month_key = ?
                    WHERE key_id = ?
                    """,
                    (round(key_spent + charge_inr, 4), cur_month, key_id),
                )
                conn.execute(
                    """
                    INSERT INTO opd_idempotency_ledger (
                        tenant_id, idempotency_key, request_hash, status,
                        credits_reserved, amount_inr, response_json, http_status, created_at
                    ) VALUES (?, ?, ?, 'reserved', ?, ?, '', 200, ?)
                    ON CONFLICT(tenant_id, idempotency_key) DO UPDATE SET
                        status = 'reserved',
                        credits_reserved = excluded.credits_reserved,
                        amount_inr = excluded.amount_inr,
                        response_json = '',
                        created_at = excluded.created_at
                    """,
                    (tenant_id, idem, request_hash, needed, charge_inr, now),
                )
                conn.execute("COMMIT")
                return ReservationResult(replayed=False, credits_remaining=new_balance)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def commit_credit(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        response_payload: dict[str, Any],
        http_status: int = 200,
    ) -> None:
        """Finalize idempotent reservation with sanitized response payload."""
        idem = idempotency_key.strip()[:128]
        encoded = json.dumps(response_payload, ensure_ascii=False)
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE opd_idempotency_ledger
                    SET status = 'committed', response_json = ?, http_status = ?
                    WHERE tenant_id = ? AND idempotency_key = ? AND status = 'reserved'
                    """,
                    (encoded, int(http_status), tenant_id, idem),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def refund_credit(self, *, tenant_id: str, key_id: str, idempotency_key: str) -> bool:
        """Atomically refund a reserved credit on failure/unreadable fast-reject."""
        idem = idempotency_key.strip()[:128]
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """
                    SELECT status, credits_reserved, amount_inr
                    FROM opd_idempotency_ledger
                    WHERE tenant_id = ? AND idempotency_key = ?
                    """,
                    (tenant_id, idem),
                ).fetchone()
                if row is None or str(row["status"]) != "reserved":
                    conn.execute("COMMIT")
                    return False
                credits_back = int(row["credits_reserved"])
                inr_back = float(row["amount_inr"])
                conn.execute(
                    "UPDATE opd_tenants SET credits_balance = credits_balance + ? "
                    "WHERE tenant_id = ?",
                    (credits_back, tenant_id),
                )
                conn.execute(
                    """
                    UPDATE opd_api_keys
                    SET spent_month_inr = MAX(0.0, spent_month_inr - ?)
                    WHERE key_id = ?
                    """,
                    (inr_back, key_id),
                )
                conn.execute(
                    """
                    UPDATE opd_idempotency_ledger
                    SET status = 'refunded'
                    WHERE tenant_id = ? AND idempotency_key = ?
                    """,
                    (tenant_id, idem),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_credits_balance(self, tenant_id: str) -> int:
        with self._lock:
            conn = self._connect()
            row = conn.execute(
                "SELECT credits_balance FROM opd_tenants WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
            return int(row["credits_balance"]) if row is not None else 0

    def create_batch_job(
        self,
        *,
        tenant_id: str,
        item_count: int,
        webhook_url: str = "",
    ) -> str:
        """Create a 128-bit random UUID batch job strictly bound to tenant_id."""
        batch_id = uuid.uuid4().hex
        now = time.time()
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO opd_batch_jobs (
                        batch_id, tenant_id, status, item_count, completed_count,
                        webhook_url, result_summary_json, created_at, updated_at
                    ) VALUES (?, ?, 'queued', ?, 0, ?, '{}', ?, ?)
                    """,
                    (batch_id, tenant_id, int(item_count), webhook_url.strip(), now, now),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return batch_id

    def complete_batch_job(
        self,
        *,
        batch_id: str,
        tenant_id: str,
        status: str,
        completed_count: int,
        result_summary: dict[str, Any],
    ) -> dict[str, str]:
        """Update batch job status and return tenant webhook signing secrets if configured."""
        now = time.time()
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE opd_batch_jobs
                    SET status = ?, completed_count = ?, result_summary_json = ?, updated_at = ?
                    WHERE batch_id = ? AND tenant_id = ?
                    """,
                    (
                        status[:32],
                        int(completed_count),
                        json.dumps(result_summary, ensure_ascii=False),
                        now,
                        batch_id,
                        tenant_id,
                    ),
                )
                t_row = conn.execute(
                    """
                    SELECT webhook_secret_primary, webhook_secret_secondary
                    FROM opd_tenants WHERE tenant_id = ?
                    """,
                    (tenant_id,),
                ).fetchone()
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return {
            "primary": str(t_row["webhook_secret_primary"]) if t_row else "",
            "secondary": str(t_row["webhook_secret_secondary"]) if t_row else "",
        }

    def get_batch_job(self, *, batch_id: str, tenant_id: str) -> dict[str, Any] | None:
        """Fetch batch status strictly scoped to tenant_id (BOLA / CWE-639 protection)."""
        with self._lock:
            conn = self._connect()
            row = conn.execute(
                """
                SELECT batch_id, tenant_id, status, item_count, completed_count,
                       result_summary_json, created_at, updated_at
                FROM opd_batch_jobs
                WHERE batch_id = ? AND tenant_id = ?
                """,
                (batch_id.strip(), tenant_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "batch_id": str(row["batch_id"]),
            "tenant_id": str(row["tenant_id"]),
            "status": str(row["status"]),
            "item_count": int(row["item_count"]),
            "completed_count": int(row["completed_count"]),
            "summary": json.loads(str(row["result_summary_json"]) or "{}"),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def record_extract_state(
        self,
        *,
        extract_id: str,
        tenant_id: str,
        payload_sha256: str,
    ) -> None:
        """Persist non-PHI cryptographic extract state for confirmation gating."""
        cid = "conf_" + uuid.uuid4().hex[:16]
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO opd_confirmations (
                        confirmation_id, tenant_id, extract_id, payload_sha256,
                        confirmed, confirmed_at, signature_hmac
                    ) VALUES (?, ?, ?, ?, 0, 0.0, '')
                    ON CONFLICT(tenant_id, extract_id) DO NOTHING
                    """,
                    (cid, tenant_id, extract_id, payload_sha256),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def confirm_extract(
        self,
        *,
        extract_id: str,
        tenant_id: str,
        payload_sha256: str,
    ) -> dict[str, Any] | None:
        """Record pharmacist confirmation and return tamper-evident HMAC receipt."""
        now = time.time()
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """
                    SELECT confirmation_id FROM opd_confirmations
                    WHERE tenant_id = ? AND extract_id = ?
                    """,
                    (tenant_id, extract_id),
                ).fetchone()
                t_row = conn.execute(
                    "SELECT webhook_secret_primary FROM opd_tenants WHERE tenant_id = ?",
                    (tenant_id,),
                ).fetchone()
                if row is None or t_row is None:
                    conn.execute("ROLLBACK")
                    return None
                secret = str(t_row["webhook_secret_primary"] or "vaanisetu-receipt-key")
                msg = f"{tenant_id}:{extract_id}:{payload_sha256}:{int(now)}".encode()
                sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
                conn.execute(
                    """
                    UPDATE opd_confirmations
                    SET confirmed = 1, confirmed_at = ?, payload_sha256 = ?, signature_hmac = ?
                    WHERE tenant_id = ? AND extract_id = ?
                    """,
                    (now, payload_sha256, sig, tenant_id, extract_id),
                )
                conn.execute("COMMIT")
                return {
                    "confirmation_id": str(row["confirmation_id"]),
                    "extract_id": extract_id,
                    "confirmed_at_utc": datetime.fromtimestamp(now, tz=UTC).isoformat(),
                    "receipt_sha256": payload_sha256,
                    "receipt_signature": sig,
                }
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def is_extract_confirmed(self, *, extract_id: str, tenant_id: str) -> bool:
        """Verify strictly that a pharmacist confirmed the extract before /speak."""
        with self._lock:
            conn = self._connect()
            row = conn.execute(
                """
                SELECT confirmed FROM opd_confirmations
                WHERE tenant_id = ? AND extract_id = ?
                """,
                (tenant_id, extract_id),
            ).fetchone()
        return bool(row is not None and int(row["confirmed"]) == 1)

    def log_compliance_audit(
        self,
        *,
        request_id: str,
        tenant_id: str,
        endpoint: str,
        image_sha256: str,
        credits_charged: int,
        status_code: int,
        latency_ms: float,
    ) -> None:
        """Record ZERO-PHI operational audit receipt (180-day CERT-In / 1-yr DPDP safe)."""
        now = time.time()
        cutoff = now - (AUDIT_RETENTION_DAYS * 86400.0)
        ts_utc = datetime.fromtimestamp(now, tz=UTC).isoformat()
        audit_id = uuid.uuid4().hex
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM opd_compliance_audit WHERE created_at < ?", (cutoff,))
                conn.execute(
                    """
                    INSERT INTO opd_compliance_audit (
                        audit_id, request_id, tenant_id, endpoint, image_sha256,
                        credits_charged, status_code, latency_ms, timestamp_utc, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        audit_id,
                        request_id[:64],
                        tenant_id[:64],
                        endpoint[:64],
                        image_sha256[:64],
                        int(credits_charged),
                        int(status_code),
                        round(float(latency_ms), 2),
                        ts_utc,
                        now,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def list_compliance_audits(self, tenant_id: str, *, limit: int = 25) -> list[dict[str, Any]]:
        """Return metadata-only audit log rows for a tenant (never contains PHI)."""
        with self._lock:
            conn = self._connect()
            rows = conn.execute(
                """
                SELECT audit_id, request_id, tenant_id, endpoint, image_sha256,
                       credits_charged, status_code, latency_ms, timestamp_utc
                FROM opd_compliance_audit
                WHERE tenant_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (tenant_id, max(1, min(100, int(limit)))),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_billing_summary(self, tenant_id: str) -> dict[str, Any] | None:
        """Return Indian B2B GST invoice summary (SAC 998314, 18% GST) for tenant."""
        cur_month = _current_month_key()
        with self._lock:
            conn = self._connect()
            t_row = conn.execute(
                """
                SELECT tenant_id, plan, credits_balance, monthly_spend_cap_inr,
                       gstin, sac_code, gst_rate
                FROM opd_tenants WHERE tenant_id = ?
                """,
                (tenant_id,),
            ).fetchone()
            if t_row is None:
                return None
            usage_row = conn.execute(
                """
                SELECT COALESCE(SUM(spent_month_inr), 0.0) AS usage_inr
                FROM opd_api_keys
                WHERE tenant_id = ? AND month_key = ?
                """,
                (tenant_id, cur_month),
            ).fetchone()
            audit_row = conn.execute(
                "SELECT COUNT(*) AS n FROM opd_compliance_audit WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()

        plan = str(t_row["plan"])
        tier_meta = next((t for t in OPD_PRICING_TIERS if t["plan"] == plan), OPD_PRICING_TIERS[1])
        base_inr = float(tier_meta["monthly_base_inr"])
        usage_inr = float(usage_row["usage_inr"]) if usage_row is not None else 0.0
        subtotal_inr = round(base_inr + usage_inr, 2)
        gst_rate = float(t_row["gst_rate"])
        gst_inr = round(subtotal_inr * gst_rate, 2)
        total_inr = round(subtotal_inr + gst_inr, 2)
        return {
            "tenant_id": str(t_row["tenant_id"]),
            "plan": plan,
            "month": cur_month,
            "credits_remaining": int(t_row["credits_balance"]),
            "monthly_spend_cap_inr": float(t_row["monthly_spend_cap_inr"]),
            "gstin": str(t_row["gstin"]),
            "sac_code": str(t_row["sac_code"]),
            "gst_rate": gst_rate,
            "base_fee_inr": base_inr,
            "metered_usage_inr": round(usage_inr, 2),
            "subtotal_inr": subtotal_inr,
            "gst_amount_inr": gst_inr,
            "total_payable_inr": total_inr,
            "audit_events_retained": int(audit_row["n"]) if audit_row is not None else 0,
            "bytes_raw_phi_stored": 0,
        }
