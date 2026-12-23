from __future__ import annotations

from typing import Any, Literal

import anyio
from mcp.server.mcpserver import MCPServer

from yt_mcp.media.ffmpeg_ops import extract_vertical_short, trim_dead_air
from yt_mcp.media.transcribe import generate_srt_local
from yt_mcp.server.context import WRITE_SAFE_ANNOTATIONS, ServerContext, json_ok, run_safe


def register_media_tools(mcp: MCPServer, ctx: ServerContext) -> None:
    @mcp.tool(
        name="trim_dead_air",
        description="Detect and remove silent dead-air pauses from a local video using FFmpeg before upload. Supports dry_run.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    async def trim_dead_air_tool(
        input_path: str,
        output_path: str,
        silence_db: int = -35,
        min_silence_sec: float = 0.8,
        dry_run: bool = False,
    ) -> Any:
        def _run() -> str:
            res = trim_dead_air(
                input_path,
                output_path,
                silence_db=silence_db,
                min_silence_sec=min_silence_sec,
                allowed_media_dir=ctx.settings.allowed_media_dir,
                dry_run=dry_run,
            )
            return json_ok(res)

        return await anyio.to_thread.run_sync(lambda: run_safe(_run))

    @mcp.tool(
        name="extract_short_clip",
        description="Extract a vertical 9:16 (1080x1920) YouTube Short segment from a long-form local video via FFmpeg. Supports dry_run.",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    async def extract_short_clip_tool(
        input_path: str,
        output_path: str,
        start_sec: float,
        end_sec: float,
        crop_mode: Literal["center", "pad"] = "center",
        dry_run: bool = False,
    ) -> Any:
        def _run() -> str:
            res = extract_vertical_short(
                input_path,
                output_path,
                start_sec=start_sec,
                end_sec=end_sec,
                crop_mode=crop_mode,
                allowed_media_dir=ctx.settings.allowed_media_dir,
                dry_run=dry_run,
            )
            return json_ok(res)

        return await anyio.to_thread.run_sync(lambda: run_safe(_run))

    @mcp.tool(
        name="generate_srt_local",
        description="Generate a local .srt subtitle file from a video/audio file using faster-whisper (requires optional [media] extra).",
        annotations=WRITE_SAFE_ANNOTATIONS,
    )
    async def generate_srt_local_tool(
        input_path: str,
        output_srt: str,
        model_size: Literal["tiny", "base", "small", "medium", "large-v2", "large-v3", "turbo"] = "base",
        language: str | None = None,
    ) -> Any:
        def _run() -> str:
            res = generate_srt_local(
                input_path,
                output_srt,
                model_size=model_size,
                language=language,
                allowed_media_dir=ctx.settings.allowed_media_dir,
            )
            return json_ok(res)

        return await anyio.to_thread.run_sync(lambda: run_safe(_run))
