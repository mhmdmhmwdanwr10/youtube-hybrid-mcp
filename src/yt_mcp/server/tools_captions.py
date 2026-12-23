from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from yt_mcp.server.context import (
    DESTRUCTIVE_ANNOTATIONS,
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)


def register_caption_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="list_captions",
        description="List caption tracks attached to one of your channel's YouTube videos.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_captions(video_id: str, channel: str | None = None) -> str:
        def _run() -> str:
            client, profile = ctx.data_client(channel)
            res = client.list_captions(video_id=video_id)
            return json_ok(res, profile=profile.slug)

        return run_safe(_run)

    if not read_only:
        @mcp.tool(
            name="upload_captions",
            description="Upload a .srt or .vtt subtitle file to a YouTube video (400 quota units; supports dry_run preview).",
            annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
        )
        def upload_captions(
            video_id: str,
            language: str,
            file_path: str,
            name: str = "",
            is_draft: bool = False,
            dry_run: bool = False,
            channel: str | None = None,
        ) -> str:
            def _run() -> str:
                client, profile = ctx.data_client(channel)
                res = client.upload_captions(
                    video_id=video_id,
                    language=language,
                    file_path=file_path,
                    name=name,
                    is_draft=is_draft,
                    dry_run=dry_run,
                )
                return json_ok(res, profile=profile.slug)

            return run_safe(_run)

        @mcp.tool(
            name="delete_captions",
            description="Delete a YouTube caption track permanently. Requires confirm=True.",
            annotations=DESTRUCTIVE_ANNOTATIONS,
        )
        def delete_captions(
            caption_id: str,
            confirm: bool = False,
            channel: str | None = None,
        ) -> str:
            def _run() -> str:
                client, profile = ctx.data_client(channel)
                res = client.delete_captions(caption_id=caption_id, confirm=confirm)
                return json_ok(res, profile=profile.slug)

            return run_safe(_run)

    @mcp.tool(
        name="get_video_transcript",
        description="Fetch paginated/filtered transcript with timestamps of ANY public YouTube video at 0 API quota cost (supports offset, limit, start_sec, end_sec, search_query, max_chars).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def get_video_transcript(
        video_id_or_url: str,
        languages: list[str] | None = None,
        offset: int = 0,
        limit: int = 200,
        start_sec: float | None = None,
        end_sec: float | None = None,
        search_query: str | None = None,
        max_chars: int = 12000,
    ) -> str:
        def _run() -> str:
            res = ctx.transcripts.fetch(
                video_id_or_url,
                languages=languages,
                offset=offset,
                limit=limit,
                start_sec=start_sec,
                end_sec=end_sec,
                search_query=search_query,
                max_chars=max_chars,
            )
            return json_ok(res)

        return run_safe(_run)
