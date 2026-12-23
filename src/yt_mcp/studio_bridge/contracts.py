from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class StudioHandoffPlan(BaseModel):
    task_type: str
    recommended_skill: Literal[
        "yt-studio-upload",
        "yt-studio-analytics",
        "yt-studio-engage",
        "yt-studio-elements",
    ]
    studio_url: str
    reason: str
    channel_name: str | None = None
    channel_id: str | None = None
    quota_saved_units: int = 0
    steps: list[str] = Field(default_factory=list)
    fast_dom_extractor_js: str | None = None


class StudioAnalyticsSnapshot(BaseModel):
    scope: Literal["channel", "video"] = "channel"
    channel_id: str | None = None
    channel_verified: str | None = None
    video_id: str | None = None
    time_window: str = "last_28_days"
    impressions: int | None = None
    ctr_percent: float | None = None
    views: int | None = None
    watch_time_hours: float | None = None
    avg_view_duration: str | None = None
    avg_view_percentage: float | None = None
    returning_viewers: int | None = None
    new_viewers: int | None = None
    traffic_sources: dict[str, Any] = Field(default_factory=dict)
    top_video_reach: dict[str, Any] | None = None
    ab_test: dict[str, Any] | None = None
    realtime_48h_views: int | None = None
    research_queries: list[str] = Field(default_factory=list)
    captured_at: str | None = None
    security: dict[str, Any] = Field(default_factory=dict)
