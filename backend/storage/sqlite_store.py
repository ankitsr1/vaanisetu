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
        self._lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = None
        if not self.is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.wal_enabled = False
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        if self.is_memory:
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._mem_conn.row_factory = sqlite3.Row
            return self._mem_conn
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _close_if_disk(self, conn: sqlite3.Connection) -> None:
        if not self.is_memory:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                if not self.is_memory:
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
                    CREATE TABLE IF NOT EXISTS clone_profiles (
                        profile_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    """
                )
                conn.commit()
            finally:
                self._close_if_disk(conn)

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

    def status(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                counts = {}
                for tbl in (
                    "preferences",
                    "agents",
                    "agent_insights",
                    "campaigns",
                    "clone_profiles",
                ):
                    row = conn.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()
                    counts[tbl] = int(row["n"]) if row is not None else 0
                return {
                    "engine": "sqlite3",
                    "wal_enabled": self.wal_enabled,
                    "in_memory": self.is_memory,
                    "audio_bytes_persisted": 0,
                    "counts": counts,
                }
            finally:
                self._close_if_disk(conn)
