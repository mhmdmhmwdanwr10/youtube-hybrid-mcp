from __future__ import annotations

import logging
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import (
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    WRITE_SAFE_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)
from yt_mcp.studio_bridge.fallback_advisor import advise_studio_handoff

logger = logging.getLogger(__name__)


def register_channel_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="list_channels",
        description="List all configured YouTube channel profiles and identify the active default channel.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_channels() -> str:
        def _run() -> str:
            profiles = ctx.profiles.list_profiles()
            active = ctx.profiles.get_active_slug()
            return json_ok(
                {
                    "active_profile": active,
                    "channels": [
                        {
                            "slug": p.slug,
                            "display_name": p.display_name,
                            "channel_id": p.channel_id,
                            "aliases": p.aliases,
                            "authenticated": p.token_path.exists(),
                        }
                        for p in profiles
                    ],
                }
            )

        return run_safe(_run)

    if not read_only:
        @mcp.tool(
            name="add_channel_profile",
            description="Register a new YouTube channel profile using the user's local Google Cloud client_secret.json (BYOK).",
            annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
        )
        def add_channel_profile(
            slug: str,
            display_name: str,
            client_secret_path: str,
            aliases: list[str] | None = None,
            include_monetary_scope: bool = False,
        ) -> str:
            def _run() -> str:
                profile = ctx.profiles.add_profile(
                    slug=slug,
                    display_name=display_name,
                    client_secret_src=Path(client_secret_path),
                    aliases=aliases,
                    include_monetary_scope=include_monetary_scope,
                )
                return json_ok(
                    {
                        "slug": profile.slug,
                        "display_name": profile.display_name,
                        "next_step": f"Run 'yt-mcp auth --profile {profile.slug}' in terminal to complete OAuth sign-in.",
                    },
                    profile=profile.slug,
                )

            return run_safe(_run)

        @mcp.tool(
            name="switch_channel",
            description="Switch the active default YouTube channel profile by slug, alias, or channel_id.",
            annotations=WRITE_SAFE_ANNOTATIONS,
        )
        def switch_channel(channel: str) -> str:
            def _run() -> str:
                profile = ctx.profiles.set_active_slug(channel)
                return json_ok({"active_profile": profile.slug, "display_name": profile.display_name}, profile=profile.slug)

            return run_safe(_run)

    @mcp.tool(
        name="get_quota_status",
        description="Check daily YouTube Data API quota usage (Pacific Time reset) and whether Studio browser fallback is advised.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_quota_status(channel: str | None = None) -> str:
        def _run() -> str:
            profile = ctx.resolve_profile(channel)
            ch_hash = profile.client_id_hash or profile.slug
            status = ctx.ledger.get_status(ch_hash)
            return json_ok(status, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="advise_studio_action",
        description="Generate a structured YouTube Studio browser-skill handoff plan for API-blocked or high-quota actions (upload, CTR%, pin comment, end screens).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def advise_studio_action(
        task_type: str,
        video_id: str | None = None,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            remaining: int | None = None
            ch_name: str | None = None
            ch_id: str | None = None
            try:
                profile = ctx.resolve_profile(channel)
                ch_name = profile.display_name
                ch_id = profile.channel_id
                remaining = ctx.ledger.get_remaining(profile.client_id_hash or profile.slug)
            except Exception as exc:
                logger.debug("Quota/profile lookup skipped in advise_studio_action: %s", exc)
            plan = advise_studio_handoff(
                task_type,
                video_id=video_id,
                channel_name=ch_name,
                channel_id=ch_id,
                remaining_quota=remaining,
            )
            return json_ok(plan.model_dump())

        return run_safe(_run)
