from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from yt_mcp.media.ffmpeg_ops import (
    MediaProcessingError,
    extract_vertical_short,
    parse_silencedetect_output,
    trim_dead_air,
)
from yt_mcp.media.transcribe import format_srt, generate_srt_local
from yt_mcp.security.validators import SecurityValidationError


def test_parse_silencedetect_output():
    stderr = """
    [silencedetect @ 0x1] silence_start: 2.500
    [silencedetect @ 0x1] silence_end: 4.000 | silence_duration: 1.500
    [silencedetect @ 0x1] silence_start: 10.000
    [silencedetect @ 0x1] silence_end: 11.250 | silence_duration: 1.250
    """
    silences = parse_silencedetect_output(stderr)
    assert len(silences) == 2
    assert silences[0] == {"start": 2.5, "end": 4.0, "duration": 1.5}
    assert silences[1] == {"start": 10.0, "end": 11.25, "duration": 1.25}


def test_trim_dead_air_dry_run_and_path_jail(tmp_path: Path):
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src = media_dir / "raw.mp4"
    src.write_bytes(b"mp4data")
    out = media_dir / "clean.mp4"

    # Path outside jail blocked
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"mp4data")
    with pytest.raises(SecurityValidationError):
        trim_dead_air(outside, out, allowed_media_dir=media_dir, dry_run=True)

    with patch("yt_mcp.media.ffmpeg_ops._resolve_ffmpeg", return_value="ffmpeg"):
        res = trim_dead_air(src, out, allowed_media_dir=media_dir, dry_run=True)
    assert res["dry_run"] is True
    assert res["command"][0] == "ffmpeg"


def test_extract_vertical_short_validation_and_dry_run(tmp_path: Path):
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src = media_dir / "long.mp4"
    src.write_bytes(b"mp4data")
    out = media_dir / "short.mp4"

    with pytest.raises(MediaProcessingError):
        extract_vertical_short(src, out, start_sec=50.0, end_sec=40.0, allowed_media_dir=media_dir, dry_run=True)

    with patch("yt_mcp.media.ffmpeg_ops._resolve_ffmpeg", return_value="ffmpeg"):
        res = extract_vertical_short(
            src,
            out,
            start_sec=10.0,
            end_sec=45.0,
            crop_mode="center",
            allowed_media_dir=media_dir,
            dry_run=True,
        )
    assert res["dry_run"] is True
    cmd_str = " ".join(res["command"])
    assert "1080" in cmd_str and "1920" in cmd_str


def test_format_srt_and_missing_whisper_graceful(tmp_path: Path):
    srt_text = format_srt(
        [
            {"start": 0.0, "end": 2.5, "text": "First line"},
            {"start": 65.125, "end": 68.0, "text": "Second line"},
        ]
    )
    assert "00:00:00,000 --> 00:00:02,500" in srt_text
    assert "00:01:05,125 --> 00:01:08,000" in srt_text

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src = media_dir / "talk.mp4"
    src.write_bytes(b"mp4")
    out_srt = media_dir / "talk.srt"

    with patch.dict("sys.modules", {"faster_whisper": None}):
        res = generate_srt_local(src, out_srt, allowed_media_dir=media_dir)
    assert res["success"] is False
    assert "youtube-hybrid-mcp[media]" in res["install_hint"]


def test_trim_dead_air_handles_video_without_audio_stream_and_passes_timeout(tmp_path: Path):
    from unittest.mock import MagicMock

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src = media_dir / "silent_screen.mp4"
    src.write_bytes(b"mp4data")
    out = media_dir / "clean.mp4"

    # Simulated ffmpeg output where video has NO audio stream
    proc_no_audio = MagicMock(
        returncode=0,
        stderr="Stream #0:0(und): Video: h264, yuv420p, 1280x720\nDuration: 00:00:05.00\n",
    )
    with patch("yt_mcp.media.ffmpeg_ops._resolve_ffmpeg", return_value="ffmpeg"), \
         patch("yt_mcp.media.ffmpeg_ops.subprocess.run", return_value=proc_no_audio) as mock_run:
        res = trim_dead_air(src, out, allowed_media_dir=media_dir, timeout_seconds=120, dry_run=False)

    assert res["success"] is True
    assert res["trimmed"] is False
    assert res["reason"] == "no_audio_stream"
    assert mock_run.call_args.kwargs["timeout"] == 120


def test_extract_vertical_short_handles_video_without_audio_and_timeout(tmp_path: Path):
    from unittest.mock import MagicMock

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src = media_dir / "silent.mp4"
    src.write_bytes(b"mp4data")
    out = media_dir / "short.mp4"

    with patch("yt_mcp.media.ffmpeg_ops._resolve_ffmpeg", return_value="ffmpeg"), \
         patch("yt_mcp.media.ffmpeg_ops.subprocess.run", return_value=MagicMock(returncode=0)) as mock_run:
        res = extract_vertical_short(
            src,
            out,
            start_sec=0.0,
            end_sec=3.0,
            allowed_media_dir=media_dir,
            timeout_seconds=90,
            dry_run=False,
        )
    assert res["success"] is True
    assert mock_run.call_args.kwargs["timeout"] == 90
