from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from yt_mcp.clients.youtube_data import _execute_with_retry
from yt_mcp.config.settings import ChannelProfile
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.quota.ledger import PACIFIC_TZ, QuotaLedger
from yt_mcp.security.validators import redact_secrets, validate_video_id


def _rows_to_dicts(res: dict[str, Any]) -> list[dict[str, Any]]:
    headers = [h["name"] for h in res.get("columnHeaders", [])]
    return [
        {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
        for row in res.get("rows", [])
    ]


class YouTubeAnalyticsClient:
    """Wrapper around YouTube Analytics API v2 with retention cliff analysis."""

    def __init__(
        self,
        *,
        service: Any,
        profile: ChannelProfile,
        ledger: QuotaLedger,
        cache: ResponseCache,
    ) -> None:
        self.service = service
        self.profile = profile
        self.ledger = ledger
        self.cache = cache

    def get_channel_overview(self, days: int = 28) -> dict[str, Any]:
        clamped_days = max(1, min(365, int(days)))
        end_d = datetime.now(PACIFIC_TZ).date()
        start_d = end_d - timedelta(days=clamped_days)
        cache_params = {"days": clamped_days, "end": end_d.isoformat()}

        cached = self.cache.get(self.profile.slug, "analytics.query", cache_params)
        if cached is not None:
            return {**cached, "cached": True}

        try:
            summary_res = _execute_with_retry(
                lambda: self.service.reports()
                .query(
                    ids="channel==MINE",
                    startDate=start_d.isoformat(),
                    endDate=end_d.isoformat(),
                    metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost",
                )
                .execute()
            )
            top_res = _execute_with_retry(
                lambda: self.service.reports()
                .query(
                    ids="channel==MINE",
                    startDate=start_d.isoformat(),
                    endDate=end_d.isoformat(),
                    dimensions="video",
                    metrics="views,estimatedMinutesWatched",
                    sort="-views",
                    maxResults=10,
                )
                .execute()
            )
            traffic_res = _execute_with_retry(
                lambda: self.service.reports()
                .query(
                    ids="channel==MINE",
                    startDate=start_d.isoformat(),
                    endDate=end_d.isoformat(),
                    dimensions="insightTrafficSourceType",
                    metrics="views",
                    sort="-views",
                )
                .execute()
            )
        except Exception as exc:
            raise RuntimeError(f"YouTube Analytics query failed: {redact_secrets(str(exc))}") from exc

        summary_rows = _rows_to_dicts(summary_res)
        result = {
            "days": clamped_days,
            "start_date": start_d.isoformat(),
            "end_date": end_d.isoformat(),
            "summary": summary_rows[0] if summary_rows else {},
            "top_videos": _rows_to_dicts(top_res),
            "traffic_sources": _rows_to_dicts(traffic_res),
            "impressions_and_ctr_note": (
                "Impressions and CTR% are restricted by Google from third-party APIs; "
                "use the yt-studio-analytics browser skill on studio.youtube.com."
            ),
            "cached": False,
        }
        self.cache.set(
            self.profile.slug,
            "analytics.query",
            cache_params,
            resource_type="analytics",
            payload=result,
        )
        return result

    def get_video_retention(
        self,
        video_id: str,
        *,
        duration_seconds: float | None = None,
        transcript_cues: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        end_d = datetime.now(PACIFIC_TZ).date().isoformat()
        cache_params = {"video_id": vid, "end": end_d}
        cached_curve = self.cache.get(self.profile.slug, "analytics.retention", cache_params)

        if cached_curve is None:
            try:
                res = _execute_with_retry(
                    lambda: self.service.reports()
                    .query(
                        ids="channel==MINE",
                        startDate="2005-01-01",
                        endDate=end_d,
                        dimensions="elapsedVideoTimeRatio",
                        metrics="audienceWatchRatio,relativeRetentionPerformance",
                        filters=f"video=={vid}",
                    )
                    .execute()
                )
            except Exception as exc:
                raise RuntimeError(f"Retention query failed for '{vid}': {redact_secrets(str(exc))}") from exc
            rows = _rows_to_dicts(res)
            self.cache.set(
                self.profile.slug,
                "analytics.retention",
                cache_params,
                resource_type="analytics",
                resource_id=vid,
                payload=rows,
                ttl_seconds=21600,
            )
        else:
            rows = cached_curve

        if not rows:
            return {"video_id": vid, "points": 0, "error": "No retention curve points returned yet."}

        points = sorted(
            [
                (
                    float(r["elapsedVideoTimeRatio"]) * 100.0,
                    float(r["audienceWatchRatio"]) * 100.0,
                    float(r.get("relativeRetentionPerformance", 0.0) or 0.0),
                )
                for r in rows
            ],
            key=lambda x: x[0],
        )

        start_pct = points[0][1] or 100.0
        cutoff_pct = (30.0 / duration_seconds * 100.0) if duration_seconds and duration_seconds > 0 else 10.0
        hook_floor = min((y for x, y, _ in points if x <= cutoff_pct), default=start_pct)
        hook_leak = round(max(0.0, start_pct - hook_floor), 2)

        drops: list[tuple[float, float, float, float]] = []
        for idx in range(1, len(points)):
            x0, y0, _ = points[idx - 1]
            x1, y1, _ = points[idx]
            lost = y0 - y1
            span = max(0.01, x1 - x0)
            drops.append((lost / span, x0, x1, lost))
        drops.sort(reverse=True)

        cliffs = []
        for _, x0, x1, lost in drops[:5]:
            if lost <= 0.8:
                continue
            at_sec = round(x0 / 100.0 * duration_seconds, 1) if duration_seconds else None
            said = ""
            if at_sec is not None and transcript_cues:
                near = [
                    str(c.get("text", "")).strip()
                    for c in transcript_cues
                    if float(c.get("start", 0.0)) <= at_sec + 4.0
                    and (float(c.get("start", 0.0)) + float(c.get("duration", 0.0))) >= at_sec - 4.0
                ]
                said = " ".join(near)[:160]
            cliffs.append(
                {
                    "from_pct": round(x0, 2),
                    "to_pct": round(x1, 2),
                    "lost_pct": round(lost, 2),
                    "at_seconds": at_sec,
                    "said": said,
                }
            )

        mid_drops = [lost for _, x0, _, lost in drops if x0 > cutoff_pct]
        slide = round(sum(mid_drops) / len(mid_drops), 3) if mid_drops else 0.0
        rel_values = [p[2] for p in points if p[2] > 0]
        avg_rel = round(sum(rel_values) / len(rel_values), 2) if rel_values else None
        if avg_rel is None:
            rel_verdict = "unknown"
        elif avg_rel >= 1.05:
            rel_verdict = "above_average"
        elif avg_rel >= 0.90:
            rel_verdict = "average"
        else:
            rel_verdict = "below_average"

        return {
            "video_id": vid,
            "points": len(points),
            "start_pct": round(start_pct, 2),
            "end_pct": round(points[-1][1], 2),
            "hook_leak_pct": hook_leak,
            "hook_verdict": "healthy" if hook_leak < 25 else "leaking" if hook_leak < 40 else "severe",
            "avg_relative_performance": avg_rel,
            "relative_verdict": rel_verdict,
            "cliffs": cliffs,
            "slide_per_unit": slide,
        }
