"""Local media processing pipeline (FFmpeg silence removal, 9:16 Shorts crop, optional Whisper SRT)."""

from yt_mcp.media.ffmpeg_ops import (
    MediaProcessingError,
    extract_vertical_short,
    parse_silencedetect_output,
    trim_dead_air,
)
from yt_mcp.media.transcribe import format_srt, generate_srt_local

__all__ = [
    "MediaProcessingError",
    "extract_vertical_short",
    "format_srt",
    "generate_srt_local",
    "parse_silencedetect_output",
    "trim_dead_air",
]
