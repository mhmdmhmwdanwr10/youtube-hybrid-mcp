from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import (
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)


def register_playlist_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    if read_only:
        @mcp.tool(
            name="manage_playlist",
            description="Read-only mode: list channel playlists or list items inside a playlist (list | list_items).",
            annotations=READ_ONLY_ANNOTATIONS,
        )
        def manage_playlist_readonly(
            action: Literal["list", "list_items"],
            playlist_id: str | None = None,
            max_results: int = 25,
            page_token: str | None = None,
            channel: str | None = None,
        ) -> str:
            def _run() -> str:
                if action not in {"list", "list_items"}:
                    raise PermissionError(f"Action '{action}' is blocked because server is in read-only mode.")
                client, profile = ctx.data_client(channel)
                res = client.manage_playlist(
                    action=action,
                    playlist_id=playlist_id,
                    max_results=max_results,
                    page_token=page_token,
                )
                return json_ok(res, profile=profile.slug)

            return run_safe(_run)

        return

    @mcp.tool(
        name="manage_playlist",
        description="List playlists, list items inside a playlist (list_items), create, add video (with deduplication), remove item, or reorder items.",
        annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    )
    def manage_playlist(
        action: Literal["list", "list_items", "create", "add_video", "remove_item", "reorder_item"],
        playlist_id: str | None = None,
        video_id: str | None = None,
        playlist_item_id: str | None = None,
        title: str | None = None,
        description: str = "",
        privacy_status: Literal["public", "unlisted", "private"] = "public",
        position: int | None = None,
        max_results: int = 25,
        page_token: str | None = None,
        skip_if_exists: bool = True,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.manage_playlist(
                action=action,
                playlist_id=playlist_id,
                video_id=video_id,
                playlist_item_id=playlist_item_id,
                title=title,
                description=description,
                privacy_status=privacy_status,
                position=position,
                max_results=max_results,
                page_token=page_token,
                skip_if_exists=skip_if_exists,
                dry_run=dry_run,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)
