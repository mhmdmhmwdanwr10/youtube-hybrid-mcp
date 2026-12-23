from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.types import CallToolResult, TextContent, ToolAnnotations

from yt_mcp.auth.oauth import OAuthManager
from yt_mcp.clients.transcripts import TranscriptService
from yt_mcp.clients.youtube_analytics import YouTubeAnalyticsClient
from yt_mcp.clients.youtube_data import YouTubeDataClient
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import ChannelProfile, Settings
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.quota.experiments import ABExperimentLedger
from yt_mcp.quota.ledger import QuotaLedger
from yt_mcp.security.validators import redact_secrets

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

WRITE_SAFE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

WRITE_NON_IDEMPOTENT_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

DESTRUCTIVE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)


class ServerContext:
    """Shared lazy runtime services for MCP tools, resources, and prompts."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.db_path: Path = self.settings.home_dir / "state.sqlite"
        self.profiles = ProfileManager(self.settings.home_dir)
        self.oauth = OAuthManager()
        self.ledger = QuotaLedger(
            self.db_path,
            daily_limit=self.settings.daily_quota_limit,
            fallback_threshold=self.settings.fallback_threshold,
        )
        self.cache = ResponseCache(self.db_path)
        self.experiments = ABExperimentLedger(self.db_path)
        self.transcripts = TranscriptService(self.cache)
        self.snapshots_dir = self.settings.home_dir / "snapshots"

    def resolve_profile(self, channel: str | None = None) -> ChannelProfile:
        return self.profiles.resolve(channel or None)

    def data_client(self, channel: str | None = None) -> tuple[YouTubeDataClient, ChannelProfile]:
        profile = self.resolve_profile(channel)
        svc = self.oauth.build_data_service(profile)
        client = YouTubeDataClient(
            service=svc,
            profile=profile,
            ledger=self.ledger,
            cache=self.cache,
            allowed_media_dir=self.settings.allowed_media_dir,
            snapshots_dir=self.snapshots_dir,
        )
        return client, profile

    def analytics_client(self, channel: str | None = None) -> tuple[YouTubeAnalyticsClient, ChannelProfile]:
        profile = self.resolve_profile(channel)
        svc = self.oauth.build_analytics_service(profile)
        client = YouTubeAnalyticsClient(
            service=svc,
            profile=profile,
            ledger=self.ledger,
            cache=self.cache,
        )
        return client, profile


def json_ok(data: Any, *, profile: str | None = None, extra_meta: dict[str, Any] | None = None) -> str:
    meta: dict[str, Any] = {}
    if profile:
        meta["profile"] = profile
    if extra_meta:
        meta.update(extra_meta)
    return json.dumps({"ok": True, "data": data, "meta": meta}, ensure_ascii=False, indent=2, default=str)


def json_err(exc: Exception, *, code: str | None = None) -> str:
    return json.dumps(
        {
            "ok": False,
            "error": {
                "code": code or exc.__class__.__name__,
                "message": redact_secrets(str(exc)),
            },
        },
        ensure_ascii=False,
        indent=2,
    )


def run_safe(fn: Callable[[], str]) -> str | CallToolResult:
    try:
        return fn()
    except Exception as exc:
        return CallToolResult(
            content=[TextContent(type="text", text=json_err(exc))],
            is_error=True,
        )
