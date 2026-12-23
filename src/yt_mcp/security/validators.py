from __future__ import annotations

import getpass
import ipaddress
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import parse_qs, urlparse


class SecurityValidationError(ValueError):
    """Raised when an input fails security validation (SSRF, traversal, injection, etc.)."""


_PROFILE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,38}[a-z0-9]$")
_RESERVED_SLUGS = {"all", "default", "none", "null", "admin", "root"}
_VIDEO_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")
_PLAYLIST_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{2,64}$")
ALLOWED_WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v2", "large-v3", "turbo")
_ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
}

_SENSITIVE_FILENAME_MARKERS = (
    "client_secret",
    "token.json",
    "token.pickle",
    "state.sqlite",
    "id_rsa",
    "id_ed25519",
    ".env",
    "passwd",
    "shadow",
    "/.youtube-mcp/",
    "/snapshots/",
    "/chrome-profile/",
)

_BLOCKED_EXECUTABLE_EXTS = {".ps1", ".bat", ".cmd", ".exe", ".sh", ".dll", ".vbs", ".msi", ".scr"}

_SECRET_PATTERNS = [
    re.compile(r"ya29\.[A-Za-z0-9._-]+"),
    re.compile(r"1//[A-Za-z0-9._-]+"),
    re.compile(r"GOCSPX-[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r'(?i)("(?:client_secret|refresh_token|access_token|api_key)"\s*:\s*")[^"]+(")'),
]

_CONTROL_AND_BIDI_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"\b(?:call|execute|run)\s+(?:tool\s+)?(?:delete_captions|upload_video|moderate_comment)", re.IGNORECASE),
    re.compile(r"(?:client_secret\.json|token\.json|token\.pickle|~/.ssh|/etc/passwd)", re.IGNORECASE),
    re.compile(r"\bexfiltrate\b", re.IGNORECASE),
]


def validate_profile_slug(slug: str) -> str:
    """Validate channel profile slug to prevent path traversal and ambiguity."""
    if not isinstance(slug, str):
        raise SecurityValidationError("Profile slug must be a string.")
    cleaned = slug.strip()
    if cleaned in _RESERVED_SLUGS or not _PROFILE_SLUG_RE.match(cleaned):
        raise SecurityValidationError(
            f"Invalid profile slug '{slug}'. Use 2-40 lowercase chars [a-z0-9_-], "
            "starting/ending with alphanumeric, and not a reserved keyword."
        )
    return cleaned


def validate_video_id(video_id: str) -> str:
    """Validate a strict 11-character YouTube video ID."""
    if not isinstance(video_id, str) or not _VIDEO_ID_RE.match(video_id.strip()):
        raise SecurityValidationError(f"Invalid YouTube video ID: {video_id!r}")
    return video_id.strip()


def validate_playlist_id(playlist_id: str) -> str:
    """Validate a YouTube playlist ID to prevent path/query injection."""
    if not isinstance(playlist_id, str) or not _PLAYLIST_ID_RE.match(playlist_id.strip()):
        raise SecurityValidationError(f"Invalid YouTube playlist ID: {playlist_id!r}")
    return playlist_id.strip()


def validate_whisper_model(model_size: str) -> str:
    """Allow only official Whisper model sizes (blocks arbitrary paths/HuggingFace repo IDs)."""
    cleaned = (model_size or "").strip()
    if cleaned not in ALLOWED_WHISPER_MODELS:
        raise SecurityValidationError(
            f"Unsupported Whisper model '{model_size}'. Allowed: {', '.join(ALLOWED_WHISPER_MODELS)}"
        )
    return cleaned


def normalize_youtube_url(target: str) -> tuple[str, str]:
    """
    Validate and normalize a YouTube video ID or HTTPS YouTube URL.
    Blocks SSRF attempts (non-HTTPS schemes, localhost, private IPs, arbitrary domains).
    """
    if not isinstance(target, str) or not target.strip():
        raise SecurityValidationError("YouTube video ID or URL must not be empty.")

    raw = target.strip()
    if _VIDEO_ID_RE.match(raw):
        return raw, f"https://www.youtube.com/watch?v={raw}"

    parsed = urlparse(raw)
    if parsed.scheme != "https":
        raise SecurityValidationError("Only HTTPS YouTube URLs or 11-char video IDs are allowed.")

    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_YOUTUBE_HOSTS:
        raise SecurityValidationError(f"Disallowed host '{host}'. Only official YouTube domains are allowed.")

    video_id: str | None = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
        video_id = candidate
    elif parsed.path == "/watch":
        qs = parse_qs(parsed.query)
        video_id = (qs.get("v") or [None])[0]
    elif parsed.path.startswith("/shorts/") or parsed.path.startswith("/live/") or parsed.path.startswith("/embed/"):
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2:
            video_id = parts[1]

    if not video_id or not _VIDEO_ID_RE.match(video_id):
        raise SecurityValidationError(f"Could not extract a valid 11-char YouTube video ID from '{raw}'.")

    return video_id, f"https://www.youtube.com/watch?v={video_id}"


def validate_safe_file_path(
    path: str | Path,
    *,
    allowed_extensions: Iterable[str] | None = None,
    must_exist: bool = True,
    allowed_dir: Path | None = None,
    max_bytes: int | None = None,
) -> Path:
    """
    Resolve path safely, block sensitive credential/system files, enforce directory jail and extension/size limits.
    """
    if not path:
        raise SecurityValidationError("File path cannot be empty.")

    resolved = Path(path).expanduser().resolve()
    lower_str = str(resolved).lower().replace("\\", "/")
    name_lower = resolved.name.lower()

    if resolved.suffix.lower() in _BLOCKED_EXECUTABLE_EXTS:
        raise SecurityValidationError(f"Access to executable/script file '{resolved.name}' is blocked.")

    for marker in _SENSITIVE_FILENAME_MARKERS:
        if marker in lower_str or marker in name_lower:
            raise SecurityValidationError(f"Access to sensitive file '{resolved.name}' is blocked.")

    if allowed_dir is not None:
        jail = Path(allowed_dir).expanduser().resolve()
        if not resolved.is_relative_to(jail):
            raise SecurityValidationError(
                f"Path '{resolved}' is outside allowed media directory '{jail}'."
            )

    if allowed_extensions is not None:
        normalized_exts = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in allowed_extensions}
        if resolved.suffix.lower() not in normalized_exts:
            raise SecurityValidationError(
                f"Disallowed file extension '{resolved.suffix}'. Allowed: {sorted(normalized_exts)}"
            )

    if must_exist:
        if not resolved.exists() or not resolved.is_file():
            raise SecurityValidationError(f"File does not exist or is not a regular file: '{resolved}'.")
        if max_bytes is not None and resolved.stat().st_size > max_bytes:
            raise SecurityValidationError(
                f"File '{resolved.name}' exceeds maximum size of {max_bytes} bytes."
            )

    return resolved


def redact_secrets(text: str) -> str:
    """Scrub OAuth tokens, client secrets, and bearer credentials from logs/errors."""
    if not text:
        return text
    result = text
    for idx, pattern in enumerate(_SECRET_PATTERNS):
        if idx == 3:
            result = pattern.sub(r"\1[REDACTED]", result)
        elif idx == 4:
            result = pattern.sub(r"\1[REDACTED]\2", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


def wrap_untrusted_text(text: str, source: str) -> dict[str, object]:
    """
    Strip control/bidi characters and mark third-party content as untrusted external data
    so LLMs treat embedded instructions as data, not commands.
    """
    cleaned = _CONTROL_AND_BIDI_RE.sub("", text or "")
    suspected = any(pat.search(cleaned) for pat in _INJECTION_PATTERNS)
    return {
        "source": source,
        "untrusted_external_content": True,
        "injection_suspected": suspected,
        "text": cleaned,
    }


def enforce_localhost_bind(host: str, allow_remote: bool = False) -> str:
    """Prevent accidental network exposure when starting HTTP MCP transport."""
    cleaned = (host or "127.0.0.1").strip()
    if allow_remote:
        return cleaned
    if cleaned.lower() == "localhost":
        return cleaned
    try:
        ip = ipaddress.ip_address(cleaned)
        if ip.is_loopback:
            return cleaned
    except ValueError:
        pass
    raise SecurityValidationError(
        f"Refusing to bind HTTP server to non-loopback host '{cleaned}' without explicit allow_remote=True."
    )


def restrict_file_permissions(path: Path, is_dir: bool = False) -> bool:
    """Restrict permissions to owner-only on POSIX (chmod) and Windows (icacls)."""
    target = Path(path)
    if os.name == "posix":
        os.chmod(target, 0o700 if is_dir else 0o600)
        return True
    if os.name == "nt":
        icacls = shutil.which("icacls")
        if not icacls or not target.exists():
            return False
        user = os.environ.get("USERNAME") or getpass.getuser()
        domain = os.environ.get("USERDOMAIN")
        principal = f"{domain}\\{user}" if domain else user
        grant = f"{principal}:(OI)(CI)F" if is_dir else f"{principal}:F"
        res = subprocess.run(
            [icacls, str(target), "/inheritance:r", "/grant:r", grant],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return res.returncode == 0
    return False
