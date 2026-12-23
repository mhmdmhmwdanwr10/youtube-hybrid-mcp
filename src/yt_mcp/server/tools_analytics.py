from __future__ import annotations

import logging
import re
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import (
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)
from yt_mcp.studio_bridge.skill_tools import score_hook_text, validate_chapters_text

logger = logging.getLogger(__name__)


def _parse_iso8601_duration(iso_dur: str) -> float | None:
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", iso_dur or "")
    if not m:
        return None
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    total = h * 3600 + mins * 60 + s
    return float(total) if total > 0 else None


def register_analytics_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="get_channel_analytics",
        description="Fetch channel views, watch time, average view percentage, subscribers gained/lost, top videos, and traffic sources via YouTube Analytics API v2.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_channel_analytics(days: int = 28, channel: str | None = None) -> str:
        def _run() -> str:
            client, profile = ctx.analytics_client(channel)
            res = client.get_channel_overview(days=days)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="get_video_retention",
        description="Analyze a video's audienceWatchRatio retention curve (hook leak, steepest cliffs, slide rate) and optionally correlate drops with spoken transcript cues.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_video_retention(
        video_id: str,
        include_transcript_context: bool = True,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            a_client, profile = ctx.analytics_client(channel)
            duration_sec: float | None = None
            cues: list[dict] | None = None
            try:
                d_client, _ = ctx.data_client(channel)
                details = d_client.get_video_details(video_id)
                iso_dur = details.get("contentDetails", {}).get("duration", "")
                duration_sec = _parse_iso8601_duration(iso_dur)
            except Exception as exc:
                logger.debug("Duration lookup skipped for %s: %s", video_id, exc)

            if include_transcript_context:
                try:
                    tr = ctx.transcripts.fetch(video_id, limit=5000, max_chars=250000)
                    cues = tr.get("segments", [])
                except Exception as exc:
                    logger.debug("Transcript lookup skipped for %s: %s", video_id, exc)
                    cues = None

            res = a_client.get_video_retention(
                video_id=video_id,
                duration_seconds=duration_sec,
                transcript_cues=cues,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="search_competitor_videos",
        description="Search public YouTube videos by query and enrich with view/like counts (costs 101 quota units when uncached).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def search_competitor_videos(
        query: str,
        max_results: int = 10,
        order: Literal["viewCount", "relevance", "date", "rating"] = "viewCount",
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.search_competitor_videos(query=query, max_results=max_results, order=order)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="validate_chapters",
        description="Validate YouTube timestamp chapters (00:00 start, >= 3 chapters, >= 10s gaps) at 0 quota cost.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def validate_chapters(chapters_text: str) -> Any:
        return run_safe(lambda: json_ok(validate_chapters_text(chapters_text)))

    @mcp.tool(
        name="score_hook",
        description="Score a YouTube video opening hook or title (0-100) across brevity, numbers, contrast, and filler avoidance (0 quota).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def score_hook(hook_text: str) -> Any:
        return run_safe(lambda: json_ok(score_hook_text(hook_text)))

    @mcp.tool(
        name="get_latest_studio_snapshot",
        description="Read the latest YouTube Studio Analytics snapshot (CTR%, Impressions, 48h views, Returning/New viewers) pushed by the Chrome Extension into local SQLite.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_latest_studio_snapshot(channel: str | None = None) -> Any:
        def _run() -> str:
            profile = ctx.resolve_profile(channel)
            snap = ctx.cache.get(profile.slug, "studio.latest_snapshot", {})
            return json_ok(
                {
                    "available": snap is not None,
                    "snapshot": snap,
                    "hint": None
                    if snap is not None
                    else "No Studio snapshot synced yet. Click 'Sync to MCP' in the Chrome Extension on studio.youtube.com.",
                },
                profile=profile.slug,
            )

        return run_safe(_run)

    if read_only:
        @mcp.tool(
            name="track_ab_experiment",
            description="Read-only mode: list title/thumbnail A/B experiments stored in local SQLite.",
            annotations=READ_ONLY_ANNOTATIONS,
        )
        def track_ab_experiment_readonly(
            action: Literal["list"] = "list",
            video_id: str | None = None,
            channel: str | None = None,
        ) -> Any:
            def _run() -> str:
                if action != "list":
                    raise PermissionError(f"Action '{action}' is blocked because server is in read-only mode.")
                slug = ctx.resolve_profile(channel).slug
                return json_ok(
                    {"experiments": ctx.experiments.list_experiments(profile_slug=slug, video_id=video_id)},
                    profile=slug,
                )

            return run_safe(_run)
        return

    @mcp.tool(
        name="track_ab_experiment",
        description="Create, list, or record results for title/thumbnail A/B experiments in local SQLite.",
        annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    )
    def track_ab_experiment(
        action: Literal["create", "list", "record_result"],
        video_id: str | None = None,
        variant_a: str | None = None,
        variant_b: str | None = None,
        experiment_type: Literal["title", "thumbnail"] = "title",
        experiment_id: str | None = None,
        winner: str | None = None,
        metrics: dict | None = None,
        channel: str | None = None,
    ) -> Any:
        def _run() -> str:
            slug = ctx.resolve_profile(channel).slug
            if action == "create":
                if not video_id or not variant_a or not variant_b:
                    raise ValueError("video_id, variant_a, and variant_b are required for action='create'.")
                return json_ok(
                    ctx.experiments.create(
                        profile_slug=slug,
                        video_id=video_id,
                        variant_a=variant_a,
                        variant_b=variant_b,
                        experiment_type=experiment_type,
                    ),
                    profile=slug,
                )
            if action == "list":
                return json_ok(
                    {"experiments": ctx.experiments.list_experiments(profile_slug=slug, video_id=video_id)},
                    profile=slug,
                )
            if not experiment_id:
                raise ValueError("experiment_id is required for action='record_result'.")
            return json_ok(
                ctx.experiments.record_result(
                    experiment_id,
                    profile_slug=slug,
                    winner=winner,
                    metrics=metrics,
                ),
                profile=slug,
            )

        return run_safe(_run)
