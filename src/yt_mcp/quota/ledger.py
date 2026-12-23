from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class _FallbackPacificTZ(tzinfo):
    """DST-aware US Pacific timezone fallback when system tzdata is unavailable."""

    @staticmethod
    def _nth_sunday(year: int, month: int, n: int) -> datetime:
        d = datetime(year, month, 1, tzinfo=UTC)
        offset = (6 - d.weekday()) % 7
        return d + timedelta(days=offset + (n - 1) * 7)

    def _is_dst(self, dt: datetime) -> bool:
        naive = dt.replace(tzinfo=None)
        dst_start = self._nth_sunday(naive.year, 3, 2).replace(hour=2)
        dst_end = self._nth_sunday(naive.year, 11, 1).replace(hour=2)
        return dst_start <= naive < dst_end

    def utcoffset(self, dt: datetime | None) -> timedelta:
        if dt is not None and self._is_dst(dt):
            return timedelta(hours=-7)
        return timedelta(hours=-8)

    def dst(self, dt: datetime | None) -> timedelta:
        if dt is not None and self._is_dst(dt):
            return timedelta(hours=1)
        return timedelta(0)

    def tzname(self, dt: datetime | None) -> str:
        return "PDT" if (dt is not None and self._is_dst(dt)) else "PST"


try:
    PACIFIC_TZ: tzinfo = ZoneInfo("America/Los_Angeles")
except ZoneInfoNotFoundError:
    PACIFIC_TZ = _FallbackPacificTZ()

QUOTA_COSTS: dict[str, int] = {
    "channels.list": 1,
    "videos.list": 1,
    "playlistItems.list": 1,
    "playlists.list": 1,
    "commentThreads.list": 1,
    "analytics.query": 0,
    "transcripts.fetch": 0,
    "captions.list": 50,
    "captions.delete": 50,
    "videos.update": 50,
    "thumbnails.set": 50,
    "playlists.insert": 50,
    "playlists.update": 50,
    "playlists.delete": 50,
    "playlistItems.insert": 50,
    "playlistItems.update": 50,
    "playlistItems.delete": 50,
    "commentThreads.insert": 50,
    "comments.insert": 50,
    "comments.setModerationStatus": 50,
    "search.list": 100,
    "captions.insert": 400,
    "captions.update": 400,
    "videos.insert": 1600,
}


class QuotaExceededError(RuntimeError):
    """Raised when an API call would exceed the daily YouTube Data API quota budget."""


def current_quota_day(now: datetime | None = None) -> str:
    """Return YYYY-MM-DD in America/Los_Angeles (YouTube API quota resets at midnight PT)."""
    dt = now or datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(PACIFIC_TZ).strftime("%Y-%m-%d")


class QuotaLedger:
    """Tracks daily YouTube Data API quota usage per client_id_hash in SQLite."""

    def __init__(
        self,
        db_path: Path,
        daily_limit: int = 10000,
        fallback_threshold: float = 0.85,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.daily_limit = daily_limit
        self.fallback_threshold = fallback_threshold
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
                CREATE TABLE IF NOT EXISTS quota_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    quota_day TEXT NOT NULL,
                    client_id_hash TEXT NOT NULL,
                    profile_slug TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    units INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_quota_day_client ON quota_usage(quota_day, client_id_hash)"
            )

    def get_cost(self, operation: str, units: int | None = None) -> int:
        if units is not None:
            return int(units)
        return QUOTA_COSTS.get(operation, 1)

    def get_used(self, client_id_hash: str, *, quota_day: str | None = None) -> int:
        day = quota_day or current_quota_day()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(units), 0) FROM quota_usage WHERE quota_day = ? AND client_id_hash = ?",
                (day, client_id_hash),
            ).fetchone()
            return int(row[0]) if row else 0

    def get_remaining(self, client_id_hash: str, *, quota_day: str | None = None) -> int:
        used = self.get_used(client_id_hash, quota_day=quota_day)
        return max(0, self.daily_limit - used)

    def ensure_available(
        self,
        client_id_hash: str,
        operation: str,
        *,
        units: int | None = None,
        quota_day: str | None = None,
    ) -> int:
        day = quota_day or current_quota_day()
        cost = self.get_cost(operation, units)
        used = self.get_used(client_id_hash, quota_day=day)
        if used + cost > self.daily_limit:
            raise QuotaExceededError(
                f"Daily quota budget exceeded for client '{client_id_hash}' on {day}: "
                f"used={used}/{self.daily_limit}, requested={cost} ({operation}). "
                "Use YouTube Studio Browser Skills (yt-studio-upload / yt-studio-analytics) instead."
            )
        return cost

    def record(
        self,
        client_id_hash: str,
        profile_slug: str,
        operation: str,
        *,
        units: int | None = None,
        quota_day: str | None = None,
    ) -> int:
        day = quota_day or current_quota_day()
        cost = self.get_cost(operation, units)
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quota_usage(quota_day, client_id_hash, profile_slug, operation, units, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (day, client_id_hash, profile_slug, operation, cost, now_iso),
            )
        return cost

    def get_status(self, client_id_hash: str, *, quota_day: str | None = None) -> dict[str, object]:
        day = quota_day or current_quota_day()
        used = self.get_used(client_id_hash, quota_day=day)
        remaining = max(0, self.daily_limit - used)
        ratio = used / self.daily_limit if self.daily_limit else 1.0
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT operation, COUNT(*), SUM(units)
                FROM quota_usage
                WHERE quota_day = ? AND client_id_hash = ?
                GROUP BY operation
                ORDER BY SUM(units) DESC
                """,
                (day, client_id_hash),
            ).fetchall()
        return {
            "quota_day_pt": day,
            "client_id_hash": client_id_hash,
            "daily_limit": self.daily_limit,
            "used": used,
            "remaining": remaining,
            "utilization": round(ratio, 4),
            "fallback_recommended": ratio >= self.fallback_threshold,
            "breakdown": [
                {"operation": op, "calls": int(calls), "units": int(total)} for op, calls, total in rows
            ],
        }
