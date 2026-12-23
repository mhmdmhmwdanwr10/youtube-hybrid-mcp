from __future__ import annotations

from typing import Any, Literal

import anyio
from mcp.server.mcpserver import MCPServer

from yt_mcp.browser.studio_controller import StudioBrowserController
from yt_mcp.server.context import (
    DESTRUCTIVE_ANNOTATIONS,
    READ_ONLY_ANNOTATIONS,
    WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    ServerContext,
    json_ok,
    run_safe,
)


def register_browser_tools(mcp: MCPServer, ctx: ServerContext, *, read_only: bool = False) -> None:
    @mcp.tool(
        name="studio_fetch_analytics",
        description="Fast remote-control extraction of live YouTube Studio Analytics (Impressions, CTR%, Views, AVD, Returning vs New viewers, Real-time 48h) directly via Chrome DOM in seconds (0 API quota).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def studio_fetch_analytics(
        video_id: str | None = None,
        include_audience: bool = False,
        cdp_port: int = 9222,
        channel: str | None = None,
    ) -> Any:
        def _work() -> str:
            profile = ctx.resolve_profile(channel)
            ctrl = StudioBrowserController(home_dir=ctx.settings.home_dir, cdp_port=cdp_port)
            snap = ctrl.fetch_analytics(
                channel_id=profile.channel_id,
                video_id=video_id,
                include_audience=include_audience,
            )
            if not snap.get("login_required"):
                ctx.cache.set(
                    profile.slug,
                    "studio.latest_snapshot",
                    {},
                    resource_type="studio_snapshot",
                    resource_id=video_id or profile.channel_id,
                    payload=snap,
                    ttl_seconds=86400,
                )
            return json_ok(snap, profile=profile.slug)

        return await anyio.to_thread.run_sync(lambda: run_safe(_work))

    @mcp.tool(
        name="studio_inspect_page",
        description="Open or inspect any https://studio.youtube.com/* page via Chrome DOM & interactive controls (no slow screenshots needed; strictly sandboxed to Studio).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def studio_inspect_page(
        url: str | None = None,
        include_html_snippet: bool = False,
        max_chars: int = 8000,
        cdp_port: int = 9222,
    ) -> Any:
        def _work() -> str:
            ctrl = StudioBrowserController(home_dir=ctx.settings.home_dir, cdp_port=cdp_port)
            res = ctrl.inspect_page(
                url=url,
                include_html_snippet=include_html_snippet,
                max_chars=max_chars,
            )
            return json_ok(res)

        return await anyio.to_thread.run_sync(lambda: run_safe(_work))

    if read_only:
        return

    @mcp.tool(
        name="studio_interact",
        description="Perform fast remote-control DOM actions (click/fill/press/wait) inside https://studio.youtube.com/* with forbidden-zone blocking and confirm=True for Publish/Save.",
        annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
    )
    async def studio_interact(
        action: Literal["click", "fill", "press", "wait"],
        selector: str = "",
        text: str | None = None,
        url: str | None = None,
        confirm: bool = False,
        dry_run: bool = False,
        cdp_port: int = 9222,
    ) -> Any:
        def _work() -> str:
            ctrl = StudioBrowserController(home_dir=ctx.settings.home_dir, cdp_port=cdp_port)
            res = ctrl.interact(
                action=action,
                selector=selector,
                text=text,
                url=url,
                confirm=confirm,
                dry_run=dry_run,
            )
            return json_ok(res)

        return await anyio.to_thread.run_sync(lambda: run_safe(_work))

    @mcp.tool(
        name="studio_upload_file",
        description="Attach a local video file to YouTube Studio's upload dialog via Chrome (bypasses 1,600-unit API quota cap and OAuth Private lock; respects YOUTUBE_MCP_ALLOWED_MEDIA_DIR).",
        annotations=DESTRUCTIVE_ANNOTATIONS,
    )
    async def studio_upload_file(
        video_path: str,
        dry_run: bool = False,
        cdp_port: int = 9222,
        channel: str | None = None,
    ) -> Any:
        def _work() -> str:
            profile = ctx.resolve_profile(channel)
            ctrl = StudioBrowserController(home_dir=ctx.settings.home_dir, cdp_port=cdp_port, quiet=False)
            res = ctrl.upload_file(
                video_path,
                channel_id=profile.channel_id,
                allowed_media_dir=ctx.settings.allowed_media_dir,
                dry_run=dry_run,
            )
            return json_ok(res, profile=profile.slug)

        return await anyio.to_thread.run_sync(lambda: run_safe(_work))
