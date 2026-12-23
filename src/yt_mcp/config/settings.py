from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field


class ChannelProfile(BaseModel):
    slug: str
    display_name: str
    channel_id: str | None = None
    aliases: list[str] = Field(default_factory=list)
    client_secret_path: Path
    token_path: Path
    client_id_hash: str | None = None
    include_monetary_scope: bool = False
    created_at: datetime


def _parse_int_env(name: str, raw: str) -> int:
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name}={raw!r}; expected an integer.") from exc


def _parse_float_env(name: str, raw: str) -> float:
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name}={raw!r}; expected a float between 0.1 and 1.0.") from exc


class Settings(BaseModel):
    home_dir: Path
    allowed_media_dir: Path | None = None
    plugins_dir: Path | None = None
    enable_local_plugins: bool = False
    daily_quota_limit: int = 10000
    fallback_threshold: float = 0.85

    @classmethod
    def from_env(cls) -> Settings:
        home_raw = os.environ.get("YOUTUBE_MCP_HOME", "").strip()
        home_dir = Path(home_raw).expanduser().resolve() if home_raw else (Path.home() / ".youtube-mcp").resolve()

        media_raw = os.environ.get("YOUTUBE_MCP_ALLOWED_MEDIA_DIR", "").strip()
        allowed_media_dir = Path(media_raw).expanduser().resolve() if media_raw else None

        plugins_raw = os.environ.get("YOUTUBE_MCP_PLUGINS_DIR", "").strip()
        plugins_dir = Path(plugins_raw).expanduser().resolve() if plugins_raw else None
        enable_local_plugins = os.environ.get("YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }

        quota_raw = os.environ.get("YOUTUBE_MCP_DAILY_QUOTA", "10000").strip()
        thresh_raw = os.environ.get("YOUTUBE_MCP_FALLBACK_THRESHOLD", "0.85").strip()

        return cls(
            home_dir=home_dir,
            allowed_media_dir=allowed_media_dir,
            plugins_dir=plugins_dir,
            enable_local_plugins=enable_local_plugins,
            daily_quota_limit=max(1, _parse_int_env("YOUTUBE_MCP_DAILY_QUOTA", quota_raw)),
            fallback_threshold=min(1.0, max(0.1, _parse_float_env("YOUTUBE_MCP_FALLBACK_THRESHOLD", thresh_raw))),
        )
