from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

DEFAULT_TTLS: dict[str, int] = {
    "channels.list": 1800,
    "videos.list": 600,
    "playlistItems.list": 600,
    "playlists.list": 600,
    "commentThreads.list": 300,
    "analytics.query": 21600,
    "search.list": 3600,
    "transcripts.fetch": 86400,
}


class ResponseCache:
    """SQLite-backed TTL response cache with resource-level invalidation."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key TEXT PRIMARY KEY,
                    profile_slug TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT,
                    etag TEXT,
                    payload_json TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cache_resource ON api_cache(profile_slug, resource_type, resource_id)"
            )

    @staticmethod
    def make_key(profile_slug: str, operation: str, params: dict[str, Any]) -> str:
        canonical = json.dumps(
            {"profile": profile_slug, "op": operation, "params": params},
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get(
        self,
        profile_slug: str,
        operation: str,
        params: dict[str, Any],
        *,
        now: float | None = None,
    ) -> Any | None:
        key = self.make_key(profile_slug, operation, params)
        ts = now if now is not None else time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM api_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            payload_json, expires_at = row
            if ts >= float(expires_at):
                conn.execute("DELETE FROM api_cache WHERE cache_key = ?", (key,))
                return None
            return json.loads(payload_json)

    def set(
        self,
        profile_slug: str,
        operation: str,
        params: dict[str, Any],
        *,
        resource_type: str,
        payload: Any,
        resource_id: str | None = None,
        etag: str | None = None,
        ttl_seconds: int | None = None,
        now: float | None = None,
    ) -> None:
        key = self.make_key(profile_slug, operation, params)
        ttl = ttl_seconds if ttl_seconds is not None else DEFAULT_TTLS.get(operation, 300)
        ts = now if now is not None else time.time()
        expires_at = ts + ttl
        payload_json = json.dumps(payload, ensure_ascii=False, default=str)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_cache
                (cache_key, profile_slug, resource_type, resource_id, etag, payload_json, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (key, profile_slug, resource_type, resource_id, etag, payload_json, expires_at),
            )

    def invalidate(
        self,
        profile_slug: str,
        *,
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> int:
        with self._connect() as conn:
            if resource_id and resource_type:
                cur = conn.execute(
                    "DELETE FROM api_cache WHERE profile_slug = ? AND resource_type = ? AND resource_id = ?",
                    (profile_slug, resource_type, resource_id),
                )
            elif resource_id:
                cur = conn.execute(
                    "DELETE FROM api_cache WHERE profile_slug = ? AND resource_id = ?",
                    (profile_slug, resource_id),
                )
            elif resource_type:
                cur = conn.execute(
                    "DELETE FROM api_cache WHERE profile_slug = ? AND resource_type = ?",
                    (profile_slug, resource_type),
                )
            else:
                cur = conn.execute("DELETE FROM api_cache WHERE profile_slug = ?", (profile_slug,))
            return int(cur.rowcount)

    def prune_expired(self, *, now: float | None = None) -> int:
        ts = now if now is not None else time.time()
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM api_cache WHERE expires_at <= ?", (ts,))
            return int(cur.rowcount)
