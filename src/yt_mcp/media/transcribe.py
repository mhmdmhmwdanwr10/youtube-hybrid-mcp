from __future__ import annotations

from pathlib import Path
from typing import Any

from yt_mcp.clients.youtube_data import VIDEO_EXTENSIONS
from yt_mcp.security.validators import validate_safe_file_path, validate_whisper_model


def _format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_srt(segments: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, seg in enumerate(segments, start=1):
        start_ts = _format_srt_timestamp(float(seg["start"]))
        end_ts = _format_srt_timestamp(float(seg["end"]))
        text = str(seg["text"]).strip()
        blocks.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
    return "\n".join(blocks)


def generate_srt_local(
    input_path: str | Path,
    output_srt: str | Path,
    *,
    model_size: str = "base",
    language: str | None = None,
    allowed_media_dir: Path | None = None,
) -> dict[str, Any]:
    src = validate_safe_file_path(
        input_path,
        allowed_extensions=VIDEO_EXTENSIONS | {".mp3", ".wav", ".m4a"},
        must_exist=True,
        allowed_dir=allowed_media_dir,
    )
    dst = validate_safe_file_path(
        output_srt,
        allowed_extensions={".srt"},
        must_exist=False,
        allowed_dir=allowed_media_dir,
    )
    validated_model = validate_whisper_model(model_size)

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {
            "success": False,
            "error": "faster-whisper is not installed.",
            "install_hint": "Install optional media extras: pip install 'youtube-hybrid-mcp[media]'",
        }

    model = WhisperModel(validated_model, device="cpu", compute_type="int8")
    raw_segments, info = model.transcribe(str(src), language=language)
    segments = [{"start": s.start, "end": s.end, "text": s.text} for s in raw_segments]
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(format_srt(segments), encoding="utf-8")
    return {
        "success": True,
        "output_srt": str(dst),
        "language": getattr(info, "language", language),
        "segment_count": len(segments),
    }
