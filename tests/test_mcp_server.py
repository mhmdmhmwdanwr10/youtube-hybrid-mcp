from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

from yt_mcp.config.profiles import ProfileManager
from yt_mcp.server.app import create_mcp_server, create_protected_http_app


def _extract_payload(call_result) -> dict:
    if hasattr(call_result, "content"):
        blocks = call_result.content
    elif isinstance(call_result, tuple):
        blocks = call_result[0]
    else:
        blocks = call_result
    return json.loads(blocks[0].text)


def test_mcp_server_registers_tools_annotations_resources_and_prompts(tmp_mcp_home: Path):
    mcp = create_mcp_server()
    tools = asyncio.run(mcp.list_tools())
    tool_map = {t.name: t for t in tools}

    expected_tools = {
        "list_channels",
        "add_channel_profile",
        "switch_channel",
        "get_quota_status",
        "advise_studio_action",
        "list_channel_videos",
        "get_video_details",
        "update_video_metadata",
        "update_video_localizations",
        "set_video_thumbnail",
        "upload_video_api",
        "manage_playlist",
        "list_captions",
        "upload_captions",
        "delete_captions",
        "get_video_transcript",
        "get_video_comments",
        "post_comment",
        "reply_to_comment",
        "moderate_comment",
        "get_channel_analytics",
        "get_video_retention",
        "search_competitor_videos",
        "trim_dead_air",
        "extract_short_clip",
        "generate_srt_local",
    }
    assert expected_tools.issubset(set(tool_map.keys()))

    assert tool_map["list_channel_videos"].annotations.read_only_hint is True
    assert tool_map["get_video_transcript"].annotations.read_only_hint is True
    assert tool_map["delete_captions"].annotations.destructive_hint is True
    assert tool_map["moderate_comment"].annotations.destructive_hint is True
    assert tool_map["update_video_metadata"].annotations.read_only_hint is False

    resources = asyncio.run(mcp.list_resources())
    res_uris = {str(r.uri) for r in resources}
    assert "youtube://channels" in res_uris
    assert "youtube://quota/status" in res_uris

    templates = asyncio.run(mcp.list_resource_templates())
    tpl_uris = {getattr(t, "uri_template", getattr(t, "uriTemplate", None)) for t in templates}
    assert "youtube://video/{video_id}/context" in tpl_uris

    prompts = asyncio.run(mcp.list_prompts())
    prompt_names = {p.name for p in prompts}
    assert {"optimize_video_seo", "diagnose_video_retention", "audit_channel_health"}.issubset(prompt_names)


def test_mcp_channel_and_quota_tools_end_to_end(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("main_ch", "Main Channel", sample_client_secret, aliases=["1"])

    mcp = create_mcp_server()
    payload = _extract_payload(asyncio.run(mcp.call_tool("list_channels", {})))
    assert payload["ok"] is True
    assert payload["data"]["active_profile"] == "main_ch"
    assert payload["data"]["channels"][0]["slug"] == "main_ch"

    q_payload = _extract_payload(asyncio.run(mcp.call_tool("get_quota_status", {})))
    assert q_payload["ok"] is True
    assert q_payload["data"]["remaining"] == 10000


def test_mcp_tool_redacts_secrets_in_errors(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("main_ch", "Main Channel", sample_client_secret)
    mcp = create_mcp_server()

    with patch("yt_mcp.server.context.OAuthManager.build_data_service", side_effect=RuntimeError("boom GOCSPX-secret99")):
        call_res = asyncio.run(mcp.call_tool("list_channel_videos", {}))
    assert getattr(call_res, "is_error", getattr(call_res, "isError", False)) is True
    payload = _extract_payload(call_res)
    assert payload["ok"] is False
    assert "GOCSPX-secret99" not in json.dumps(payload)
    assert "[REDACTED]" in payload["error"]["message"]


def test_all_tool_schemas_are_valid_json_schema(tmp_mcp_home: Path):
    mcp = create_mcp_server()
    tools = asyncio.run(mcp.list_tools())
    assert len(tools) >= 26
    for tool in tools:
        assert tool.description and len(tool.description.strip()) > 10
        schema = getattr(tool, "input_schema", getattr(tool, "inputSchema", {}))
        assert schema.get("type") == "object"
        assert isinstance(schema.get("properties"), dict)


def test_http_transport_requires_bearer_token(tmp_mcp_home: Path):
    mcp = create_mcp_server()
    app, token = create_protected_http_app(mcp, bearer_token="test-secret-token")
    assert token == "test-secret-token"
    client = TestClient(app)

    unauth = client.post("/mcp", json={})
    assert unauth.status_code == 401

    evil_origin = client.post(
        "/mcp",
        json={},
        headers={"Authorization": f"Bearer {token}", "Origin": "https://evil.example.com"},
    )
    assert evil_origin.status_code == 403


def test_server_read_only_excludes_all_mutating_tools(tmp_mcp_home: Path):
    mcp = create_mcp_server(read_only=True)
    tool_names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"list_channel_videos", "get_video_details", "get_video_transcript", "get_channel_analytics"}.issubset(tool_names)
    for mutating in (
        "update_video_metadata",
        "upload_video_api",
        "set_video_thumbnail",
        "delete_captions",
        "post_comment",
        "moderate_comment",
        "trim_dead_air",
    ):
        assert mutating not in tool_names


def test_server_toolsets_filters_registered_tools(tmp_mcp_home: Path):
    mcp = create_mcp_server(toolsets=["analytics", "captions"])
    tool_names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert "get_channel_analytics" in tool_names
    assert "get_video_transcript" in tool_names
    assert "trim_dead_air" not in tool_names
    assert "post_comment" not in tool_names


def test_validate_chapters_score_hook_and_ab_experiment_tools(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("main_ch", "Main Channel", sample_client_secret)
    mcp = create_mcp_server()

    ch_res = _extract_payload(
        asyncio.run(
            mcp.call_tool(
                "validate_chapters",
                {"chapters_text": "00:00 Intro\n00:35 Setup\n01:20 Core Demo"},
            )
        )
    )
    assert ch_res["ok"] is True
    assert ch_res["data"]["valid"] is True
    assert ch_res["data"]["chapter_count"] == 3

    hook_res = _extract_payload(
        asyncio.run(
            mcp.call_tool(
                "score_hook",
                {"hook_text": "Why 90% of creators lose viewers in the first 12 seconds"},
            )
        )
    )
    assert hook_res["ok"] is True
    assert "score" in hook_res["data"]

    ab_create = _extract_payload(
        asyncio.run(
            mcp.call_tool(
                "track_ab_experiment",
                {
                    "action": "create",
                    "video_id": "dQw4w9WgXcQ",
                    "variant_a": "Old Boring Title",
                    "variant_b": "Why Everyone Misses This",
                },
            )
        )
    )
    assert ab_create["ok"] is True
    exp_id = ab_create["data"]["experiment_id"]

    ab_list = _extract_payload(
        asyncio.run(mcp.call_tool("track_ab_experiment", {"action": "list"}))
    )
    assert any(e["id"] == exp_id for e in ab_list["data"]["experiments"])


def test_bulk_update_typed_schema_and_list_video_snapshots_tool(
    tmp_mcp_home: Path, sample_client_secret: Path
):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("main_ch", "Main Channel", sample_client_secret)
    mcp = create_mcp_server()
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}

    assert "list_video_snapshots" in tools
    bulk_schema = getattr(tools["bulk_update_metadata"], "input_schema", getattr(tools["bulk_update_metadata"], "inputSchema", {}))
    schema_text = json.dumps(bulk_schema)
    assert "video_id" in schema_text
    assert "title" in schema_text

    # Save a snapshot manually and retrieve via list_video_snapshots
    snap_dir = tmp_mcp_home / "snapshots" / "main_ch" / "dQw4w9WgXcQ"
    snap_dir.mkdir(parents=True)
    (snap_dir / "20261223T010000_000001.json").write_text(
        json.dumps({"snapshot_id": "20261223T010000_000001", "video_id": "dQw4w9WgXcQ", "snippet": {"title": "Saved"}}),
        encoding="utf-8",
    )
    snap_res = _extract_payload(
        asyncio.run(mcp.call_tool("list_video_snapshots", {"video_id": "dQw4w9WgXcQ"}))
    )
    assert snap_res["ok"] is True
    assert snap_res["data"]["snapshots"][0]["snapshot_id"] == "20261223T010000_000001"
