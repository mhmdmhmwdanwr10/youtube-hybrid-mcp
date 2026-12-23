from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from yt_mcp.auth.oauth import AuthenticationError, OAuthManager
from yt_mcp.auth.scopes import CORE_SCOPES, MONETARY_SCOPE, get_scopes_for_profile
from yt_mcp.config.profiles import ProfileManager


def test_get_scopes_for_profile():
    assert "https://www.googleapis.com/auth/youtube.force-ssl" in CORE_SCOPES
    assert "https://www.googleapis.com/auth/yt-analytics.readonly" in CORE_SCOPES
    assert MONETARY_SCOPE not in get_scopes_for_profile(False)
    assert MONETARY_SCOPE in get_scopes_for_profile(True)


def test_oauth_loads_and_saves_json_token_never_pickle(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)

    mock_creds = MagicMock()
    mock_creds.valid = True
    mock_creds.expired = False
    mock_creds.to_json.return_value = json.dumps({"token": "ya29.fake", "refresh_token": "1//fake"})

    with patch("yt_mcp.auth.oauth.InstalledAppFlow") as mock_flow_cls:
        mock_flow = MagicMock()
        mock_flow.run_local_server.return_value = mock_creds
        mock_flow_cls.from_client_secrets_file.return_value = mock_flow

        oauth = OAuthManager()
        creds = oauth.authorize_profile(profile, open_browser=False)

    assert creds is mock_creds
    assert profile.token_path.exists()
    assert profile.token_path.suffix == ".json"
    mock_flow.run_local_server.assert_called_once()
    call_kwargs = mock_flow.run_local_server.call_args.kwargs
    assert call_kwargs["host"] == "127.0.0.1"
    assert call_kwargs["open_browser"] is False


def test_oauth_refreshes_expired_token_and_persists(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)
    profile.token_path.write_text(json.dumps({"token": "old", "refresh_token": "1//refresh"}), encoding="utf-8")

    mock_creds = MagicMock()
    mock_creds.valid = False
    mock_creds.expired = True
    mock_creds.refresh_token = "1//refresh"
    mock_creds.to_json.return_value = json.dumps({"token": "new_token", "refresh_token": "1//refresh"})

    with patch("yt_mcp.auth.oauth.Credentials.from_authorized_user_file", return_value=mock_creds), \
         patch("yt_mcp.auth.oauth.Request"):
        oauth = OAuthManager()
        creds = oauth.get_valid_credentials(profile)

    mock_creds.refresh.assert_called_once()
    assert json.loads(profile.token_path.read_text(encoding="utf-8"))["token"] == "new_token"
    assert creds is mock_creds


def test_oauth_missing_token_raises_actionable_error_without_blocking_server(
    tmp_mcp_home: Path, sample_client_secret: Path
):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)

    oauth = OAuthManager()
    with pytest.raises(AuthenticationError) as exc_info:
        oauth.get_valid_credentials(profile)

    assert "yt-mcp auth --profile ch1" in str(exc_info.value)


def test_oauth_refresh_failure_redacts_secrets(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)
    profile.token_path.write_text("{}", encoding="utf-8")

    mock_creds = MagicMock()
    mock_creds.valid = False
    mock_creds.expired = True
    mock_creds.refresh_token = "1//refresh"
    mock_creds.refresh.side_effect = RuntimeError("invalid_grant with GOCSPX-leak123")

    with patch("yt_mcp.auth.oauth.Credentials.from_authorized_user_file", return_value=mock_creds), \
         patch("yt_mcp.auth.oauth.Request"):
        oauth = OAuthManager()
        with pytest.raises(AuthenticationError) as exc_info:
            oauth.get_valid_credentials(profile)

    assert "GOCSPX-leak123" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


def test_oauth_headless_manual_redirect_exchange(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ssh_ch", "SSH Channel", sample_client_secret)

    mock_creds = MagicMock()
    mock_creds.to_json.return_value = json.dumps({"token": "ya29.headless", "refresh_token": "1//headless"})

    with patch("yt_mcp.auth.oauth.InstalledAppFlow") as mock_flow_cls:
        mock_flow = MagicMock()
        mock_flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth?state=s1", "s1")
        mock_flow.credentials = mock_creds
        mock_flow_cls.from_client_secrets_file.return_value = mock_flow

        oauth = OAuthManager()
        creds = oauth.authorize_profile_headless(
            profile,
            input_fn=lambda _prompt: "http://127.0.0.1:8080/?state=s1&code=4/0fakeAuthCode",
        )

    assert creds is mock_creds
    mock_flow.fetch_token.assert_called_once_with(code="4/0fakeAuthCode")
    assert json.loads(profile.token_path.read_text(encoding="utf-8"))["token"] == "ya29.headless"
