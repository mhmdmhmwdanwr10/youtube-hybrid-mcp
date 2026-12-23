from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from youtube_transcript_api import YouTubeTranscriptApi

from yt_mcp.quota.cache import ResponseCache
from yt_mcp.security.validators import normalize_youtube_url, redact_secrets, wrap_untrusted_text

_VTT_TIME_RE = re.compile(r"(\d+:)?(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d+:)?(\d{2}):(\d{2})[.,](\d{3})")


def _to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h.rstrip(":")) if h else 0
    return hours * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _parse_vtt_or_srt(raw_text: str) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    lines = raw_text.splitlines()
    idx = 0
    while idx < len(lines):
        m = _VTT_TIME_RE.search(lines[idx])
        if not m:
            idx += 1
            continue
        start = _to_seconds(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _to_seconds(m.group(5), m.group(6), m.group(7), m.group(8))
        idx += 1
        text_buf = []
        while idx < len(lines) and lines[idx].strip():
            clean_line = re.sub(r"<[^>]+>", "", lines[idx]).strip()
            if clean_line:
                text_buf.append(clean_line)
            idx += 1
        if text_buf:
            cues.append(
                {
                    "start": round(start, 2),
                    "duration": round(max(0.0, end - start), 2),
                    "text": " ".join(text_buf),
                }
            )
    return cues


class TranscriptService:
    """Zero-quota transcript extractor using youtube-transcript-api with yt-dlp fallback."""

    def __init__(self, cache: ResponseCache) -> None:
        self.cache = cache

    def fetch(
        self,
        video_id_or_url: str,
        *,
        languages: list[str] | None = None,
        offset: int = 0,
        limit: int = 200,
        start_sec: float | None = None,
        end_sec: float | None = None,
        search_query: str | None = None,
        max_chars: int = 12000,
    ) -> dict[str, Any]:
        video_id, canonical_url = normalize_youtube_url(video_id_or_url)
        langs = languages or ["en", "ar"]
        cache_params = {"video_id": video_id, "languages": langs}
        cached = self.cache.get("global", "transcripts.fetch", cache_params)

        if cached is not None:
            all_segments = cached["segments"]
            detected_lang = cached.get("language")
            source_method = cached.get("source_method", "cache")
            is_cached = True
        else:
            all_segments = []
            detected_lang = None
            source_method = "youtube-transcript-api"
            is_cached = False
            try:
                api = YouTubeTranscriptApi()
                fetched = api.fetch(video_id, languages=langs)
                detected_lang = getattr(fetched, "language_code", langs[0])
                raw_list = fetched.to_raw_data()
                for item in raw_list:
                    wrapped = wrap_untrusted_text(str(item.get("text", "")), source="youtube_transcript")
                    all_segments.append(
                        {
                            "start": round(float(item.get("start", 0.0)), 2),
                            "duration": round(float(item.get("duration", 0.0)), 2),
                            "text": wrapped["text"],
                            "injection_suspected": wrapped["injection_suspected"],
                        }
                    )
            except Exception as primary_exc:
                source_method = "yt-dlp"
                try:
                    all_segments, detected_lang = self._fetch_via_ytdlp(canonical_url, langs)
                except Exception as fallback_exc:
                    raise RuntimeError(
                        f"Transcript unavailable for '{video_id}'. "
                        f"Primary error: {redact_secrets(str(primary_exc))}; "
                        f"Fallback error: {redact_secrets(str(fallback_exc))}"
                    ) from fallback_exc

            self.cache.set(
                "global",
                "transcripts.fetch",
                cache_params,
                resource_type="transcript",
                resource_id=video_id,
                payload={
                    "language": detected_lang,
                    "source_method": source_method,
                    "segments": all_segments,
                },
            )

        filtered = all_segments
        if start_sec is not None:
            filtered = [s for s in filtered if float(s["start"]) >= float(start_sec)]
        if end_sec is not None:
            filtered = [s for s in filtered if float(s["start"]) <= float(end_sec)]
        if search_query and search_query.strip():
            needle = search_query.strip().lower()
            filtered = [s for s in filtered if needle in str(s["text"]).lower()]

        total_segments = len(filtered)
        safe_offset = max(0, int(offset))
        safe_limit = max(1, int(limit))
        safe_chars = max(200, int(max_chars))

        page: list[dict[str, Any]] = []
        used_chars = 0
        for seg in filtered[safe_offset : safe_offset + safe_limit]:
            seg_len = len(str(seg["text"]))
            if page and used_chars + seg_len > safe_chars:
                break
            page.append(seg)
            used_chars += seg_len

        next_offset = safe_offset + len(page)
        has_more = next_offset < total_segments

        return {
            "video_id": video_id,
            "language": detected_lang,
            "source_method": source_method,
            "quota_cost": 0,
            "untrusted_external_content": True,
            "total_segments": total_segments,
            "segment_count": len(page),
            "offset": safe_offset,
            "next_offset": next_offset if has_more else None,
            "has_more": has_more,
            "segments": page,
            "cached": is_cached,
        }

    @staticmethod
    def _fetch_via_ytdlp(canonical_url: str, langs: list[str]) -> tuple[list[dict[str, Any]], str | None]:
        import yt_dlp

        with tempfile.TemporaryDirectory() as tmpdir:
            out_tmpl = str(Path(tmpdir) / "%(id)s.%(ext)s")
            opts = {
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": langs,
                "subtitlesformat": "vtt/srt/best",
                "outtmpl": out_tmpl,
                "quiet": True,
                "no_warnings": True,
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(canonical_url, download=True)

            sub_files = list(Path(tmpdir).glob("*.vtt")) + list(Path(tmpdir).glob("*.srt"))
            if not sub_files:
                raise FileNotFoundError("No subtitle files downloaded by yt-dlp.")

            chosen = sub_files[0]
            raw_cues = _parse_vtt_or_srt(chosen.read_text(encoding="utf-8", errors="replace"))
            sanitized = []
            for cue in raw_cues:
                wrapped = wrap_untrusted_text(cue["text"], source="youtube_transcript")
                sanitized.append(
                    {
                        "start": cue["start"],
                        "duration": cue["duration"],
                        "text": wrapped["text"],
                        "injection_suspected": wrapped["injection_suspected"],
                    }
                )
            lang_parts = chosen.stem.split(".")
            return sanitized, (lang_parts[-1] if len(lang_parts) > 1 else None)
