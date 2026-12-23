from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from yt_mcp.clients.transcripts import TranscriptService
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import Settings
from yt_mcp.media.ffmpeg_ops import extract_vertical_short, trim_dead_air
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.server.app import create_mcp_server, create_protected_http_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_real_mcp_stdio_subprocess_roundtrip(tmp_mcp_home: Path, sample_client_secret: Path):
    """Spawn the actual MCP server over stdio pipes and exercise real MCP protocol calls."""
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("e2e_ch", "E2E Test Channel", sample_client_secret, aliases=["1"])

    async def _run() -> None:
        env = dict(os.environ)
        env["YOUTUBE_MCP_HOME"] = str(tmp_mcp_home)
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "yt_mcp", "serve", "--transport", "stdio"],
            env=env,
        )
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                init_res = await session.initialize()
                assert init_res.server_info.name == "youtube-hybrid-mcp"

                tools_res = await session.list_tools()
                tool_names = {t.name for t in tools_res.tools}
                assert len(tool_names) >= 32
                assert "list_channels" in tool_names
                assert "get_video_transcript" in tool_names
                assert "list_video_snapshots" in tool_names

                ch_call = await session.call_tool("list_channels", {})
                ch_json = json.loads(ch_call.content[0].text)
                assert ch_json["ok"] is True
                assert ch_json["data"]["active_profile"] == "e2e_ch"

                quota_call = await session.call_tool("get_quota_status", {})
                quota_json = json.loads(quota_call.content[0].text)
                assert quota_json["ok"] is True
                assert quota_json["data"]["remaining"] == 10000

                studio_call = await session.call_tool("advise_studio_action", {"task_type": "upload_public"})
                studio_json = json.loads(studio_call.content[0].text)
                assert studio_json["ok"] is True
                assert studio_json["data"]["recommended_skill"] == "yt-studio-upload"

                chap_call = await session.call_tool(
                    "validate_chapters",
                    {"chapters_text": "00:00 Intro\n00:25 Demo\n01:00 Summary"},
                )
                assert json.loads(chap_call.content[0].text)["data"]["valid"] is True

                skill_doc = await session.read_resource("youtube://skills/yt-studio-upload")
                assert "studio.youtube.com" in skill_doc.contents[0].text

                res_list = await session.list_resources()
                assert any(str(r.uri) == "youtube://channels" for r in res_list.resources)

                ch_resource = await session.read_resource("youtube://channels")
                assert "e2e_ch" in ch_resource.contents[0].text

                prompts_res = await session.list_prompts()
                assert any(p.name == "optimize_video_seo" for p in prompts_res.prompts)

    asyncio.run(_run())


def test_real_http_streamable_server_auth_and_handshake(tmp_mcp_home: Path, sample_client_secret: Path):
    """Start a real live Uvicorn streamable-http server on localhost and test Bearer auth + MCP initialize."""
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("http_ch", "HTTP Channel", sample_client_secret)

    mcp = create_mcp_server(Settings.from_env())
    token = "real-e2e-bearer-token-123"
    app, _ = create_protected_http_app(mcp, host="127.0.0.1", bearer_token=token)
    port = _find_free_port()

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}/mcp"
    try:
        # Wait until port is listening
        deadline = time.time() + 10.0
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)

        init_body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "e2e-test", "version": "1.0"},
            },
        }
        raw_body = json.dumps(init_body).encode("utf-8")
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }

        def _post(extra_headers: dict[str, str] | None = None) -> tuple[int, str]:
            req_headers = {**headers, **(extra_headers or {})}
            req = urllib.request.Request(url, data=raw_body, headers=req_headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    return resp.status, resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as err:
                return err.code, err.read().decode("utf-8", errors="replace")

        code_no_auth, _ = _post()
        assert code_no_auth == 401

        code_bad_auth, _ = _post({"Authorization": "Bearer wrong-token"})
        assert code_bad_auth == 403

        code_ok, body_ok = _post({"Authorization": f"Bearer {token}"})
        assert code_ok == 200
        assert "youtube-hybrid-mcp" in body_ok
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_real_ffmpeg_silence_trim_and_vertical_short(tmp_path: Path):
    """Synthesize a real MP4 with 2s tone + 2s silence + 2s tone, then run real FFmpeg trim and 9:16 crop."""
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        pytest.skip("ffmpeg/ffprobe not available on PATH")

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    src_mp4 = media_dir / "synthetic_talk.mp4"
    trimmed_mp4 = media_dir / "trimmed.mp4"
    short_mp4 = media_dir / "short_9_16.mp4"

    # Build real 6-second 1280x720 MP4: 2s 440Hz + 2s silence + 2s 880Hz
    gen_cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=6:size=1280x720:rate=30",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono:d=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=880:duration=2",
        "-filter_complex",
        "[1:a][2:a][3:a]concat=n=3:v=0:a=1[aout]",
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(src_mp4),
    ]
    gen_res = subprocess.run(gen_cmd, capture_output=True, text=True, check=False)
    assert gen_res.returncode == 0, f"Synthetic generation failed: {gen_res.stderr}"
    assert src_mp4.exists()

    # 1. Real trim_dead_air (removes the 2s middle silence)
    trim_res = trim_dead_air(
        src_mp4,
        trimmed_mp4,
        silence_db=-35,
        min_silence_sec=1.0,
        allowed_media_dir=media_dir,
        dry_run=False,
    )
    assert trim_res["success"] is True
    assert trim_res["trimmed"] is True
    assert trimmed_mp4.exists()

    probe_dur = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(trimmed_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    out_dur = float(probe_dur.stdout.strip())
    assert 3.5 <= out_dur <= 4.6, f"Expected ~4.0s after removing 2s silence, got {out_dur}s"

    # 2. Real extract_vertical_short (9:16 1080x1920)
    short_res = extract_vertical_short(
        src_mp4,
        short_mp4,
        start_sec=0.5,
        end_sec=2.5,
        crop_mode="center",
        allowed_media_dir=media_dir,
        dry_run=False,
    )
    assert short_res["success"] is True
    assert short_mp4.exists()

    probe_dim = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            str(short_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe_dim.stdout.strip() == "1080x1920"

    # 3. Real audio-less (-an) screen recording must NOT crash trim_dead_air
    silent_mp4 = media_dir / "no_audio.mp4"
    no_audio_res = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=640x360:rate=15",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(silent_mp4),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert no_audio_res.returncode == 0
    trim_silent = trim_dead_air(
        silent_mp4,
        media_dir / "no_audio_out.mp4",
        allowed_media_dir=media_dir,
        dry_run=False,
    )
    assert trim_silent["success"] is True
    assert trim_silent["reason"] == "no_audio_stream"


def test_real_cli_subprocesses_doctor_and_quota(tmp_mcp_home: Path, sample_client_secret: Path):
    """Run the actual yt-mcp CLI as OS subprocesses."""
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("cli_ch", "CLI Channel", sample_client_secret)

    env = dict(os.environ)
    env["YOUTUBE_MCP_HOME"] = str(tmp_mcp_home)

    doc = subprocess.run(
        [sys.executable, "-m", "yt_mcp", "doctor"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc.returncode == 0
    doc_json = json.loads(doc.stdout)
    assert doc_json["active_profile"] == "cli_ch"

    quota = subprocess.run(
        [sys.executable, "-m", "yt_mcp", "quota"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert quota.returncode == 0
    quota_json = json.loads(quota.stdout)
    assert quota_json["remaining"] == 10000


def test_real_youtube_transcript_live_network_zero_quota(tmp_path: Path):
    """Fetch an actual public YouTube transcript from youtube.com (0 API quota, read-only)."""
    cache = ResponseCache(tmp_path / "state.sqlite")
    svc = TranscriptService(cache)
    try:
        res = svc.fetch("jNQXAC9IVRw", languages=["en"])
    except RuntimeError as exc:
        if any(k in str(exc).lower() for k in ("network", "connection", "timeout", "nodename", "name resolution")):
            pytest.skip(f"No outbound YouTube network connectivity in this environment: {exc}")
        raise

    assert res["video_id"] == "jNQXAC9IVRw"
    assert res["quota_cost"] == 0
    assert res["segment_count"] > 0
    assert any("elephant" in seg["text"].lower() or "zoo" in seg["text"].lower() for seg in res["segments"])

    # Second call must come straight from SQLite cache
    res_cached = svc.fetch("jNQXAC9IVRw", languages=["en"])
    assert res_cached["cached"] is True


@pytest.mark.skipif(
    os.environ.get("YOUTUBE_MCP_RUN_LIVE") != "1",
    reason="Set YOUTUBE_MCP_RUN_LIVE=1 after running `yt-mcp init` to test live YouTube Data & Analytics APIs (read-only).",
)
def test_live_youtube_api_readonly():
    """Optional read-only live API smoke test against the user's configured active channel."""
    from yt_mcp.server.context import ServerContext

    ctx = ServerContext()
    data_client, profile = ctx.data_client()
    videos = data_client.list_channel_videos(max_results=3)
    assert "videos" in videos
    assert profile.slug

    analytics_client, _ = ctx.analytics_client()
    overview = analytics_client.get_channel_overview(days=7)
    assert "summary" in overview
