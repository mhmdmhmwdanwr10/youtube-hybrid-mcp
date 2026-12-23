from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import Settings
from yt_mcp.security.validators import SecurityValidationError
from yt_mcp.server.app import create_mcp_server


def _extract_payload(call_result) -> dict:
    blocks = call_result.content if hasattr(call_result, "content") else call_result[0]
    return json.loads(blocks[0].text)


def test_studio_url_security_and_forbidden_zone_guards():
    from yt_mcp.browser.studio_controller import (
        assert_allowed_studio_url,
        assert_safe_studio_action,
    )

    assert assert_allowed_studio_url("https://studio.youtube.com/channel/UC123/analytics")
    for evil in (
        "https://mail.google.com/mail/u/0/",
        "https://myaccount.google.com/security",
        "http://127.0.0.1:8000",
        "file:///C:/Windows/win.ini",
        "javascript:alert(1)",
    ):
        with pytest.raises(SecurityValidationError):
            assert_allowed_studio_url(evil)

    for forbidden_target in (
        "Settings -> Permissions",
        "Delete forever",
        "#delete-forever-button",
        "AdSense payment settings",
    ):
        with pytest.raises(SecurityValidationError):
            assert_safe_studio_action(url="https://studio.youtube.com", target_text_or_selector=forbidden_target)


def test_parse_rendered_studio_analytics_extracts_ctr_impressions_and_sanitizes():
    from yt_mcp.browser.studio_controller import parse_rendered_studio_analytics

    rendered_text = """
    MedVenTure
    Channel analytics
    Last 28 days
    Impressions
    135
    Impressions click-through rate
    5.9%
    Views
    27
    Watch time (hours)
    0.4
    Average view duration
    1:26
    Returning viewers
    0
    New viewers
    —
    Realtime
    Updating live
    3
    Views · Last 48 hours
    How viewers find your videos
    YouTube search 55.6%
    Browse features 14.8%
    Suggested videos 0.0%
    """

    snap = parse_rendered_studio_analytics(
        rendered_text,
        url="https://studio.youtube.com/channel/UC75MzTPETxp3_6wB35FBOQQ/analytics/tab-reach_viewers/period-default",
        channel_name="MedVenTure\u202e",
    )
    assert snap["impressions"] == 135
    assert snap["ctr_percent"] == 5.9
    assert snap["views"] == 27
    assert snap["watch_time_hours"] == 0.4
    assert snap["avg_view_duration"] == "1:26"
    assert snap["returning_viewers"] == 0
    assert snap["new_viewers"] is None
    assert snap["realtime_48h_views"] == 3
    assert "\u202e" not in snap["channel_verified"]
    assert snap["security"]["untrusted_external_content"] is True


def test_studio_browser_tools_registered_and_read_only_filtered(
    tmp_mcp_home: Path, sample_client_secret: Path
):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("ch1", "MedVenTure", sample_client_secret, channel_id="UC75MzTPETxp3_6wB35FBOQQ")

    rw_mcp = create_mcp_server(Settings.from_env(), read_only=False)
    rw_tools = {t.name for t in asyncio.run(rw_mcp.list_tools())}
    assert {"studio_fetch_analytics", "studio_inspect_page", "studio_interact", "studio_upload_file"}.issubset(rw_tools)

    ro_mcp = create_mcp_server(Settings.from_env(), read_only=True)
    ro_tools = {t.name for t in asyncio.run(ro_mcp.list_tools())}
    assert {"studio_fetch_analytics", "studio_inspect_page"}.issubset(ro_tools)
    assert "studio_interact" not in ro_tools
    assert "studio_upload_file" not in ro_tools


def test_studio_fetch_analytics_uses_controller_and_caches_snapshot(
    tmp_mcp_home: Path, sample_client_secret: Path
):
    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("ch1", "MedVenTure", sample_client_secret, channel_id="UC75MzTPETxp3_6wB35FBOQQ")

    fake_snap = {
        "scope": "channel",
        "channel_id": "UC75MzTPETxp3_6wB35FBOQQ",
        "channel_verified": "MedVenTure",
        "impressions": 135,
        "ctr_percent": 5.9,
        "views": 27,
        "realtime_48h_views": 3,
        "security": {"untrusted_external_content": True, "injection_suspected": False},
    }

    mcp = create_mcp_server(Settings.from_env())
    with patch("yt_mcp.server.tools_browser.StudioBrowserController.fetch_analytics", return_value=fake_snap):
        res = _extract_payload(asyncio.run(mcp.call_tool("studio_fetch_analytics", {"channel": "ch1"})))

    assert res["ok"] is True
    assert res["data"]["ctr_percent"] == 5.9
    assert res["data"]["impressions"] == 135

    # Automatically persisted into local snapshot store too!
    stored = _extract_payload(asyncio.run(mcp.call_tool("get_latest_studio_snapshot", {"channel": "ch1"})))
    assert stored["data"]["available"] is True
    assert stored["data"]["snapshot"]["ctr_percent"] == 5.9
    assert MagicMock is not None


def test_cdp_port_probe_requires_devtools_json_and_falls_back_cleanly(tmp_path: Path):
    from yt_mcp.browser.studio_controller import StudioBrowserController, _is_cdp_port_open

    resp_404 = MagicMock(status=404)
    conn_404 = MagicMock()
    conn_404.getresponse.return_value = resp_404
    with patch("yt_mcp.browser.studio_controller.http.client.HTTPConnection", return_value=conn_404):
        assert _is_cdp_port_open(9222) is False

    resp_200 = MagicMock(status=200)
    resp_200.read.return_value = b'{"webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/abc"}'
    conn_200 = MagicMock()
    conn_200.getresponse.return_value = resp_200
    with patch("yt_mcp.browser.studio_controller.http.client.HTTPConnection", return_value=conn_200):
        assert _is_cdp_port_open(9222) is True

    # Even if CDP probe somehow returned True, connect_over_cdp failure falls back to launch_persistent_context.
    fallback_page = MagicMock()
    fallback_ctx = MagicMock()
    fallback_ctx.pages = [fallback_page]

    pw_instance = MagicMock()
    pw_instance.chromium.connect_over_cdp.side_effect = RuntimeError("Unexpected status 404")
    pw_instance.chromium.launch_persistent_context.return_value = fallback_ctx

    pw_ctx_mgr = MagicMock()
    pw_ctx_mgr.__enter__.return_value = pw_instance
    pw_ctx_mgr.__exit__.return_value = False

    ctrl = StudioBrowserController(home_dir=tmp_path, cdp_port=9222)
    with (
        patch("yt_mcp.browser.studio_controller._is_cdp_port_open", return_value=True),
        patch("playwright.sync_api.sync_playwright", return_value=pw_ctx_mgr),
    ):
        result = ctrl._with_page(lambda page: ("ok", page is fallback_page))

    assert result == ("ok", True)
    pw_instance.chromium.launch_persistent_context.assert_called_once()
    fallback_ctx.close.assert_called_once()

    # Fallback probe from occupied 9222 -> 9223 when default port is used
    from yt_mcp.browser.studio_controller import _find_open_cdp_port

    with patch(
        "yt_mcp.browser.studio_controller._is_cdp_port_open",
        side_effect=lambda port: port == 9223,
    ):
        assert _find_open_cdp_port(9222) == 9223
        assert _find_open_cdp_port(9333) is None


def test_fetch_analytics_wait_predicate_requires_hub_content_route_before_overview(tmp_path: Path):
    from yt_mcp.browser.studio_controller import StudioBrowserController

    captured_predicates: list[str] = []
    fake_page = MagicMock()
    fake_page.url = "https://studio.youtube.com/channel/UC75MzTPETxp3_6wB35FBOQQ/analytics/hub_content"

    def _capture_wait(js_fn, **_kwargs):
        captured_predicates.append(str(js_fn))

    fake_page.wait_for_function.side_effect = _capture_wait
    fake_page.evaluate.side_effect = [
        "MedVenTure\nThumbnail impressions\n135\nThumbnail click-through rate\n5.9%\nViews\n27",
        "MedVenTure",
        "Views\n27\nWatch time (hours)\n0.4\n48 hour views\n3",
    ]

    ctrl = StudioBrowserController(home_dir=tmp_path)
    with patch.object(ctrl, "_with_page", side_effect=lambda fn: fn(fake_page)):
        snap = ctrl.fetch_analytics(channel_id="UC75MzTPETxp3_6wB35FBOQQ", include_audience=True)

    assert len(captured_predicates) >= 2
    assert "hub_content" in captured_predicates[0]
    assert "hub_overview" in captured_predicates[1]
    assert snap["ctr_percent"] == 5.9
    assert snap["impressions"] == 135
    assert snap["watch_time_hours"] == 0.4
    assert snap["realtime_48h_views"] == 3


def test_studio_cdp_state_file_and_quiet_launch_args(tmp_path: Path):
    from yt_mcp.browser.studio_controller import (
        StudioBrowserController,
        _find_open_cdp_port,
        write_studio_cdp_state,
    )

    state_file = write_studio_cdp_state(tmp_path, 9225)
    assert state_file.exists()
    with patch(
        "yt_mcp.browser.studio_controller._is_cdp_port_open",
        side_effect=lambda port: port == 9225,
    ):
        assert _find_open_cdp_port(9222, home_dir=tmp_path) == 9225

    fake_page = MagicMock()
    fake_ctx = MagicMock()
    fake_ctx.pages = [fake_page]
    pw_instance = MagicMock()
    pw_instance.chromium.launch_persistent_context.return_value = fake_ctx
    pw_ctx_mgr = MagicMock()
    pw_ctx_mgr.__enter__.return_value = pw_instance
    pw_ctx_mgr.__exit__.return_value = False

    ctrl = StudioBrowserController(home_dir=tmp_path, cdp_port=9222, quiet=True)
    with (
        patch("yt_mcp.browser.studio_controller._find_open_cdp_port", return_value=None),
        patch("playwright.sync_api.sync_playwright", return_value=pw_ctx_mgr),
    ):
        res = ctrl._with_page(lambda _page: {"ok": True})

    assert res == {"ok": True}
    launch_kwargs = pw_instance.chromium.launch_persistent_context.call_args.kwargs
    assert any(a.startswith("--window-position=") for a in launch_kwargs["args"])
    assert "--disable-backgrounding-occluded-windows" in launch_kwargs["args"]


def test_parse_2026_studio_hub_content_and_overview_labels():
    from yt_mcp.browser.studio_controller import (
        merge_studio_snapshots,
        parse_rendered_studio_analytics,
    )

    hub_content_text = """
    MedVenTure
    Channel insights
    Key metrics
    Views
    27
    Thumbnail impressions
    135
    Thumbnail click-through rate
    5.9%
    Avg. view duration
    1:26
    Watch time from impressions (hours)
    0.1
    How viewers find your videos
    YouTube search
    55.6%
    Browse features
    14.8%
    Other YouTube features
    14.8%
    External
    11.1%
    Direct or unknown
    3.7%
    """
    hub_overview_text = """
    Channel insights
    Views
    27
    Watch time (hours)
    0.4
    Subscribers
    0
    48 hour views
    3
    Recent video performance
    Thumbnail click-through rate
    0%
    Average view duration
    0:03
    """

    primary = parse_rendered_studio_analytics(
        hub_content_text,
        url="https://studio.youtube.com/channel/UC75MzTPETxp3_6wB35FBOQQ/analytics/hub_content",
        channel_name="MedVenTure",
    )
    overview = parse_rendered_studio_analytics(
        hub_overview_text,
        url="https://studio.youtube.com/channel/UC75MzTPETxp3_6wB35FBOQQ/analytics/hub_overview",
        channel_name="MedVenTure",
    )
    merged = merge_studio_snapshots(primary, overview)

    assert merged["views"] == 27
    assert merged["impressions"] == 135
    assert merged["ctr_percent"] == 5.9
    assert merged["avg_view_duration"] == "1:26"
    assert merged["watch_time_hours"] == 0.4
    assert merged["realtime_48h_views"] == 3
    assert merged["traffic_sources"]["YouTube search"]["share_percent"] == 55.6
    assert merged["traffic_sources"]["Browse features"]["share_percent"] == 14.8
    assert merged["traffic_sources"]["Direct or unknown"]["share_percent"] == 3.7
