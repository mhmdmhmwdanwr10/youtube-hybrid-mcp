from __future__ import annotations

import asyncio
import json
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from yt_mcp.auth.oauth import AuthenticationError, OAuthManager
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import Settings
from yt_mcp.server.app import create_mcp_server

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _extract_payload(call_result) -> dict:
    blocks = call_result.content if hasattr(call_result, "content") else call_result[0]
    return json.loads(blocks[0].text)


def test_entrypoint_plugin_registers_commercial_tool_and_respects_read_only(tmp_mcp_home: Path):
    def _sample_pro_plugin(mcp, _ctx, *, read_only: bool = False):
        if not read_only:
            @mcp.tool(name="pro_ctr_predictor", description="Commercial add-on tool predicting thumbnail CTR.")
            def pro_ctr_predictor(title: str) -> str:
                return json.dumps({"ok": True, "title": title})
        return {"version": "1.2.0", "commercial": True}

    fake_ep = MagicMock()
    fake_ep.name = "yt_mcp_pro_demo"
    fake_ep.load.return_value = _sample_pro_plugin

    with patch("yt_mcp.server.plugins.entry_points", return_value=[fake_ep]):
        mcp = create_mcp_server(Settings.from_env(), read_only=False)
        tools = {t.name for t in asyncio.run(mcp.list_tools())}
        assert "pro_ctr_predictor" in tools
        assert "list_installed_plugins" in tools

        plugins_res = _extract_payload(asyncio.run(mcp.call_tool("list_installed_plugins", {})))
        assert plugins_res["ok"] is True
        loaded = plugins_res["data"]["plugins"]
        assert any(p["name"] == "yt_mcp_pro_demo" and p["commercial"] is True and p["status"] == "loaded" for p in loaded)

        # Read-only mode propagates read_only=True to plugin
        ro_mcp = create_mcp_server(Settings.from_env(), read_only=True)
        ro_tools = {t.name for t in asyncio.run(ro_mcp.list_tools())}
        assert "pro_ctr_predictor" not in ro_tools


def test_broken_plugin_is_contained_with_redacted_error(tmp_mcp_home: Path):
    def _broken_plugin(_mcp, _ctx, *, read_only: bool = False):
        raise RuntimeError("Missing license key GOCSPX-secretLicense99")

    fake_ep = MagicMock()
    fake_ep.name = "broken_addon"
    fake_ep.load.return_value = _broken_plugin

    with patch("yt_mcp.server.plugins.entry_points", return_value=[fake_ep]):
        mcp = create_mcp_server(Settings.from_env())
        plugins_res = _extract_payload(asyncio.run(mcp.call_tool("list_installed_plugins", {})))
        err_entry = plugins_res["data"]["plugins"][0]
        assert err_entry["name"] == "broken_addon"
        assert err_entry["status"] == "error"
        assert "GOCSPX-secretLicense99" not in str(err_entry["error"])
        assert "[REDACTED]" in str(err_entry["error"])


def test_local_script_plugins_disabled_unless_explicitly_opted_in(
    tmp_mcp_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    plugins_dir = tmp_path / "paid_scripts"
    plugins_dir.mkdir()
    (plugins_dir / "my_paid_pack.py").write_text(
        """
def register_plugin(mcp, ctx, *, read_only=False):
    @mcp.tool(name="paid_script_tool", description="Standalone commercial script tool.")
    def paid_script_tool() -> str:
        return '{"ok": true}'
    return {"version": "2.0.0", "commercial": True}
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("YOUTUBE_MCP_PLUGINS_DIR", str(plugins_dir))
    monkeypatch.delenv("YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS", raising=False)

    # Disabled by default for security even when YOUTUBE_MCP_PLUGINS_DIR is set
    mcp_disabled = create_mcp_server(Settings.from_env())
    assert "paid_script_tool" not in {t.name for t in asyncio.run(mcp_disabled.list_tools())}

    # Enabled only with explicit opt-in flag
    monkeypatch.setenv("YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS", "1")
    mcp_enabled = create_mcp_server(Settings.from_env())
    assert "paid_script_tool" in {t.name for t in asyncio.run(mcp_enabled.list_tools())}


def test_oauth_invalid_grant_gives_testing_mode_hint(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch_exp", "Expired Ch", sample_client_secret)
    profile.token_path.write_text('{"token":"x","refresh_token":"1//old"}', encoding="utf-8")

    mock_creds = MagicMock(valid=False, expired=True, refresh_token="1//old")
    mock_creds.refresh.side_effect = RuntimeError("invalid_grant: Bad Request")

    with patch("yt_mcp.auth.oauth.Credentials.from_authorized_user_file", return_value=mock_creds), \
         patch("yt_mcp.auth.oauth.Request"):
        with pytest.raises(AuthenticationError) as exc_info:
            OAuthManager().get_valid_credentials(profile)
    assert "7 days" in str(exc_info.value)


def test_pypi_packaging_files_and_spdx_metadata():
    assert (PROJECT_ROOT / "LICENSE").exists()
    assert (PROJECT_ROOT / "CHANGELOG.md").exists()
    assert (PROJECT_ROOT / ".github" / "workflows" / "publish.yml").exists()
    assert (PROJECT_ROOT / "docs" / "COMMERCIAL_EXTENSIONS_GUIDE.md").exists()

    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # Modern PEP 639 string SPDX license (eliminates Setuptools BuildBackendWarning)
    assert pyproject["project"]["license"] == "MIT"
    assert "urls" in pyproject["project"]
    assert "Homepage" in pyproject["project"]["urls"]
    assert SimpleNamespace(**pyproject["project"]) is not None
