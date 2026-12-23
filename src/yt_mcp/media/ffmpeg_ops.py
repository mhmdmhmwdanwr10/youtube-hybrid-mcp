from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from yt_mcp.clients.youtube_data import VIDEO_EXTENSIONS
from yt_mcp.security.validators import validate_safe_file_path

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")


class MediaProcessingError(RuntimeError):
    """Raised when local FFmpeg media processing fails or inputs are invalid."""


def _resolve_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import static_ffmpeg

        static_ffmpeg.add_paths()
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
    except ImportError:
        pass
    raise MediaProcessingError(
        "ffmpeg binary not found in PATH. Install ffmpeg or 'pip install youtube-hybrid-mcp[media]'."
    )


def parse_silencedetect_output(stderr_text: str) -> list[dict[str, float]]:
    silences: list[dict[str, float]] = []
    pending_start: float | None = None
    for line in stderr_text.splitlines():
        m_start = _SILENCE_START_RE.search(line)
        if m_start:
            pending_start = float(m_start.group(1))
            continue
        m_end = _SILENCE_END_RE.search(line)
        if m_end and pending_start is not None:
            silences.append(
                {
                    "start": round(pending_start, 3),
                    "end": round(float(m_end.group(1)), 3),
                    "duration": round(float(m_end.group(2)), 3),
                }
            )
            pending_start = None
    return silences


def _build_keep_segments(silences: list[dict[str, float]], total_duration: float) -> list[tuple[float, float]]:
    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for s in silences:
        if s["start"] > cursor + 0.05:
            keeps.append((cursor, s["start"]))
        cursor = max(cursor, s["end"])
    if total_duration > cursor + 0.05:
        keeps.append((cursor, total_duration))
    return keeps


def trim_dead_air(
    input_path: str | Path,
    output_path: str | Path,
    *,
    silence_db: int = -35,
    min_silence_sec: float = 0.8,
    allowed_media_dir: Path | None = None,
    timeout_seconds: int = 600,
    dry_run: bool = False,
) -> dict[str, Any]:
    src = validate_safe_file_path(
        input_path,
        allowed_extensions=VIDEO_EXTENSIONS,
        must_exist=True,
        allowed_dir=allowed_media_dir,
    )
    dst = validate_safe_file_path(
        output_path,
        allowed_extensions=VIDEO_EXTENSIONS,
        must_exist=False,
        allowed_dir=allowed_media_dir,
    )
    ffmpeg_bin = _resolve_ffmpeg()
    detect_cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-i",
        str(src),
        "-af",
        f"silencedetect=noise={int(silence_db)}dB:d={float(min_silence_sec)}",
        "-f",
        "null",
        "-",
    ]
    if dry_run:
        return {
            "dry_run": True,
            "input_path": str(src),
            "output_path": str(dst),
            "silence_db": int(silence_db),
            "min_silence_sec": float(min_silence_sec),
            "timeout_seconds": int(timeout_seconds),
            "command": detect_cmd,
        }

    try:
        proc = subprocess.run(
            detect_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaProcessingError(f"ffmpeg silencedetect timed out after {timeout_seconds}s.") from exc

    stderr_text = proc.stderr or ""
    if "Audio:" not in stderr_text:
        return {
            "success": True,
            "trimmed": False,
            "reason": "no_audio_stream",
            "silence_segments": [],
            "message": "Video has no audio stream; nothing to trim.",
        }

    silences = parse_silencedetect_output(stderr_text)
    if not silences:
        return {
            "success": True,
            "trimmed": False,
            "silence_segments": [],
            "message": "No silence segments above threshold detected.",
        }

    dur_match = re.findall(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}\.\d+)", stderr_text)
    if not dur_match:
        raise MediaProcessingError("Could not determine video duration from ffmpeg output.")
    hh, mm, ss = dur_match[-1]
    total_duration = int(hh) * 3600 + int(mm) * 60 + float(ss)

    keeps = _build_keep_segments(silences, total_duration)
    if not keeps:
        raise MediaProcessingError("Entire video is below silence threshold; aborting trim.")

    filter_parts = []
    concat_inputs = []
    for idx, (s, e) in enumerate(keeps):
        filter_parts.append(f"[0:v]trim=start={s}:end={e},setpts=PTS-STARTPTS[v{idx}]")
        filter_parts.append(f"[0:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS[a{idx}]")
        concat_inputs.append(f"[v{idx}][a{idx}]")

    filter_complex = ";".join(filter_parts) + f";{''.join(concat_inputs)}concat=n={len(keeps)}:v=1:a=1[outv][outa]"
    dst.parent.mkdir(parents=True, exist_ok=True)
    trim_cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-i",
        str(src),
        "-filter_complex",
        filter_complex,
        "-map",
        "[outv]",
        "-map",
        "[outa]",
        str(dst),
    ]
    try:
        res = subprocess.run(
            trim_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaProcessingError(f"ffmpeg trim timed out after {timeout_seconds}s.") from exc
    if res.returncode != 0:
        raise MediaProcessingError(f"ffmpeg trim failed: {(res.stderr or '')[-400:]}")

    return {
        "success": True,
        "trimmed": True,
        "output_path": str(dst),
        "silence_segments_removed": len(silences),
        "kept_segments": len(keeps),
    }


def extract_vertical_short(
    input_path: str | Path,
    output_path: str | Path,
    *,
    start_sec: float,
    end_sec: float,
    crop_mode: Literal["center", "pad"] = "center",
    allowed_media_dir: Path | None = None,
    timeout_seconds: int = 600,
    dry_run: bool = False,
) -> dict[str, Any]:
    src = validate_safe_file_path(
        input_path,
        allowed_extensions=VIDEO_EXTENSIONS,
        must_exist=True,
        allowed_dir=allowed_media_dir,
    )
    dst = validate_safe_file_path(
        output_path,
        allowed_extensions=VIDEO_EXTENSIONS,
        must_exist=False,
        allowed_dir=allowed_media_dir,
    )
    if start_sec < 0 or end_sec <= start_sec:
        raise MediaProcessingError("start_sec must be >= 0 and end_sec must be > start_sec.")
    duration = end_sec - start_sec
    if duration > 180.0:
        raise MediaProcessingError("Shorts clip duration cannot exceed 180 seconds.")

    ffmpeg_bin = _resolve_ffmpeg()
    if crop_mode == "pad":
        vf = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2"
    else:
        # Scale up to cover 1080x1920 first so narrow portrait/square videos never crash crop.
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-ss",
        str(float(start_sec)),
        "-t",
        str(float(duration)),
        "-i",
        str(src),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        str(dst),
    ]
    if dry_run:
        return {
            "dry_run": True,
            "input_path": str(src),
            "output_path": str(dst),
            "duration_sec": round(duration, 2),
            "crop_mode": crop_mode,
            "timeout_seconds": int(timeout_seconds),
            "command": cmd,
        }

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaProcessingError(f"ffmpeg extract_vertical_short timed out after {timeout_seconds}s.") from exc
    if res.returncode != 0:
        raise MediaProcessingError(f"ffmpeg extract_vertical_short failed: {(res.stderr or '')[-400:]}")
    return {"success": True, "output_path": str(dst), "duration_sec": round(duration, 2)}
