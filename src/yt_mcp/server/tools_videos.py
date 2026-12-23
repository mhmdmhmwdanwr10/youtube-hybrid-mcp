from __future__ import annotations

import contextlib
from typing import Any, Literal

import anyio
from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel, Field

from yt_mcp.clients.youtube_data import list_local_video_snapshots
from yt_mcp.server.context import (
    DESTRUCTIVE_ANNOTATIONS,
    READ_ONLY_ANNOTATIONS,
    WRITE_SAFE_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)


class VideoMetadataUpdateItem(BaseModel):
    video_id: str = Field(..., description="11-character YouTube video ID")
    title: str | None = Field(default=None, description="New title (<= 100 chars, no < or >)")
    description: str | None = Field(default=None, description="New description (<= 5000 chars, no < or >)")
    tags: list[str] | None = Field(default=None, description="Replacement list of tags (<= 500 total chars)")
    category_id: str | None = Field(default=None, description="YouTube category ID, e.g. '27' for Education")
    default_language: str | None = Field(default=None, description="BCP-47 language code, e.g. 'en' or 'ar'")
    privacy_status: Literal["private", "unlisted", "public"] | None = Field(default=None)
    made_for_kids: bool | None = Field(default=None)


def register_video_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="list_channel_videos",
        description="List recent videos for the target YouTube channel with cached statistics and durations.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_channel_videos(
        max_results: int = 10,
        page_token: str | None = None,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.list_channel_videos(max_results=max_results, page_token=page_token)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="get_video_details",
        description="Fetch full metadata, statistics, status, chapters, and localizations for a YouTube video.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_video_details(
        video_id: str,
        bypass_cache: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.get_video_details(video_id=video_id, bypass_cache=bypass_cache)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="list_video_snapshots",
        description="List pre-edit metadata snapshots saved locally for a video before rollback (0 quota, offline).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_video_snapshots(video_id: str, channel: str | None = None) -> str:
        def _run() -> str:
            profile = ctx.resolve_profile(channel)
            res = list_local_video_snapshots(ctx.snapshots_dir, profile.slug, video_id)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    if read_only:
        return

    @mcp.tool(
        name="update_video_metadata",
        description="Update a video's title, description, tags, category, language, or privacy while preserving untouched fields. Supports dry_run preview.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    def update_video_metadata(
        video_id: str,
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        category_id: str | None = None,
        default_language: str | None = None,
        privacy_status: Literal["private", "unlisted", "public"] | None = None,
        made_for_kids: bool | None = None,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.update_video_metadata(
                video_id=video_id,
                title=title,
                description=description,
                tags=tags,
                category_id=category_id,
                default_language=default_language,
                privacy_status=privacy_status,
                made_for_kids=made_for_kids,
                dry_run=dry_run,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="update_video_localizations",
        description="Set multi-language localized titles and descriptions (e.g., en, ar, es) on a video. Supports dry_run preview.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    def update_video_localizations(
        video_id: str,
        translations: dict[str, dict[str, str]],
        default_language: str | None = None,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.update_video_localizations(
                video_id=video_id,
                translations=translations,
                default_language=default_language,
                dry_run=dry_run,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="set_video_thumbnail",
        description="Upload a custom thumbnail image (.jpg/.png, <= 2MB) for a YouTube video. Supports dry_run preview.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    def set_video_thumbnail(
        video_id: str,
        image_path: str,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.set_video_thumbnail(video_id=video_id, image_path=image_path, dry_run=dry_run)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="upload_video_api",
        description="Fallback API video upload (costs 1,600 quota units; unverified OAuth apps are locked to Private). Prefer yt-studio-upload skill for Public/Scheduled or >6 videos/day.",
        annotations=DESTRUCTIVE_ANNOTATIONS,
    )
    async def upload_video_api(
        file_path: str,
        title: str = "Untitled Video",
        description: str = "",
        tags: list[str] | None = None,
        category_id: str = "27",
        privacy_status: Literal["private", "unlisted", "public"] = "private",
        publish_at: str | None = None,
        dry_run: bool = False,
        channel: str | None = None,
        mcp_ctx: Context[Any, Any] | None = None,
    ) -> Any:
        def _progress(pct: float) -> None:
            if mcp_ctx is not None:
                with contextlib.suppress(Exception):
                    anyio.from_thread.run(
                        mcp_ctx.report_progress,
                        float(pct),
                        1.0,
                        f"Uploading video ({int(pct * 100)}%)",
                    )

        def _work() -> str:
            client, profile = ctx.data_client(channel)
            res = client.upload_video_api(
                file_path=file_path,
                title=title,
                description=description,
                tags=tags,
                category_id=category_id,
                privacy_status=privacy_status,
                publish_at=publish_at,
                dry_run=dry_run,
                progress_callback=_progress if mcp_ctx is not None else None,
            )
            return json_ok(res, profile=profile.slug)

        return await anyio.to_thread.run_sync(lambda: run_safe(_work))

    @mcp.tool(
        name="rollback_video_metadata",
        description="Restore a video's title, description, tags, category, and language from an automatic pre-edit snapshot.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    def rollback_video_metadata(
        video_id: str,
        snapshot_id: str | None = None,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> Any:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.rollback_video_metadata(video_id=video_id, snapshot_id=snapshot_id, dry_run=dry_run)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="bulk_update_metadata",
        description="Preview (dry_run=True by default) or apply SEO metadata updates across up to 25 videos in a single call.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    def bulk_update_metadata(
        updates: list[VideoMetadataUpdateItem],
        dry_run: bool = True,
        channel: str | None = None,
    ) -> Any:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.bulk_update_metadata(updates=[u.model_dump() for u in updates], dry_run=dry_run)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)
