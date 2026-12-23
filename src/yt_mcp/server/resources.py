from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import ServerContext, json_err
from yt_mcp.studio_bridge.skill_tools import get_skills_root


def register_resources(mcp: MCPServer, ctx: ServerContext) -> None:
    @mcp.resource(
        "youtube://channels",
        name="youtube_channels",
        description="Configured YouTube channel profiles and active channel selection.",
        mime_type="application/json",
    )
    def channels_resource() -> str:
        try:
            profiles = ctx.profiles.list_profiles()
            return json.dumps(
                {
                    "active_profile": ctx.profiles.get_active_slug(),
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
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as exc:
            return json_err(exc)

    @mcp.resource(
        "youtube://quota/status",
        name="youtube_quota_status",
        description="Daily YouTube Data API quota usage (Pacific Time reset) for the active channel.",
        mime_type="application/json",
    )
    def quota_resource() -> str:
        try:
            profile = ctx.resolve_profile(None)
            return json.dumps(
                ctx.ledger.get_status(profile.client_id_hash or profile.slug),
                ensure_ascii=False,
                indent=2,
            )
        except Exception as exc:
            return json_err(exc)

    @mcp.resource(
        "youtube://studio/snapshot",
        name="youtube_studio_snapshot",
        description="Latest YouTube Studio Analytics snapshot (CTR%, Impressions, Real-time 48h) synced by the Chrome Extension.",
        mime_type="application/json",
    )
    def studio_snapshot_resource() -> str:
        try:
            profile = ctx.resolve_profile(None)
            snap = ctx.cache.get(profile.slug, "studio.latest_snapshot", {})
            return json.dumps(
                {"profile": profile.slug, "available": snap is not None, "snapshot": snap},
                ensure_ascii=False,
                indent=2,
            )
        except Exception as exc:
            return json_err(exc)

    @mcp.resource(
        "youtube://video/{video_id}/context",
        name="youtube_video_context",
        description="Combined metadata, top comments, and transcript context for a YouTube video.",
        mime_type="application/json",
    )
    def video_context_resource(video_id: str) -> str:
        try:
            client, profile = ctx.data_client(None)
            details = client.get_video_details(video_id)
            comments = client.get_video_comments(video_id, max_results=10)
            transcript = None
            try:
                transcript = ctx.transcripts.fetch(video_id)
            except Exception:
                transcript = {"available": False}
            return json.dumps(
                {
                    "profile": profile.slug,
                    "details": details,
                    "top_comments": comments.get("comments", []),
                    "transcript": transcript,
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        except Exception as exc:
            return json_err(exc)

    @mcp.resource(
        "youtube://skills",
        name="youtube_skills_index",
        description="List available YouTube Growth & Studio Browser Skills bundled with the server.",
        mime_type="application/json",
    )
    def skills_index_resource() -> str:
        try:
            root = get_skills_root()
            names = sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").exists())
            return json.dumps({"skills": names}, indent=2)
        except Exception as exc:
            return json_err(exc)

    @mcp.resource(
        "youtube://skills/{skill_name}",
        name="youtube_skill_content",
        description="Read the SKILL.md playbook for any bundled YouTube skill (e.g., yt-studio-upload, yt-analytics-mastery).",
        mime_type="text/markdown",
    )
    def skill_content_resource(skill_name: str) -> str:
        try:
            root = get_skills_root()
            if "/" in skill_name or "\\" in skill_name or ".." in skill_name:
                raise ValueError("Invalid skill name.")
            skill_file = (root / skill_name / "SKILL.md").resolve()
            if not skill_file.is_relative_to(root.resolve()) or not skill_file.exists():
                raise FileNotFoundError(f"Skill '{skill_name}' not found.")
            return skill_file.read_text(encoding="utf-8")
        except Exception as exc:
            return json_err(exc)
