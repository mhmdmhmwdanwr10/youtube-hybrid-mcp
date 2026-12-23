from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from yt_mcp.config.settings import ChannelProfile
from yt_mcp.security.validators import restrict_file_permissions, validate_profile_slug


class ProfileExistsError(ValueError):
    """Raised when attempting to create a profile with an existing slug."""


class ProfileNotFoundError(KeyError):
    """Raised when a channel profile cannot be resolved."""


def _extract_client_id_hash(client_secret_path: Path) -> str:
    try:
        raw = json.loads(client_secret_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Failed to parse client_secret JSON '{client_secret_path}': {exc}") from exc

    section = raw.get("installed") or raw.get("web")
    if not isinstance(section, dict) or not section.get("client_id"):
        raise ValueError("Invalid Google OAuth client_secret.json: missing 'installed.client_id' or 'web.client_id'.")

    client_id = str(section["client_id"]).strip()
    return hashlib.sha256(client_id.encode("utf-8")).hexdigest()[:12]


class ProfileManager:
    """Manages isolated YouTube channel profiles under ~/.youtube-mcp/profiles/."""

    def __init__(self, home_dir: Path) -> None:
        self.home_dir = Path(home_dir).expanduser().resolve()
        self.profiles_dir = self.home_dir / "profiles"
        self.config_path = self.home_dir / "config.json"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        restrict_file_permissions(self.home_dir, is_dir=True)
        restrict_file_permissions(self.profiles_dir, is_dir=True)

    def _read_config(self) -> dict:
        if not self.config_path.exists():
            return {}
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_config(self, data: dict) -> None:
        self.config_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        restrict_file_permissions(self.config_path, is_dir=False)

    def get_active_slug(self) -> str | None:
        return self._read_config().get("active_profile")

    def set_active_slug(self, slug: str) -> ChannelProfile:
        profile = self.resolve(slug)
        cfg = self._read_config()
        cfg["active_profile"] = profile.slug
        self._write_config(cfg)
        return profile

    def list_profiles(self) -> list[ChannelProfile]:
        profiles: list[ChannelProfile] = []
        if not self.profiles_dir.exists():
            return profiles
        for entry in sorted(self.profiles_dir.iterdir()):
            meta_file = entry / "profile.json"
            if entry.is_dir() and meta_file.exists():
                data = json.loads(meta_file.read_text(encoding="utf-8"))
                profiles.append(ChannelProfile.model_validate(data))
        return profiles

    def add_profile(
        self,
        slug: str,
        display_name: str,
        client_secret_src: Path,
        aliases: list[str] | None = None,
        include_monetary_scope: bool = False,
        channel_id: str | None = None,
    ) -> ChannelProfile:
        valid_slug = validate_profile_slug(slug)
        profile_dir = self.profiles_dir / valid_slug
        if profile_dir.exists():
            raise ProfileExistsError(f"Profile '{valid_slug}' already exists.")

        src_path = Path(client_secret_src).expanduser().resolve()
        if not src_path.exists() or not src_path.is_file():
            raise FileNotFoundError(f"client_secret.json not found at '{src_path}'.")

        client_id_hash = _extract_client_id_hash(src_path)
        profile_dir.mkdir(parents=True, exist_ok=False)
        restrict_file_permissions(profile_dir, is_dir=True)

        dest_secret = profile_dir / "client_secret.json"
        shutil.copy2(src_path, dest_secret)
        restrict_file_permissions(dest_secret, is_dir=False)

        token_path = profile_dir / "token.json"
        cleaned_aliases = [a.strip() for a in (aliases or []) if a and a.strip()]

        profile = ChannelProfile(
            slug=valid_slug,
            display_name=display_name.strip() or valid_slug,
            channel_id=channel_id,
            aliases=cleaned_aliases,
            client_secret_path=dest_secret,
            token_path=token_path,
            client_id_hash=client_id_hash,
            include_monetary_scope=include_monetary_scope,
            created_at=datetime.now(UTC),
        )
        meta_file = profile_dir / "profile.json"
        meta_file.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
        restrict_file_permissions(meta_file, is_dir=False)

        if not self.get_active_slug():
            cfg = self._read_config()
            cfg["active_profile"] = valid_slug
            self._write_config(cfg)

        return profile

    def update_profile_channel_info(self, slug: str, channel_id: str, display_name: str | None = None) -> ChannelProfile:
        profile = self.resolve(slug)
        profile.channel_id = channel_id
        if display_name:
            profile.display_name = display_name
        meta_file = self.profiles_dir / profile.slug / "profile.json"
        meta_file.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
        restrict_file_permissions(meta_file, is_dir=False)
        return profile

    def resolve(self, identifier: str | None = None) -> ChannelProfile:
        profiles = self.list_profiles()
        if not profiles:
            raise ProfileNotFoundError("No channel profiles configured. Run 'yt-mcp init' or call add_channel_profile.")

        if identifier is None or not str(identifier).strip():
            active = self.get_active_slug()
            if active:
                for p in profiles:
                    if p.slug == active:
                        return p
            return profiles[0]

        needle = str(identifier).strip()
        needle_lower = needle.lower()

        for p in profiles:
            if p.slug == needle_lower:
                return p
        for p in profiles:
            if any(a.lower() == needle_lower for a in p.aliases):
                return p
        for p in profiles:
            if p.channel_id and p.channel_id == needle:
                return p
        for p in profiles:
            if needle_lower in p.display_name.lower():
                return p

        raise ProfileNotFoundError(f"Channel profile '{identifier}' not found.")

    def remove_profile(self, slug: str) -> bool:
        valid_slug = validate_profile_slug(slug)
        profile_dir = self.profiles_dir / valid_slug
        if not profile_dir.exists():
            return False
        shutil.rmtree(profile_dir)
        cfg = self._read_config()
        if cfg.get("active_profile") == valid_slug:
            remaining = self.list_profiles()
            cfg["active_profile"] = remaining[0].slug if remaining else None
            self._write_config(cfg)
        return True
