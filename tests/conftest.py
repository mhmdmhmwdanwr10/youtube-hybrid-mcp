from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture()
def tmp_mcp_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / ".youtube-mcp"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("YOUTUBE_MCP_HOME", str(home))
    return home


@pytest.fixture()
def sample_client_secret(tmp_path: Path) -> Path:
    secret_path = tmp_path / "client_secret.json"
    payload = {
        "installed": {
            "client_id": "1234567890-abcdef.apps.googleusercontent.com",
            "project_id": "sample-yt-project",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_secret": "GOCSPX-fake-secret-value-for-testing",
            "redirect_uris": ["http://localhost"],
        }
    }
    secret_path.write_text(json.dumps(payload), encoding="utf-8")
    return secret_path
