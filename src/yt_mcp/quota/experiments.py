from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from yt_mcp.security.validators import validate_video_id


class ABExperimentLedger:
    """SQLite-backed tracker for YouTube title/thumbnail A/B experiments."""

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
                CREATE TABLE IF NOT EXISTS ab_experiments (
                    id TEXT PRIMARY KEY,
                    profile_slug TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    experiment_type TEXT NOT NULL,
                    variant_a TEXT NOT NULL,
                    variant_b TEXT NOT NULL,
                    status TEXT NOT NULL,
                    winner TEXT,
                    metrics_json TEXT,
                    created_at TEXT NOT NULL,
                    closed_at TEXT
                )
                """
            )

    def create(
        self,
        *,
        profile_slug: str,
        video_id: str,
        variant_a: str,
        variant_b: str,
        experiment_type: str = "title",
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        exp_id = str(uuid.uuid4())[:8]
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ab_experiments
                (id, profile_slug, video_id, experiment_type, variant_a, variant_b, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'running', ?)
                """,
                (exp_id, profile_slug, vid, experiment_type, variant_a, variant_b, now),
            )
        return {
            "experiment_id": exp_id,
            "profile_slug": profile_slug,
            "video_id": vid,
            "experiment_type": experiment_type,
            "variant_a": variant_a,
            "variant_b": variant_b,
            "status": "running",
            "created_at": now,
        }

    def list_experiments(
        self,
        *,
        profile_slug: str | None = None,
        video_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT id, profile_slug, video_id, experiment_type, variant_a, variant_b, status, winner, metrics_json, created_at, closed_at FROM ab_experiments WHERE 1=1"
        params: list[Any] = []
        if profile_slug:
            query += " AND profile_slug = ?"
            params.append(profile_slug)
        if video_id:
            query += " AND video_id = ?"
            params.append(video_id)
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "id": r[0],
                "profile_slug": r[1],
                "video_id": r[2],
                "experiment_type": r[3],
                "variant_a": r[4],
                "variant_b": r[5],
                "status": r[6],
                "winner": r[7],
                "metrics": json.loads(r[8]) if r[8] else None,
                "created_at": r[9],
                "closed_at": r[10],
            }
            for r in rows
        ]

    def record_result(
        self,
        experiment_id: str,
        *,
        profile_slug: str | None = None,
        winner: str | None = None,
        metrics: dict[str, Any] | None = None,
        close: bool = True,
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        new_status = "completed" if close else "running"
        closed_at = now if close else None
        metrics_str = json.dumps(metrics or {}, ensure_ascii=False)
        with self._connect() as conn:
            if profile_slug is not None:
                cur = conn.execute(
                    """
                    UPDATE ab_experiments
                    SET winner = COALESCE(?, winner),
                        metrics_json = ?,
                        status = ?,
                        closed_at = COALESCE(?, closed_at)
                    WHERE id = ? AND profile_slug = ?
                    """,
                    (winner, metrics_str, new_status, closed_at, experiment_id, profile_slug),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE ab_experiments
                    SET winner = COALESCE(?, winner),
                        metrics_json = ?,
                        status = ?,
                        closed_at = COALESCE(?, closed_at)
                    WHERE id = ?
                    """,
                    (winner, metrics_str, new_status, closed_at, experiment_id),
                )
            if cur.rowcount == 0:
                raise KeyError(f"Experiment '{experiment_id}' not found.")
        return {"experiment_id": experiment_id, "status": new_status, "winner": winner, "metrics": metrics or {}}
