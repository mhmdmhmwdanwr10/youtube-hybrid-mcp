from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from yt_mcp.config.settings import ChannelProfile
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.quota.ledger import QuotaLedger
from yt_mcp.security.validators import (
    redact_secrets,
    restrict_file_permissions,
    validate_playlist_id,
    validate_safe_file_path,
    validate_video_id,
    wrap_untrusted_text,
)

logger = logging.getLogger(__name__)

MAX_TITLE_CHARS = 100
RECOMMENDED_TITLE_CHARS = 55
MAX_DESCRIPTION_CHARS = 5000
MAX_TAGS_TOTAL_CHARS = 500
MAX_PLAYLIST_TITLE_CHARS = 150
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
MAX_COMMENT_CHARS = 10000

THUMBNAIL_EXTENSIONS = {".jpg", ".jpeg", ".png"}
CAPTION_EXTENSIONS = {".srt", ".vtt"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}


class ValidationError(ValueError):
    """Raised when video metadata or media inputs violate YouTube limits."""


_RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}


def _execute_with_retry(fn: Callable[[], Any], *, max_attempts: int = 3, base_delay: float = 0.5) -> Any:
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except HttpError as exc:
            last_exc = exc
            status = getattr(getattr(exc, "resp", None), "status", None)
            if status in _RETRYABLE_HTTP_STATUS and attempt < max_attempts:
                time.sleep(base_delay * (2 ** (attempt - 1)))
                continue
            raise
    if last_exc:
        raise last_exc
    return None


def _compute_tags_length(tags: list[str]) -> int:
    total = 0
    for idx, tag in enumerate(tags):
        quoted = f'"{tag}"' if " " in tag else tag
        total += len(quoted) + (1 if idx > 0 else 0)
    return total


def _dedupe_tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in tags:
        t = str(raw).strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            cleaned.append(t)
    return cleaned


def list_local_video_snapshots(snapshots_dir: Path | None, profile_slug: str, video_id: str) -> dict[str, Any]:
    """List pre-edit local metadata snapshots for a video without requiring OAuth credentials."""
    vid = validate_video_id(video_id)
    if snapshots_dir is None:
        return {"video_id": vid, "snapshots": []}
    snap_dir = snapshots_dir / profile_slug / vid
    if not snap_dir.exists():
        return {"video_id": vid, "snapshots": []}
    items = []
    for f in sorted(snap_dir.glob("*.json"), reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            items.append(
                {
                    "snapshot_id": data.get("snapshot_id", f.stem),
                    "title": data.get("snippet", {}).get("title", ""),
                    "privacy_status": data.get("status", {}).get("privacyStatus", ""),
                }
            )
        except Exception as exc:
            logger.warning("Skipping corrupted snapshot '%s': %s", f.name, exc)
            continue
    return {"video_id": vid, "snapshots": items}


class YouTubeDataClient:
    """Safe, quota-aware, cache-backed wrapper around YouTube Data API v3."""

    def __init__(
        self,
        *,
        service: Any,
        profile: ChannelProfile,
        ledger: QuotaLedger,
        cache: ResponseCache,
        allowed_media_dir: Path | None = None,
        snapshots_dir: Path | None = None,
    ) -> None:
        self.service = service
        self.profile = profile
        self.ledger = ledger
        self.cache = cache
        self.allowed_media_dir = allowed_media_dir
        self.snapshots_dir = snapshots_dir

    @property
    def _client_hash(self) -> str:
        return self.profile.client_id_hash or self.profile.slug

    @staticmethod
    def _validate_video_fields(
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
    ) -> list[str] | None:
        if title is not None:
            if len(title) > MAX_TITLE_CHARS:
                raise ValidationError(f"Title exceeds {MAX_TITLE_CHARS} characters ({len(title)}).")
            if "<" in title or ">" in title:
                raise ValidationError("YouTube titles cannot contain '<' or '>' characters.")
        if description is not None:
            if len(description) > MAX_DESCRIPTION_CHARS:
                raise ValidationError(f"Description exceeds {MAX_DESCRIPTION_CHARS} characters ({len(description)}).")
            if "<" in description or ">" in description:
                raise ValidationError("YouTube descriptions cannot contain '<' or '>' characters.")

        if tags is None:
            return None
        cleaned_tags = _dedupe_tags(tags)
        tag_chars = _compute_tags_length(cleaned_tags)
        if tag_chars > MAX_TAGS_TOTAL_CHARS:
            raise ValidationError(f"Total tags budget exceeds {MAX_TAGS_TOTAL_CHARS} chars ({tag_chars}).")
        return cleaned_tags

    @staticmethod
    def _run_api(operation_label: str, fn: Callable[[], Any]) -> Any:
        try:
            return _execute_with_retry(fn)
        except Exception as exc:
            raise RuntimeError(f"{operation_label} failed: {redact_secrets(str(exc))}") from exc

    def _invalidate_video_caches(self, video_id: str) -> None:
        self.cache.invalidate(self.profile.slug, resource_id=video_id)
        self.cache.invalidate(self.profile.slug, resource_type="channel")
        self.cache.invalidate(self.profile.slug, resource_type="search")

    def _exec_read(
        self,
        operation: str,
        params: dict[str, Any],
        resource_type: str,
        fn: Any,
        *,
        resource_id: str | None = None,
        bypass_cache: bool = False,
    ) -> tuple[Any, bool]:
        if not bypass_cache:
            cached = self.cache.get(self.profile.slug, operation, params)
            if cached is not None:
                return cached, True

        self.ledger.ensure_available(self._client_hash, operation)
        try:
            payload = _execute_with_retry(fn)
        except Exception as exc:
            raise RuntimeError(f"{operation} failed: {redact_secrets(str(exc))}") from exc

        self.ledger.record(self._client_hash, self.profile.slug, operation)
        self.cache.set(
            self.profile.slug,
            operation,
            params,
            resource_type=resource_type,
            resource_id=resource_id,
            payload=payload,
        )
        return payload, False

    def list_channel_videos(self, max_results: int = 10, page_token: str | None = None) -> dict[str, Any]:
        clamped = max(1, min(50, int(max_results)))
        cache_params = {"max_results": clamped, "page_token": page_token or ""}
        cached = self.cache.get(self.profile.slug, "list_channel_videos", cache_params)
        if cached is not None:
            return {**cached, "cached": True}

        ch_res, _ = self._exec_read(
            "channels.list",
            {"mine": True},
            "channel",
            lambda: self.service.channels().list(part="contentDetails,snippet,statistics", mine=True).execute(),
        )
        items = ch_res.get("items", [])
        if not items:
            return {"videos": [], "next_page_token": None, "cached": False}

        uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_params = {"playlistId": uploads_id, "maxResults": clamped, "pageToken": page_token or ""}
        pl_res, _ = self._exec_read(
            "playlistItems.list",
            pl_params,
            "playlist",
            lambda: self.service.playlistItems()
            .list(part="snippet", playlistId=uploads_id, maxResults=clamped, pageToken=page_token)
            .execute(),
            resource_id=uploads_id,
        )
        video_ids = [
            it.get("snippet", {}).get("resourceId", {}).get("videoId", "")
            for it in pl_res.get("items", [])
            if it.get("snippet", {}).get("resourceId", {}).get("videoId")
        ]

        videos: list[dict[str, Any]] = []
        if video_ids:
            vid_res, _ = self._exec_read(
                "videos.list",
                {"ids": video_ids},
                "video",
                lambda: self.service.videos()
                .list(part="snippet,statistics,status,contentDetails", id=",".join(video_ids))
                .execute(),
            )
            for item in vid_res.get("items", []):
                snip = item.get("snippet", {})
                wrapped_title = wrap_untrusted_text(str(snip.get("title", "")), source="youtube_video_title")
                videos.append(
                    {
                        "video_id": item.get("id"),
                        "title": wrapped_title["text"],
                        "untrusted_external_content": True,
                        "injection_suspected": bool(wrapped_title["injection_suspected"]),
                        "publishedAt": snip.get("publishedAt", ""),
                        "categoryId": snip.get("categoryId", ""),
                        "privacyStatus": item.get("status", {}).get("privacyStatus", ""),
                        "duration": item.get("contentDetails", {}).get("duration", ""),
                        "statistics": item.get("statistics", {}),
                    }
                )

        result = {
            "videos": videos,
            "next_page_token": pl_res.get("nextPageToken"),
            "cached": False,
        }
        self.cache.set(
            self.profile.slug,
            "list_channel_videos",
            cache_params,
            resource_type="channel",
            payload=result,
        )
        return result

    def get_video_details(self, video_id: str, *, bypass_cache: bool = False) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        res, cached = self._exec_read(
            "videos.list",
            {"id": vid, "part": "full"},
            "video",
            lambda: self.service.videos()
            .list(part="snippet,statistics,status,contentDetails,localizations,recordingDetails", id=vid)
            .execute(),
            resource_id=vid,
            bypass_cache=bypass_cache,
        )
        items = res.get("items", [])
        if not items:
            return {"found": False, "video_id": vid, "error": f"Video '{vid}' not found."}
        item = items[0]
        raw_snip = dict(item.get("snippet", {}))
        sanitized_snip = dict(raw_snip)
        suspected = False
        for key in ("title", "description", "channelTitle"):
            if key in raw_snip and raw_snip[key] is not None:
                wrapped = wrap_untrusted_text(str(raw_snip[key]), source=f"youtube_video_{key}")
                sanitized_snip[key] = wrapped["text"]
                suspected = suspected or bool(wrapped["injection_suspected"])
        return {
            "found": True,
            "cached": cached,
            "video_id": vid,
            "security": {
                "untrusted_external_content": True,
                "injection_suspected": suspected,
            },
            "snippet": sanitized_snip,
            "statistics": item.get("statistics", {}),
            "status": item.get("status", {}),
            "contentDetails": item.get("contentDetails", {}),
            "localizations": item.get("localizations", {}),
            "recordingDetails": item.get("recordingDetails", {}),
        }

    def update_video_metadata(
        self,
        video_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        category_id: str | None = None,
        default_language: str | None = None,
        privacy_status: Literal["private", "unlisted", "public"] | None = None,
        made_for_kids: bool | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        cleaned_tags = self._validate_video_fields(title=title, description=description, tags=tags)

        current = self.get_video_details(vid, bypass_cache=True)
        if not current.get("found"):
            return {"success": False, "error": current.get("error")}

        cur_snippet = dict(current["snippet"])
        cur_status = dict(current["status"])

        new_snippet = {
            "title": title if title is not None else cur_snippet.get("title", ""),
            "description": description if description is not None else cur_snippet.get("description", ""),
            "tags": cleaned_tags if cleaned_tags is not None else cur_snippet.get("tags", []),
            "categoryId": category_id if category_id is not None else cur_snippet.get("categoryId", "27"),
        }
        lang = default_language if default_language is not None else cur_snippet.get("defaultLanguage")
        if lang:
            new_snippet["defaultLanguage"] = lang
        if cur_snippet.get("defaultAudioLanguage"):
            new_snippet["defaultAudioLanguage"] = cur_snippet["defaultAudioLanguage"]

        body: dict[str, Any] = {"id": vid, "snippet": new_snippet}
        parts = ["snippet"]

        new_status = dict(cur_status)
        status_changed = False
        if privacy_status is not None:
            new_status["privacyStatus"] = privacy_status
            status_changed = True
        if made_for_kids is not None:
            new_status["selfDeclaredMadeForKids"] = bool(made_for_kids)
            status_changed = True
        if status_changed:
            body["status"] = new_status
            parts.append("status")

        warnings: list[str] = []
        if len(new_snippet["title"]) > RECOMMENDED_TITLE_CHARS:
            warnings.append(
                f"Title length ({len(new_snippet['title'])}) exceeds {RECOMMENDED_TITLE_CHARS} chars and may truncate on mobile."
            )

        diff = {}
        for k in ("title", "description", "tags", "categoryId", "defaultLanguage"):
            if cur_snippet.get(k) != new_snippet.get(k):
                diff[k] = {"old": cur_snippet.get(k), "new": new_snippet.get(k)}

        if dry_run:
            return {
                "dry_run": True,
                "video_id": vid,
                "estimated_quota_cost": 50,
                "warnings": warnings,
                "diff": diff,
                "would_send_parts": parts,
            }

        self.ledger.ensure_available(self._client_hash, "videos.update")
        snapshot_id: str | None = None
        if self.snapshots_dir is not None:
            snapshot_id = self._save_snapshot(vid, cur_snippet, cur_status)
        try:
            updated = _execute_with_retry(
                lambda: self.service.videos().update(part=",".join(parts), body=body).execute()
            )
        except Exception as exc:
            raise RuntimeError(f"videos.update failed: {redact_secrets(str(exc))}") from exc

        self.ledger.record(self._client_hash, self.profile.slug, "videos.update")
        self._invalidate_video_caches(vid)
        return {
            "success": True,
            "video_id": vid,
            "snapshot_id": snapshot_id,
            "title": updated.get("snippet", {}).get("title", new_snippet["title"]),
            "warnings": warnings,
            "diff": diff,
        }

    def _save_snapshot(self, video_id: str, snippet: dict[str, Any], status: dict[str, Any]) -> str:
        if self.snapshots_dir is None:
            raise ValidationError("Snapshots directory is not configured.")
        snap_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%f")
        target_dir = self.snapshots_dir / self.profile.slug / video_id
        target_dir.mkdir(parents=True, exist_ok=True)
        snap_file = target_dir / f"{snap_id}.json"
        snap_file.write_text(
            json.dumps(
                {"snapshot_id": snap_id, "video_id": video_id, "snippet": snippet, "status": status},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        restrict_file_permissions(snap_file, is_dir=False)
        return snap_id

    def list_video_snapshots(self, video_id: str) -> dict[str, Any]:
        return list_local_video_snapshots(self.snapshots_dir, self.profile.slug, video_id)

    def rollback_video_metadata(
        self,
        video_id: str,
        *,
        snapshot_id: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        if self.snapshots_dir is None:
            raise ValidationError("Snapshots directory is not configured.")
        snap_dir = self.snapshots_dir / self.profile.slug / vid
        if not snap_dir.exists():
            raise FileNotFoundError(f"No snapshots found for video '{vid}'.")
        if snapshot_id:
            if "/" in snapshot_id or "\\" in snapshot_id or ".." in snapshot_id:
                raise ValidationError("Invalid snapshot_id.")
            snap_file = snap_dir / f"{snapshot_id}.json"
        else:
            candidates = sorted(snap_dir.glob("*.json"))
            if not candidates:
                raise FileNotFoundError(f"No snapshots found for video '{vid}'.")
            snap_file = candidates[-1]
        if not snap_file.exists():
            raise FileNotFoundError(f"Snapshot '{snapshot_id}' not found for video '{vid}'.")

        data = json.loads(snap_file.read_text(encoding="utf-8"))
        snip = data.get("snippet", {})
        status_obj = data.get("status") or {}
        res = self.update_video_metadata(
            vid,
            title=snip.get("title"),
            description=snip.get("description"),
            tags=snip.get("tags"),
            category_id=snip.get("categoryId"),
            default_language=snip.get("defaultLanguage"),
            privacy_status=status_obj.get("privacyStatus"),
            made_for_kids=status_obj.get("selfDeclaredMadeForKids"),
            dry_run=dry_run,
        )
        return {**res, "restored_from_snapshot": data.get("snapshot_id")}

    def bulk_update_metadata(
        self,
        updates: list[dict[str, Any]],
        *,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        if len(updates) > 25:
            raise ValidationError("bulk_update_metadata accepts at most 25 videos per call.")
        results: list[dict[str, Any]] = []
        succeeded = 0
        for item in updates:
            vid = str(item.get("video_id", ""))
            try:
                res = self.update_video_metadata(
                    vid,
                    title=item.get("title"),
                    description=item.get("description"),
                    tags=item.get("tags"),
                    category_id=item.get("category_id"),
                    default_language=item.get("default_language"),
                    privacy_status=item.get("privacy_status"),
                    made_for_kids=item.get("made_for_kids"),
                    dry_run=dry_run,
                )
                succeeded += 1
                results.append({"video_id": vid, "ok": True, "result": res})
            except Exception as exc:
                results.append({"video_id": vid, "ok": False, "error": redact_secrets(str(exc))})
        return {
            "dry_run": dry_run,
            "total": len(updates),
            "succeeded": succeeded,
            "failed": len(updates) - succeeded,
            "results": results,
        }

    def update_video_localizations(
        self,
        video_id: str,
        *,
        translations: dict[str, dict[str, str]],
        default_language: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        current = self.get_video_details(vid, bypass_cache=True)
        if not current.get("found"):
            return {"success": False, "error": current.get("error")}

        cur_snippet = dict(current["snippet"])
        eff_lang = default_language or cur_snippet.get("defaultLanguage")
        if not eff_lang:
            raise ValidationError(
                "YouTube requires snippet.defaultLanguage to be set before updating localizations. "
                "Provide default_language (e.g., 'en' or 'ar')."
            )

        merged_locs = dict(current.get("localizations", {}))
        for lang_code, payload in translations.items():
            t = str(payload.get("title", "")).strip()
            d = str(payload.get("description", "")).strip()
            if not t or len(t) > MAX_TITLE_CHARS:
                raise ValidationError(f"Invalid localized title for '{lang_code}' (must be 1..{MAX_TITLE_CHARS} chars).")
            if len(d) > MAX_DESCRIPTION_CHARS:
                raise ValidationError(f"Localized description for '{lang_code}' exceeds {MAX_DESCRIPTION_CHARS} chars.")
            merged_locs[lang_code] = {"title": t, "description": d}

        body = {
            "id": vid,
            "snippet": {
                "title": cur_snippet.get("title", ""),
                "description": cur_snippet.get("description", ""),
                "categoryId": cur_snippet.get("categoryId", "27"),
                "defaultLanguage": eff_lang,
            },
            "localizations": merged_locs,
        }
        if dry_run:
            return {
                "dry_run": True,
                "video_id": vid,
                "default_language": eff_lang,
                "languages": sorted(merged_locs.keys()),
                "estimated_quota_cost": 50,
            }

        self.ledger.ensure_available(self._client_hash, "videos.update")
        self._run_api(
            "update_video_localizations",
            lambda: self.service.videos().update(part="snippet,localizations", body=body).execute(),
        )

        self.ledger.record(self._client_hash, self.profile.slug, "videos.update")
        self._invalidate_video_caches(vid)
        return {
            "success": True,
            "video_id": vid,
            "default_language": eff_lang,
            "languages": sorted(merged_locs.keys()),
        }

    def set_video_thumbnail(self, video_id: str, image_path: str, *, dry_run: bool = False) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        safe_path = validate_safe_file_path(
            image_path,
            allowed_extensions=THUMBNAIL_EXTENSIONS,
            must_exist=True,
            allowed_dir=self.allowed_media_dir,
            max_bytes=MAX_THUMBNAIL_BYTES,
        )
        mimetype = "image/png" if safe_path.suffix.lower() == ".png" else "image/jpeg"
        if dry_run:
            return {
                "dry_run": True,
                "video_id": vid,
                "thumbnail_path": str(safe_path),
                "size_bytes": safe_path.stat().st_size,
                "mimetype": mimetype,
                "estimated_quota_cost": 50,
            }

        self.ledger.ensure_available(self._client_hash, "thumbnails.set")
        media = MediaFileUpload(str(safe_path), mimetype=mimetype, resumable=False)
        res = self._run_api(
            "thumbnails.set",
            lambda: self.service.thumbnails().set(videoId=vid, media_body=media).execute(),
        )

        self.ledger.record(self._client_hash, self.profile.slug, "thumbnails.set")
        self._invalidate_video_caches(vid)
        return {"success": True, "video_id": vid, "response": res}

    def manage_playlist(
        self,
        action: Literal["list", "list_items", "create", "add_video", "remove_item", "reorder_item"],
        *,
        playlist_id: str | None = None,
        video_id: str | None = None,
        playlist_item_id: str | None = None,
        title: str | None = None,
        description: str = "",
        privacy_status: Literal["public", "unlisted", "private"] = "public",
        position: int | None = None,
        max_results: int = 25,
        page_token: str | None = None,
        skip_if_exists: bool = True,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        if action == "list":
            res, cached = self._exec_read(
                "playlists.list",
                {"mine": True},
                "playlist",
                lambda: self.service.playlists().list(part="snippet,status,contentDetails", mine=True, maxResults=50).execute(),
            )
            return {"playlists": res.get("items", []), "cached": cached}

        if action == "list_items":
            pl_id = validate_playlist_id(playlist_id or "")
            clamped = max(1, min(50, int(max_results)))
            res, cached = self._exec_read(
                "playlistItems.list",
                {"playlistId": pl_id, "maxResults": clamped, "pageToken": page_token or ""},
                "playlist",
                lambda: self.service.playlistItems()
                .list(part="snippet,contentDetails", playlistId=pl_id, maxResults=clamped, pageToken=page_token)
                .execute(),
                resource_id=pl_id,
            )
            items = []
            for it in res.get("items", []):
                snip = it.get("snippet", {})
                items.append(
                    {
                        "playlist_item_id": it.get("id"),
                        "video_id": snip.get("resourceId", {}).get("videoId"),
                        "title": snip.get("title", ""),
                        "position": snip.get("position"),
                    }
                )
            return {
                "playlist_id": pl_id,
                "items": items,
                "next_page_token": res.get("nextPageToken"),
                "cached": cached,
            }

        if action == "create":
            cleaned_title = (title or "").strip()
            if not cleaned_title:
                raise ValidationError("Playlist title is required for action='create'.")
            if len(cleaned_title) > MAX_PLAYLIST_TITLE_CHARS:
                raise ValidationError(f"Playlist title exceeds {MAX_PLAYLIST_TITLE_CHARS} characters.")
            if "<" in cleaned_title or ">" in cleaned_title:
                raise ValidationError("Playlist title cannot contain '<' or '>' characters.")
            if dry_run:
                return {"dry_run": True, "action": "create", "title": cleaned_title, "estimated_quota_cost": 50}
            self.ledger.ensure_available(self._client_hash, "playlists.insert")
            res = self._run_api(
                "playlists.insert",
                lambda: self.service.playlists()
                .insert(
                    part="snippet,status",
                    body={
                        "snippet": {"title": cleaned_title, "description": description},
                        "status": {"privacyStatus": privacy_status},
                    },
                )
                .execute(),
            )
            self.ledger.record(self._client_hash, self.profile.slug, "playlists.insert")
            self.cache.invalidate(self.profile.slug, resource_type="playlist")
            return {"success": True, "playlist_id": res.get("id"), "title": cleaned_title}

        if action == "add_video":
            pl_id = validate_playlist_id(playlist_id or "")
            vid = validate_video_id(video_id or "")
            if skip_if_exists:
                existing, _ = self._exec_read(
                    "playlistItems.list",
                    {"playlistId": pl_id, "check": vid},
                    "playlist",
                    lambda: self.service.playlistItems()
                    .list(part="snippet", playlistId=pl_id, videoId=vid, maxResults=1)
                    .execute(),
                    resource_id=pl_id,
                )
                if existing.get("items"):
                    return {
                        "success": True,
                        "already_exists": True,
                        "playlist_id": pl_id,
                        "video_id": vid,
                        "item_id": existing["items"][0].get("id"),
                    }
            if dry_run:
                return {"dry_run": True, "action": "add_video", "playlist_id": pl_id, "video_id": vid}
            snippet: dict[str, Any] = {
                "playlistId": pl_id,
                "resourceId": {"kind": "youtube#video", "videoId": vid},
            }
            if position is not None:
                snippet["position"] = max(0, int(position))
            self.ledger.ensure_available(self._client_hash, "playlistItems.insert")
            res = self._run_api(
                "playlistItems.insert",
                lambda: self.service.playlistItems().insert(part="snippet", body={"snippet": snippet}).execute(),
            )
            self.ledger.record(self._client_hash, self.profile.slug, "playlistItems.insert")
            self.cache.invalidate(self.profile.slug, resource_id=pl_id)
            return {"success": True, "playlist_id": pl_id, "video_id": vid, "item_id": res.get("id")}

        if action == "remove_item":
            cleaned_item_id = (playlist_item_id or "").strip()
            if not cleaned_item_id or any(c in cleaned_item_id for c in ("/", "\\", "..")):
                raise ValidationError("Valid playlist_item_id is required for action='remove_item'.")
            if dry_run:
                return {"dry_run": True, "action": "remove_item", "playlist_item_id": cleaned_item_id}
            self.ledger.ensure_available(self._client_hash, "playlistItems.delete")
            self._run_api(
                "playlistItems.delete",
                lambda: self.service.playlistItems().delete(id=cleaned_item_id).execute(),
            )
            self.ledger.record(self._client_hash, self.profile.slug, "playlistItems.delete")
            self.cache.invalidate(self.profile.slug, resource_type="playlist")
            return {"success": True, "removed_item_id": cleaned_item_id}

        if action == "reorder_item":
            cleaned_item_id = (playlist_item_id or "").strip()
            pl_id = validate_playlist_id(playlist_id or "")
            if not cleaned_item_id or position is None:
                raise ValidationError("playlist_item_id, playlist_id, and position are required for reorder_item.")
            vid = validate_video_id(video_id or "")
            if dry_run:
                return {"dry_run": True, "action": "reorder_item", "playlist_item_id": cleaned_item_id, "position": position}
            self.ledger.ensure_available(self._client_hash, "playlistItems.update")
            res = self._run_api(
                "playlistItems.update",
                lambda: self.service.playlistItems()
                .update(
                    part="snippet",
                    body={
                        "id": cleaned_item_id,
                        "snippet": {
                            "playlistId": pl_id,
                            "resourceId": {"kind": "youtube#video", "videoId": vid},
                            "position": max(0, int(position)),
                        },
                    },
                )
                .execute(),
            )
            self.ledger.record(self._client_hash, self.profile.slug, "playlistItems.update")
            self.cache.invalidate(self.profile.slug, resource_id=pl_id)
            return {"success": True, "item_id": res.get("id"), "position": position}

        raise ValidationError(f"Unsupported playlist action: {action}")

    def list_captions(self, video_id: str) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        res, cached = self._exec_read(
            "captions.list",
            {"videoId": vid},
            "captions",
            lambda: self.service.captions().list(part="snippet", videoId=vid).execute(),
            resource_id=vid,
        )
        return {"video_id": vid, "cached": cached, "captions": res.get("items", [])}

    def upload_captions(
        self,
        video_id: str,
        language: str,
        file_path: str,
        *,
        name: str = "",
        is_draft: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        safe_path = validate_safe_file_path(
            file_path,
            allowed_extensions=CAPTION_EXTENSIONS,
            must_exist=True,
            allowed_dir=self.allowed_media_dir,
        )
        if dry_run:
            return {
                "dry_run": True,
                "video_id": vid,
                "language": language,
                "file_path": str(safe_path),
                "estimated_quota_cost": 400,
            }
        self.ledger.ensure_available(self._client_hash, "captions.insert")
        media = MediaFileUpload(str(safe_path), mimetype="application/octet-stream", resumable=True)
        res = self._run_api(
            "captions.insert",
            lambda: self.service.captions()
            .insert(
                part="snippet",
                body={"snippet": {"videoId": vid, "language": language, "name": name, "isDraft": is_draft}},
                media_body=media,
            )
            .execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "captions.insert")
        self.cache.invalidate(self.profile.slug, resource_id=vid)
        self.cache.invalidate(self.profile.slug, resource_type="captions")
        return {"success": True, "caption_id": res.get("id"), "video_id": vid, "language": language}

    def delete_captions(self, caption_id: str, *, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            return {
                "confirmation_required": True,
                "action": "delete_captions",
                "caption_id": caption_id,
                "estimated_quota_cost": 50,
                "message": "Deleting a caption track is destructive. Pass confirm=True after user confirmation.",
            }
        self.ledger.ensure_available(self._client_hash, "captions.delete")
        self._run_api(
            "captions.delete",
            lambda: self.service.captions().delete(id=caption_id).execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "captions.delete")
        self.cache.invalidate(self.profile.slug, resource_type="captions")
        return {"success": True, "deleted_caption_id": caption_id}

    def get_video_comments(
        self,
        video_id: str,
        *,
        max_results: int = 20,
        order: Literal["time", "relevance"] = "relevance",
        page_token: str | None = None,
        max_chars_per_comment: int = 600,
    ) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        clamped = max(1, min(100, int(max_results)))
        char_cap = max(50, int(max_chars_per_comment))
        res, cached = self._exec_read(
            "commentThreads.list",
            {"videoId": vid, "maxResults": clamped, "order": order, "pageToken": page_token or ""},
            "comments",
            lambda: self.service.commentThreads()
            .list(
                part="snippet,replies",
                videoId=vid,
                maxResults=clamped,
                order=order,
                pageToken=page_token,
            )
            .execute(),
            resource_id=vid,
        )
        comments = []
        for item in res.get("items", []):
            top = item.get("snippet", {}).get("topLevelComment", {})
            snip = top.get("snippet", {})
            raw_text = str(snip.get("textDisplay", ""))
            wrapped = wrap_untrusted_text(raw_text, source="youtube_comment")
            txt = str(wrapped["text"])
            truncated = len(txt) > char_cap
            if truncated:
                wrapped["text"] = txt[:char_cap] + "..."
            comments.append(
                {
                    "thread_id": item.get("id"),
                    "comment_id": top.get("id"),
                    "author": snip.get("authorDisplayName", ""),
                    "like_count": snip.get("likeCount", 0),
                    "published_at": snip.get("publishedAt", ""),
                    "reply_count": item.get("snippet", {}).get("totalReplyCount", 0),
                    "truncated": truncated,
                    "content": wrapped,
                }
            )
        return {
            "video_id": vid,
            "cached": cached,
            "next_page_token": res.get("nextPageToken"),
            "comments": comments,
        }

    def post_comment(self, video_id: str, text: str, *, dry_run: bool = False) -> dict[str, Any]:
        vid = validate_video_id(video_id)
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValidationError("Comment text cannot be empty.")
        if len(cleaned) > MAX_COMMENT_CHARS:
            raise ValidationError(f"Comment exceeds {MAX_COMMENT_CHARS} characters ({len(cleaned)}).")
        if dry_run:
            return {"dry_run": True, "video_id": vid, "text": cleaned, "estimated_quota_cost": 50}
        self.ledger.ensure_available(self._client_hash, "commentThreads.insert")
        res = self._run_api(
            "commentThreads.insert",
            lambda: self.service.commentThreads()
            .insert(
                part="snippet",
                body={"snippet": {"videoId": vid, "topLevelComment": {"snippet": {"textOriginal": cleaned}}}},
            )
            .execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "commentThreads.insert")
        self.cache.invalidate(self.profile.slug, resource_id=vid)
        return {"success": True, "video_id": vid, "comment_id": res.get("id")}

    def reply_to_comment(self, parent_comment_id: str, text: str, *, dry_run: bool = False) -> dict[str, Any]:
        cleaned = (text or "").strip()
        if not parent_comment_id or not cleaned:
            raise ValidationError("parent_comment_id and non-empty text are required.")
        if len(cleaned) > MAX_COMMENT_CHARS:
            raise ValidationError(f"Reply exceeds {MAX_COMMENT_CHARS} characters ({len(cleaned)}).")
        if dry_run:
            return {"dry_run": True, "parent_comment_id": parent_comment_id, "text": cleaned, "estimated_quota_cost": 50}
        self.ledger.ensure_available(self._client_hash, "comments.insert")
        res = self._run_api(
            "comments.insert",
            lambda: self.service.comments()
            .insert(part="snippet", body={"snippet": {"parentId": parent_comment_id, "textOriginal": cleaned}})
            .execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "comments.insert")
        self.cache.invalidate(self.profile.slug, resource_type="comments")
        return {"success": True, "reply_id": res.get("id"), "parent_comment_id": parent_comment_id}

    def moderate_comment(
        self,
        comment_id: str,
        *,
        action: Literal["published", "heldForReview", "rejected"],
        ban_author: bool = False,
        confirm: bool = False,
    ) -> dict[str, Any]:
        if action == "rejected" and not confirm:
            return {
                "confirmation_required": True,
                "comment_id": comment_id,
                "action": action,
                "ban_author": ban_author,
                "message": "Rejecting/hiding a comment (and optionally banning author) requires confirm=True.",
            }
        self.ledger.ensure_available(self._client_hash, "comments.setModerationStatus")
        self._run_api(
            "comments.setModerationStatus",
            lambda: self.service.comments()
            .setModerationStatus(
                id=comment_id,
                moderationStatus=action,
                banAuthor=ban_author if action == "rejected" else False,
            )
            .execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "comments.setModerationStatus")
        self.cache.invalidate(self.profile.slug, resource_type="comments")
        return {"success": True, "comment_id": comment_id, "moderation_status": action}

    def search_competitor_videos(
        self,
        query: str,
        *,
        max_results: int = 10,
        order: Literal["viewCount", "relevance", "date", "rating"] = "viewCount",
    ) -> dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValidationError("Search query cannot be empty.")
        clamped = max(1, min(25, int(max_results)))
        params = {"q": cleaned, "maxResults": clamped, "order": order}
        cached = self.cache.get(self.profile.slug, "search_competitor_videos", params)
        if cached is not None:
            return {**cached, "cached": True}

        self.ledger.ensure_available(self._client_hash, "search.list")
        search_res = self._run_api(
            "search.list",
            lambda: self.service.search()
            .list(part="snippet", q=cleaned, type="video", maxResults=clamped, order=order)
            .execute(),
        )
        self.ledger.record(self._client_hash, self.profile.slug, "search.list")

        ids = [it["id"]["videoId"] for it in search_res.get("items", []) if it.get("id", {}).get("videoId")]
        videos: list[dict[str, Any]] = []
        if ids:
            vid_res, _ = self._exec_read(
                "videos.list",
                {"search_ids": ids},
                "video",
                lambda: self.service.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids)).execute(),
            )
            for item in vid_res.get("items", []):
                snip = item.get("snippet", {})
                videos.append(
                    {
                        "video_id": item.get("id"),
                        "channel": wrap_untrusted_text(snip.get("channelTitle", ""), source="competitor_channel_name"),
                        "channel_id": snip.get("channelId", ""),
                        "title": wrap_untrusted_text(snip.get("title", ""), source="competitor_video_title"),
                        "publishedAt": snip.get("publishedAt", ""),
                        "duration": item.get("contentDetails", {}).get("duration", ""),
                        "views": int(item.get("statistics", {}).get("viewCount", 0) or 0),
                        "likes": int(item.get("statistics", {}).get("likeCount", 0) or 0),
                    }
                )

        result = {"query": cleaned, "videos": videos, "cached": False, "quota_cost": 101}
        self.cache.set(
            self.profile.slug,
            "search_competitor_videos",
            params,
            resource_type="search",
            payload=result,
        )
        return result

    def upload_video_api(
        self,
        file_path: str,
        *,
        title: str = "Untitled Video",
        description: str = "",
        tags: list[str] | None = None,
        category_id: str = "27",
        privacy_status: Literal["private", "unlisted", "public"] = "private",
        publish_at: str | None = None,
        dry_run: bool = False,
        progress_callback: Callable[[float], None] | None = None,
    ) -> dict[str, Any]:
        safe_path = validate_safe_file_path(
            file_path,
            allowed_extensions=VIDEO_EXTENSIONS,
            must_exist=True,
            allowed_dir=self.allowed_media_dir,
        )
        cleaned_tags = self._validate_video_fields(title=title, description=description, tags=tags)
        if publish_at is not None:
            try:
                datetime.fromisoformat(publish_at)
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid publish_at timestamp '{publish_at}'. Expected ISO-8601 (e.g. '2026-12-31T18:00:00Z')."
                ) from exc

        # Check quota BEFORE attempting resumable upload (1600 units)
        self.ledger.ensure_available(self._client_hash, "videos.insert")

        if dry_run:
            return {
                "dry_run": True,
                "file_path": str(safe_path),
                "title": title,
                "privacy_status": privacy_status,
                "publish_at": publish_at,
                "estimated_quota_cost": 1600,
                "studio_alternative": "Prefer yt-studio-upload skill to save 1,600 quota units and publish Public/Scheduled without OAuth verification.",
            }

        status_obj: dict[str, Any] = {"privacyStatus": privacy_status}
        if publish_at and privacy_status == "private":
            status_obj["publishAt"] = publish_at

        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": cleaned_tags or [],
                "categoryId": category_id,
            },
            "status": status_obj,
        }
        media = MediaFileUpload(str(safe_path), chunksize=8 * 1024 * 1024, resumable=True)
        request = self.service.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            status, response = _execute_with_retry(request.next_chunk)
            if status is not None and progress_callback is not None:
                progress_callback(float(status.progress()))
        if progress_callback is not None:
            progress_callback(1.0)

        self.ledger.record(self._client_hash, self.profile.slug, "videos.insert")
        vid = response.get("id", "")
        self.cache.invalidate(self.profile.slug, resource_type="channel")
        return {
            "success": True,
            "video_id": vid,
            "url": f"https://youtu.be/{vid}",
            "privacy_status": privacy_status,
            "note": "Unverified OAuth apps are locked to Private by YouTube; switch visibility in Studio if needed.",
        }
