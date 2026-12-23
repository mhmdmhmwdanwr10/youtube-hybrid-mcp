from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import (
    DESTRUCTIVE_ANNOTATIONS,
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)


def register_comment_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="get_video_comments",
        description="Fetch paginated top-level comments and reply counts for a video (viewer text is tagged as untrusted external data and safely capped).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_video_comments(
        video_id: str,
        max_results: int = 20,
        order: Literal["time", "relevance"] = "relevance",
        page_token: str | None = None,
        max_chars_per_comment: int = 600,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.get_video_comments(
                video_id=video_id,
                max_results=max_results,
                order=order,
                page_token=page_token,
                max_chars_per_comment=max_chars_per_comment,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    if read_only:
        return

    @mcp.tool(
        name="post_comment",
        description="Post a new top-level comment on a video (use yt-studio-engage skill to Pin or Heart afterward). Supports dry_run.",
        annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    )
    def post_comment(
        video_id: str,
        text: str,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.post_comment(video_id=video_id, text=text, dry_run=dry_run)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="reply_to_comment",
        description="Reply to an existing YouTube comment thread. Supports dry_run preview.",
        annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    )
    def reply_to_comment(
        parent_comment_id: str,
        text: str,
        dry_run: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.reply_to_comment(parent_comment_id=parent_comment_id, text=text, dry_run=dry_run)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    @mcp.tool(
        name="moderate_comment",
        description="Set moderation status ('published', 'heldForReview', 'rejected') on a comment. Rejecting requires confirm=True.",
        annotations=DESTRUCTIVE_ANNOTATIONS,
    )
    def moderate_comment(
        comment_id: str,
        action: Literal["published", "heldForReview", "rejected"],
        ban_author: bool = False,
        confirm: bool = False,
        channel: str | None = None,
    ) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.moderate_comment(
                comment_id=comment_id,
                action=action,
                ban_author=ban_author,
                confirm=confirm,
            )
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)
