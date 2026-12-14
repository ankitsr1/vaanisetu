"""SQLite WAL state persistence for VaaniSetu metadata (DPDP zero-disk-audio compliant).

Persists preferences, voice agents & versions, execution insights, campaign summaries,
and DPDP-consented clone profile metadata cleanly across server restarts without ever
storing raw waveform / audio blobs on disk.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


def resolve_default_state_db_path() -> Path | str:
    """Resolve configurable SQLite state path outside or inside local user state."""
    env_path = os.environ.get("VAANISETU_STATE_DB_PATH", "").strip()
    if env_path:
        return env_path
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_STATE_HOME")
        or str(Path.home() / ".local" / "state")
    )
    return Path(base) / "VaaniSetu" / "state" / "vaanisetu_state.db"


class VaaniStateStore:
    """Thread-safe SQLite WAL repository storing JSON metadata with 0 B raw audio."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        raw = db_path if db_path is not None else resolve_default_state_db_path()
        self.is_memory = str(raw).strip() == ":memory:"
        self.db_path = ":memory:" if self.is_memory else str(Path(raw))
        self._lock = threading.RLock()
        self._conn_lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = None
        self._local = threading.local()
        self._disk_conns: list[sqlite3.Connection] = []
        self._counts_lock = threading.Lock()
        self._cached_counts: dict[str, int] = {
            "preferences": 0,
            "agents": 0,
            "agent_insights": 0,
            "campaigns": 0,
            "clone_profiles": 0,
        }
        self._partner_leads_count = 0
        self._monitoring_issues_count = 0
        if not self.is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.wal_enabled = False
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
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        self._local.conn = conn
        with self._conn_lock:
            self._disk_conns.append(conn)
        return conn

    def _close_if_disk(self, conn: sqlite3.Connection) -> None:
        _ = conn

    def __enter__(self) -> VaaniStateStore:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close all tracked SQLite connections cleanly."""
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
            try:
                if not self.is_memory:
                    conn.execute("PRAGMA journal_mode=WAL;")
                    mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
                    self.wal_enabled = (
                        str(mode_row[0]).lower() == "wal" if mode_row is not None else False
                    )
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS preferences (
                        client_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS agents (
                        agent_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS agent_insights (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        agent_id TEXT NOT NULL,
                        execution_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        UNIQUE(agent_id, execution_id)
                    );
                    CREATE TABLE IF NOT EXISTS campaigns (
                        campaign_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS recovery_attempts (
                        borrower_key TEXT NOT NULL,
                        day TEXT NOT NULL,
                        expires_at REAL NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS recovery_borrower_day
                        ON recovery_attempts(borrower_key, day);
                    CREATE INDEX IF NOT EXISTS recovery_attempt_expiration
                        ON recovery_attempts(expires_at);
                    CREATE TABLE IF NOT EXISTS telephony_opt_outs (
                        borrower_key TEXT PRIMARY KEY
                    );
                    CREATE TABLE IF NOT EXISTS clone_profiles (
                        profile_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS partner_leads (
                        lead_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS monitoring_issues (
                        issue_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS pipeline_checkpoints (
                        checkpoint_id TEXT PRIMARY KEY,
                        graph_kind TEXT NOT NULL,
                        node_id TEXT NOT NULL,
                        attempt INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        meta_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS telephony_rate_limits (
                        bucket TEXT PRIMARY KEY,
                        window_start REAL NOT NULL,
                        count INTEGER NOT NULL
                    );
                    """
                )
                conn.commit()
                self._refresh_cached_counts(conn)
            finally:
                self._close_if_disk(conn)

    def _refresh_cached_counts(self, conn: sqlite3.Connection) -> dict[str, int]:
        counts: dict[str, int] = {}
        count_queries = (
            ("preferences", "SELECT COUNT(*) AS n FROM preferences"),
            ("agents", "SELECT COUNT(*) AS n FROM agents"),
            ("agent_insights", "SELECT COUNT(*) AS n FROM agent_insights"),
            ("campaigns", "SELECT COUNT(*) AS n FROM campaigns"),
            ("clone_profiles", "SELECT COUNT(*) AS n FROM clone_profiles"),
        )
        for tbl, stmt in count_queries:
            row = conn.execute(stmt).fetchone()
            counts[tbl] = int(row["n"]) if row is not None else 0
        prow = conn.execute("SELECT COUNT(*) AS n FROM partner_leads").fetchone()
        mrow = conn.execute("SELECT COUNT(*) AS n FROM monitoring_issues").fetchone()
        with self._counts_lock:
            self._cached_counts = dict(counts)
            self._partner_leads_count = int(prow["n"]) if prow is not None else 0
            self._monitoring_issues_count = int(mrow["n"]) if mrow is not None else 0
        return counts

    # --- Preferences ---
    def get_preference(self, client_id: str) -> dict[str, Any] | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json FROM preferences WHERE client_id = ?", (client_id,)
                ).fetchone()
                return json.loads(row["payload_json"]) if row is not None else None
            finally:
                self._close_if_disk(conn)

    def put_preference(self, client_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO preferences (client_id, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(client_id) DO UPDATE SET
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        client_id,
                        json.dumps(payload, ensure_ascii=False),
                        str(payload.get("updated_at", "")),
                    ),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    # --- Voice Agents & Execution Insights ---
    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM agents ORDER BY updated_at ASC"
                ).fetchall()
                out: list[dict[str, Any]] = []
                for row in rows:
                    item = json.loads(row["payload_json"])
                    # Re-key integer version dict keys preserved through JSON serialization.
                    raw_versions = item.get("versions") or {}
                    item["versions"] = {int(k): v for k, v in raw_versions.items()}
                    out.append(item)
                return out
            finally:
                self._close_if_disk(conn)

    def save_agent(self, agent_record: dict[str, Any]) -> None:
        aid = str(agent_record["agent_id"])
        updated = float(agent_record.get("updated_at") or time.time())
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO agents (agent_id, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(agent_id) DO UPDATE SET
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (aid, json.dumps(agent_record, ensure_ascii=False), updated),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    def delete_agent(self, agent_id: str) -> bool:
        """Delete a custom voice agent and its telemetry rows from SQLite."""
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM agents WHERE agent_id = ?", (agent_id,))
                conn.execute("DELETE FROM agent_insights WHERE agent_id = ?", (agent_id,))
                conn.commit()
                return cur.rowcount > 0
            finally:
                self._close_if_disk(conn)

    def deduplicate_agents(
        self, protected_ids: set[str] | frozenset[str] = frozenset()
    ) -> int:
        """Remove duplicate custom drafts while keeping newest row per signature."""
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT agent_id, payload_json FROM agents ORDER BY updated_at DESC"
                ).fetchall()
                seen_sigs: set[tuple[str, str, str]] = set()
                dup_ids: list[str] = []
                for row in rows:
                    aid = str(row["agent_id"])
                    if aid in protected_ids:
                        continue
                    payload = json.loads(row["payload_json"])
                    name = " ".join(str(payload.get("name", "")).lower().split())
                    prompt = " ".join(str(payload.get("system_prompt", "")).lower().split())
                    lang = str(payload.get("default_language", "hi")).strip().lower()
                    sig = (name, prompt, lang)
                    if sig in seen_sigs:
                        dup_ids.append(aid)
                    else:
                        seen_sigs.add(sig)
                for did in dup_ids:
                    conn.execute("DELETE FROM agents WHERE agent_id = ?", (did,))
                    conn.execute("DELETE FROM agent_insights WHERE agent_id = ?", (did,))
                if dup_ids:
                    conn.commit()
                return len(dup_ids)
            finally:
                self._close_if_disk(conn)

    def append_insight(self, agent_id: str, execution: dict[str, Any]) -> None:
        ex_id = str(execution.get("execution_id") or "")
        if not ex_id:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO agent_insights (agent_id, execution_id, payload_json, created_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(agent_id, execution_id) DO UPDATE SET
                        payload_json=excluded.payload_json,
                        created_at=excluded.created_at
                    """,
                    (agent_id, ex_id, json.dumps(execution, ensure_ascii=False), time.time()),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    def list_insights(self, agent_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM agent_insights
                    WHERE agent_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (agent_id, limit),
                ).fetchall()
                return [json.loads(r["payload_json"]) for r in reversed(rows)]
            finally:
                self._close_if_disk(conn)

    # --- Campaigns (strictly masked phone rows, 0 raw PII phone numbers) ---
    def reserve_recovery_attempt(
        self, borrower_key: str, day: str, week_start: str, week_end: str,
        now: float, expires_at: float,
    ) -> bool:
        with self._lock:
            conn = self._connect()
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('DELETE FROM recovery_attempts WHERE expires_at <= ?', (now,))
                daily, weekly = conn.execute(
                    "SELECT COUNT(CASE WHEN day=? THEN 1 END), COUNT(*) FROM recovery_attempts "
                    "WHERE borrower_key=? AND day>=? AND day<?",
                    (day, borrower_key, week_start, week_end),
                ).fetchone()
                if daily >= 3 or weekly >= 10:
                    return False
                conn.execute(
                    "INSERT INTO recovery_attempts VALUES (?, ?, ?)",
                    (borrower_key, day, expires_at),
                )
                return True

    def record_telephony_opt_out(self, borrower_key: str) -> None:
        with self._lock:
            conn = self._connect()
            with conn:
                conn.execute('INSERT OR IGNORE INTO telephony_opt_outs VALUES (?)', (borrower_key,))

    def has_telephony_opt_out(self, borrower_key: str) -> bool:
        with self._lock:
            return self._connect().execute(
                'SELECT 1 FROM telephony_opt_outs WHERE borrower_key=?', (borrower_key,),
            ).fetchone() is not None

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM campaigns ORDER BY updated_at ASC"
                ).fetchall()
                return [json.loads(r["payload_json"]) for r in rows]
            finally:
                self._close_if_disk(conn)

    def save_campaign(self, campaign: dict[str, Any]) -> None:
        cid = str(campaign["campaign_id"])
        sanitized_rows = [
            {k: v for k, v in row.items() if k != "phone_raw"}
            for row in (campaign.get("executions") or [])
        ]
        safe_payload = {
            **campaign,
            "executions": sanitized_rows,
        }
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO campaigns (campaign_id, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(campaign_id) DO UPDATE SET
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (cid, json.dumps(safe_payload, ensure_ascii=False), time.time()),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    # --- DPDP Clone Profiles (metadata only, 0 B audio) ---
    def list_clone_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM clone_profiles ORDER BY created_at ASC"
                ).fetchall()
                return [json.loads(r["payload_json"]) for r in rows]
            finally:
                self._close_if_disk(conn)

    def save_clone_profile(self, entry: dict[str, Any]) -> None:
        pid = str(entry["profile_id"])
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO clone_profiles (profile_id, payload_json, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(profile_id) DO UPDATE SET
                        payload_json=excluded.payload_json
                    """,
                    (pid, json.dumps(entry, ensure_ascii=False), time.time()),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    # --- Partner Program Leads (capped at 500 metadata records) ---
    def list_partner_leads(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM partner_leads ORDER BY created_at DESC"
                ).fetchall()
                return [json.loads(r["payload_json"]) for r in rows]
            finally:
                self._close_if_disk(conn)

    def save_partner_lead(self, entry: dict[str, Any], *, max_leads: int = 500) -> None:
        lid = str(entry["lead_id"])
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT 1 FROM partner_leads WHERE lead_id = ?", (lid,)
                ).fetchone()
                if existing is None:
                    row = conn.execute("SELECT COUNT(*) AS n FROM partner_leads").fetchone()
                    count = int(row["n"]) if row is not None else 0
                    if count >= max_leads:
                        raise ValueError(
                            f"Partner lead intake queue reached maximum capacity ({max_leads})."
                        )
                conn.execute(
                    """
                    INSERT INTO partner_leads (lead_id, payload_json, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(lead_id) DO UPDATE SET
                        payload_json=excluded.payload_json
                    """,
                    (lid, json.dumps(entry, ensure_ascii=False), time.time()),
                )
                conn.commit()
                self._refresh_cached_counts(conn)
            finally:
                self._close_if_disk(conn)

    # --- Agent Monitoring Issues (SQLite WAL, capped at 250 rows via LRU eviction) ---
    def list_monitoring_issues(self, *, limit: int = 250) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM monitoring_issues
                    ORDER BY updated_at DESC LIMIT ?
                    """,
                    (max(1, min(250, int(limit))),),
                ).fetchall()
                return [json.loads(r["payload_json"]) for r in rows]
            finally:
                self._close_if_disk(conn)

    def save_monitoring_issue(
        self, issue: dict[str, Any], *, max_rows: int = 250
    ) -> None:
        iid = str(issue["issue_id"])
        cap = max(1, min(250, int(max_rows)))
        now_ts = time.time()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO monitoring_issues (issue_id, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(issue_id) DO UPDATE SET
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (iid, json.dumps(issue, ensure_ascii=False), now_ts),
                )
                # Enforce LRU eviction at max_rows cap
                conn.execute(
                    """
                    DELETE FROM monitoring_issues
                    WHERE issue_id IN (
                        SELECT issue_id FROM monitoring_issues
                        ORDER BY updated_at DESC, rowid DESC
                        LIMIT -1 OFFSET ?
                    )
                    """,
                    (cap,),
                )
                conn.commit()
                self._refresh_cached_counts(conn)
            finally:
                self._close_if_disk(conn)

    def save_pipeline_checkpoint(
        self,
        checkpoint_id: str,
        *,
        graph_kind: str,
        node_id: str,
        attempt: int = 1,
        status: str = "completed",
        meta: dict[str, Any] | None = None,
        max_rows: int = 500,
    ) -> None:
        """Persist bounded graph-execution step metadata in SQLite WAL (0 B raw media/PII)."""
        cid = str(checkpoint_id or "").strip()[:120]
        if not cid:
            raise ValueError("checkpoint_id cannot be empty.")
        cap = max(1, min(500, int(max_rows)))
        now_ts = time.time()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO pipeline_checkpoints (
                        checkpoint_id, graph_kind, node_id, attempt, status, meta_json, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(checkpoint_id) DO UPDATE SET
                        graph_kind=excluded.graph_kind,
                        node_id=excluded.node_id,
                        attempt=excluded.attempt,
                        status=excluded.status,
                        meta_json=excluded.meta_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        cid,
                        str(graph_kind)[:64],
                        str(node_id)[:64],
                        max(1, int(attempt)),
                        str(status)[:32],
                        json.dumps(meta or {}, ensure_ascii=False)[:4096],
                        now_ts,
                    ),
                )
                conn.execute(
                    """
                    DELETE FROM pipeline_checkpoints
                    WHERE checkpoint_id IN (
                        SELECT checkpoint_id FROM pipeline_checkpoints
                        ORDER BY updated_at DESC, rowid DESC
                        LIMIT -1 OFFSET ?
                    )
                    """,
                    (cap,),
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

    def get_pipeline_checkpoint(self, checkpoint_id: str) -> dict[str, Any] | None:
        """Retrieve a stored bounded workflow checkpoint record by ID."""
        cid = str(checkpoint_id or "").strip()
        if not cid:
            return None
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT checkpoint_id, graph_kind, node_id, attempt,
                           status, meta_json, updated_at
                    FROM pipeline_checkpoints
                    WHERE checkpoint_id = ?
                    """,
                    (cid,),
                ).fetchone()
                if row is None:
                    return None
                return {
                    "checkpoint_id": str(row["checkpoint_id"]),
                    "graph_kind": str(row["graph_kind"]),
                    "node_id": str(row["node_id"]),
                    "attempt": int(row["attempt"]),
                    "status": str(row["status"]),
                    "meta": json.loads(row["meta_json"]),
                    "updated_at": float(row["updated_at"]),
                }
            finally:
                self._close_if_disk(conn)

    def consume_rate_limit(
        self,
        bucket: str,
        *,
        max_requests: int,
        window_seconds: float,
        now: float | None = None,
    ) -> bool:
        """Atomically consume one slot in a SQLite WAL sliding bucket (CWE-770 guard)."""
        key = str(bucket or "").strip()[:128]
        if not key or max_requests <= 0 or window_seconds <= 0:
            return False
        ts = time.time() if now is None else float(now)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "DELETE FROM telephony_rate_limits WHERE (? - window_start) >= ?",
                    (ts, float(window_seconds) * 2.0),
                )
                row = conn.execute(
                    "SELECT window_start, count FROM telephony_rate_limits WHERE bucket = ?",
                    (key,),
                ).fetchone()
                if row is None or (ts - float(row["window_start"])) >= window_seconds:
                    conn.execute(
                        """
                        INSERT INTO telephony_rate_limits (bucket, window_start, count)
                        VALUES (?, ?, 1)
                        ON CONFLICT(bucket) DO UPDATE SET
                            window_start = excluded.window_start,
                            count = 1
                        """,
                        (key, ts),
                    )
                    conn.commit()
                    return True
                cur_count = int(row["count"])
                if cur_count >= max_requests:
                    conn.commit()
                    return False
                conn.execute(
                    "UPDATE telephony_rate_limits SET count = ? WHERE bucket = ?",
                    (cur_count + 1, key),
                )
                conn.commit()
                return True
            finally:
                self._close_if_disk(conn)

    def status_fast(self) -> dict[str, Any]:
        """Return an O(1) in-memory status snapshot without querying SQLite."""
        with self._counts_lock:
            counts = dict(self._cached_counts)
            mon_count = int(self._monitoring_issues_count)
        return {
            "engine": "sqlite3",
            "wal_enabled": self.wal_enabled,
            "in_memory": self.is_memory,
            "audio_bytes_persisted": 0,
            "counts": counts,
            "monitoring_issues": mon_count,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                counts = self._refresh_cached_counts(conn)
                return {
                    "engine": "sqlite3",
                    "wal_enabled": self.wal_enabled,
                    "in_memory": self.is_memory,
                    "audio_bytes_persisted": 0,
                    "counts": counts,
                    "monitoring_issues": int(self._monitoring_issues_count),
                }
            finally:
                self._close_if_disk(conn)
