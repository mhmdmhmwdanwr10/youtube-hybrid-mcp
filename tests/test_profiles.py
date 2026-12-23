from __future__ import annotations

import json
from pathlib import Path

import pytest

from yt_mcp.config.profiles import ProfileExistsError, ProfileManager, ProfileNotFoundError
from yt_mcp.config.settings import Settings
from yt_mcp.security.validators import SecurityValidationError


def test_settings_uses_env_home_and_allowed_dir(tmp_mcp_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    media = tmp_path / "media"
    media.mkdir()
    monkeypatch.setenv("YOUTUBE_MCP_ALLOWED_MEDIA_DIR", str(media))
    monkeypatch.setenv("YOUTUBE_MCP_DAILY_QUOTA", "15000")
    monkeypatch.setenv("YOUTUBE_MCP_FALLBACK_THRESHOLD", "0.9")

    settings = Settings.from_env()
    assert settings.home_dir == tmp_mcp_home
    assert settings.allowed_media_dir == media.resolve()
    assert settings.daily_quota_limit == 15000
    assert settings.fallback_threshold == 0.9


def test_profile_manager_crud_and_aliases(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    assert pm.list_profiles() == []

    p1 = pm.add_profile(
        slug="tech_main",
        display_name="Tech Channel",
        client_secret_src=sample_client_secret,
        aliases=["1", "main", "الأساسية"],
    )
    assert p1.slug == "tech_main"
    assert p1.client_id_hash is not None
    assert p1.client_secret_path.exists()
    # First added profile automatically becomes active
    assert pm.get_active_slug() == "tech_main"

    # Duplicate slug blocked
    with pytest.raises(ProfileExistsError):
        pm.add_profile("tech_main", "Dup", sample_client_secret)

    p2 = pm.add_profile(
        slug="tech_clips",
        display_name="Tech Clips",
        client_secret_src=sample_client_secret,
        aliases=["clips", "2"],
    )
    # Same client_secret.json -> identical client_id_hash for accurate shared quota tracking
    assert p2.client_id_hash == p1.client_id_hash

    assert pm.resolve(None).slug == "tech_main"
    assert pm.resolve("الأساسية").slug == "tech_main"
    assert pm.resolve("clips").slug == "tech_clips"
    assert pm.resolve("Tech Clips").slug == "tech_clips"

    pm.set_active_slug("tech_clips")
    assert pm.resolve(None).slug == "tech_clips"

    # Unknown identifier raises
    with pytest.raises(ProfileNotFoundError):
        pm.resolve("nonexistent_channel")


def test_profile_manager_rejects_traversal_and_invalid_secret(tmp_mcp_home: Path, tmp_path: Path):
    pm = ProfileManager(tmp_mcp_home)
    bad_secret = tmp_path / "bad.json"
    bad_secret.write_text(json.dumps({"not_google": True}), encoding="utf-8")

    with pytest.raises(SecurityValidationError):
        pm.add_profile("../escape", "Bad", bad_secret)

    with pytest.raises(ValueError):
        pm.add_profile("valid_slug", "Bad Secret", bad_secret)
