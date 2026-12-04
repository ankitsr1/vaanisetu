"""Durable lightweight metadata persistence (SQLite WAL mode, 0 B audio persisted)."""

from backend.storage.sqlite_store import VaaniStateStore

__all__ = ["VaaniStateStore"]
