from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from yt_mcp.quota.cache import ResponseCache
from yt_mcp.quota.ledger import QUOTA_COSTS, QuotaExceededError, QuotaLedger, current_quota_day


def test_current_quota_day_uses_pacific_time():
    # 2026-12-23 03:00 UTC is still 2026-12-22 19:00 PST (America/Los_Angeles)
    utc_dt = datetime(2026, 12, 23, 3, 0, 0, tzinfo=UTC)
    assert current_quota_day(utc_dt) == "2026-12-22"

    # 2026-12-23 09:00 UTC is 2026-12-23 01:00 PST
    utc_dt_after = datetime(2026, 12, 23, 9, 0, 0, tzinfo=UTC)
    assert current_quota_day(utc_dt_after) == "2026-12-23"


def test_quota_ledger_tracks_and_blocks_over_limit(tmp_path: Path):
    db = tmp_path / "state.sqlite"
    ledger = QuotaLedger(db, daily_limit=10000, fallback_threshold=0.85)
    fixed_day = "2026-12-23"

    assert ledger.get_used("hash1", quota_day=fixed_day) == 0
    assert ledger.get_remaining("hash1", quota_day=fixed_day) == 10000

    # Record 8,500 units -> hits 85% threshold warning
    for _ in range(5):
        ledger.record("hash1", "ch1", "videos.insert", quota_day=fixed_day)  # 5 * 1600 = 8000
    ledger.record("hash1", "ch1", "search.list", units=500, quota_day=fixed_day)  # 8500

    status = ledger.get_status("hash1", quota_day=fixed_day)
    assert status["used"] == 8500
    assert status["remaining"] == 1500
    assert status["fallback_recommended"] is True

    # Attempting another videos.insert (1600 > 1500 remaining) must raise
    with pytest.raises(QuotaExceededError):
        ledger.ensure_available("hash1", "videos.insert", quota_day=fixed_day)

    # Separate client_id_hash has its own 10,000 quota
    assert ledger.get_remaining("hash2", quota_day=fixed_day) == 10000
    assert QUOTA_COSTS["videos.insert"] == 1600
    assert QUOTA_COSTS["transcripts.fetch"] == 0


def test_response_cache_ttl_and_invalidation(tmp_path: Path):
    db = tmp_path / "state.sqlite"
    cache = ResponseCache(db)

    cache.set(
        profile_slug="ch1",
        operation="videos.list",
        params={"video_id": "abc12345678"},
        resource_type="video",
        resource_id="abc12345678",
        payload={"title": "Cached Title"},
        ttl_seconds=600,
        now=1000.0,
    )

    hit = cache.get("ch1", "videos.list", {"video_id": "abc12345678"}, now=1200.0)
    assert hit == {"title": "Cached Title"}

    # Expired after TTL
    miss = cache.get("ch1", "videos.list", {"video_id": "abc12345678"}, now=1700.0)
    assert miss is None

    # Re-populate and invalidate by resource_id
    cache.set(
        profile_slug="ch1",
        operation="videos.list",
        params={"video_id": "abc12345678"},
        resource_type="video",
        resource_id="abc12345678",
        payload={"title": "Cached Title"},
        ttl_seconds=600,
        now=2000.0,
    )
    cache.invalidate(profile_slug="ch1", resource_id="abc12345678")
    assert cache.get("ch1", "videos.list", {"video_id": "abc12345678"}, now=2010.0) is None


def test_sqlite_wal_mode_concurrent_writes_and_prune_expired(tmp_path: Path):
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor

    db = tmp_path / "state.sqlite"
    ledger = QuotaLedger(db)
    cache = ResponseCache(db)

    with sqlite3.connect(db) as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    assert mode.lower() == "wal"

    def _worker(i: int) -> None:
        ledger.record("h_conc", "ch1", "videos.list", quota_day="2026-12-23")
        cache.set(
            "ch1",
            "videos.list",
            {"i": i},
            resource_type="video",
            payload={"i": i},
            ttl_seconds=60 if i % 2 == 0 else 600,
            now=1000.0,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_worker, range(40)))

    assert ledger.get_used("h_conc", quota_day="2026-12-23") == 40
    pruned = cache.prune_expired(now=1100.0)
    assert pruned == 20
