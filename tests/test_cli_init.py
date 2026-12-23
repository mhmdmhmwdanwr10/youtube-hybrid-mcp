from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from yt_mcp.cli.main import build_client_snippets
from yt_mcp.cli.main import main as cli_main
from yt_mcp.config.profiles import ProfileManager


def test_build_client_snippets_covers_all_requested_clients():
    snippets = build_client_snippets(command="uvx", args=["youtube-hybrid-mcp"], http_url="http://127.0.0.1:8000/mcp")
    assert "mcp_json" in snippets
    assert "browser_mcp_json" in snippets
    assert "codex_toml" in snippets
    assert "langchain_langgraph" in snippets
    assert "crewai" in snippets

    parsed = json.loads(snippets["mcp_json"])
    assert "youtube-hybrid" in parsed["mcpServers"]
    browser_parsed = json.loads(snippets["browser_mcp_json"])
    chrome_args = browser_parsed["mcpServers"]["chrome-devtools"]["args"]
    assert any("--user-data-dir" in a for a in chrome_args)
    assert "--isolated" not in chrome_args
    assert "MultiServerMCPClient" in snippets["langchain_langgraph"]
    assert "MCPServerAdapter" in snippets["crewai"]
    assert "[mcp_servers.youtube-hybrid]" in snippets["codex_toml"]


def test_cli_init_non_interactive_and_doctor_and_quota(
    tmp_mcp_home: Path, sample_client_secret: Path, capsys
):
    with patch("yt_mcp.cli.main.OAuthManager") as mock_oauth_cls:
        mock_oauth = mock_oauth_cls.return_value
        mock_svc = MagicMock()
        mock_svc.channels().list().execute.return_value = {
            "items": [{"id": "UC_TEST_123", "snippet": {"title": "Demo Creator"}}]
        }
        mock_oauth.build_data_service.return_value = mock_svc

        exit_code = cli_main(
            [
                "init",
                "--slug",
                "demo_ch",
                "--name",
                "Demo Creator",
                "--secret",
                str(sample_client_secret),
                "--aliases",
                "1,demo",
            ]
        )

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "MultiServerMCPClient" in out
    assert "MCPServerAdapter" in out

    pm = ProfileManager(tmp_mcp_home)
    p = pm.resolve("demo_ch")
    assert p.channel_id == "UC_TEST_123"

    assert cli_main(["quota"]) == 0
    q_out = capsys.readouterr().out
    assert "10000" in q_out

    assert cli_main(["doctor"]) == 0
    d_out = capsys.readouterr().out
    assert "demo_ch" in d_out
    doc = json.loads(d_out)
    assert doc["skills_available"] is True
    assert "allowed_media_dir_configured" in doc
    assert "has_analytics_scope" in doc["profiles"][0]


def test_install_skills_copies_skills_to_custom_dest(tmp_path: Path):
    dest = tmp_path / "installed_skills"
    code = cli_main(["install-skills", "--target", "custom", "--dest", str(dest)])
    assert code == 0
    assert (dest / "yt-studio-upload" / "SKILL.md").exists()
    assert (dest / "yt-analytics-mastery" / "SKILL.md").exists()
    assert (dest / "yt-script" / "SKILL.md").exists()


def test_cli_init_setup_chrome_and_auto_port_selection(
    tmp_mcp_home: Path, sample_client_secret: Path, capsys
):
    from yt_mcp.cli.main import pick_studio_cdp_port

    with (
        patch("yt_mcp.browser.studio_controller._is_cdp_port_open", return_value=False),
        patch("yt_mcp.cli.main._is_tcp_port_busy", side_effect=lambda p: p == 9222),
    ):
        assert pick_studio_cdp_port(9222) == 9223

    with (
        patch("yt_mcp.cli.main.OAuthManager") as mock_oauth_cls,
        patch("yt_mcp.cli.main.launch_studio_chrome", return_value=9225) as mock_launch,
    ):
        mock_oauth = mock_oauth_cls.return_value
        mock_svc = MagicMock()
        mock_svc.channels().list().execute.return_value = {
            "items": [{"id": "UC_TEST_123", "snippet": {"title": "Demo Creator"}}]
        }
        mock_oauth.build_data_service.return_value = mock_svc

        exit_code = cli_main(
            [
                "init",
                "--slug",
                "demo_ch",
                "--name",
                "Demo Creator",
                "--secret",
                str(sample_client_secret),
                "--setup-chrome",
                "--chrome-port",
                "9225",
            ]
        )

    assert exit_code == 0
    mock_launch.assert_called_once()
    out = capsys.readouterr().out
    assert "9225" in out
