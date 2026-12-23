# Changelog

## 0.6.0 (2026-12-23)

### Fast Studio Browser Flow, AI-First Skills & Chrome Extension Blueprint
- **10x Faster Studio Browser Automation:** `advise_studio_action` now uses `profile.channel_id` to emit direct YouTube Studio deep links (`.../analytics/tab-reach_viewers/period-default`) and includes a single-pass read-only `fast_dom_extractor_js` snippet to read CTR%/Impressions in one call instead of multi-minute screenshot loops.
- **Dedicated Creator Chrome Launcher (`yt-mcp studio-chrome`):** Launches Chrome with `--user-data-dir=~/.youtube-mcp/chrome-profile --remote-debugging-port=9222`, eliminating Chrome remote-debugging Yes/No permission prompts on the user's personal Chrome profile.
- **AI-First Skills & Co-Pilot Prompt (`channel_copilot_session`):** Keeps strategic analysis in the LLM + Skills (`yt-analytics-mastery`, `yt-audit`, `yt-studio-analytics`, `yt-studio-upload`) rather than hardcoded logic — gathering data quietly, explaining step-by-step in simple language, and never mutating channel data without user consent.
- **Chrome Extension Project Plan:** Added `docs/CHROME_EXTENSION_ANALYTICS_PLAN.md` specifying the dedicated Manifest V3 Side-Panel extension for native millisecond YouTube Studio Analytics reading and MCP bridging.

## 0.5.0 (2026-12-23)

### New Capabilities & Commercial Extension Readiness
- Added `yt_mcp.plugins` extension SDK (`importlib.metadata` entry points + explicit opt-in local script loader via `YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS=1` and `YOUTUBE_MCP_PLUGINS_DIR`) and read-only `list_installed_plugins` MCP tool.
- Added root MIT `LICENSE`, PEP 639 PyPI metadata, and GitHub Actions Trusted Publishing workflow (`.github/workflows/publish.yml`).

### Security, Reliability & Bug Fixes (Stage-3 Forensic Audit)
- **Headless OAuth Fix:** Extract `code` and verify `state` cleanly in `authorize_profile_headless()` to avoid `oauthlib` `InsecureTransportError` on `http://127.0.0.1:8080/` redirects; added actionable 7-day Testing-mode hint on `invalid_grant`.
- **Full Rollback & Cache Coherency:** `rollback_video_metadata` now restores `privacyStatus` and `selfDeclaredMadeForKids`; `update_video_metadata` bypasses stale cache before writing and invalidates `channel`/`search` caches; `delete_captions` invalidates caption caches.
- **Retry & Redaction Everywhere:** Wrapped all write/playlist/comment/caption/search API calls in `_execute_with_retry` + `redact_secrets`.
- **Multi-Tenant & Injection Hardening:** Fixed cross-profile IDOR in `ABExperimentLedger.record_result`, enforced `WhisperModel` allowlist (`tiny..turbo`), sanitized invisible bidi characters in `get_video_details` / `list_channel_videos`, and converted `_BearerAuthMiddleware` to pure UTF-8-safe ASGI middleware.
- **MCP Spec & Cross-Platform:** Preserved read-only `manage_playlist` (`list`/`list_items`) and `track_ab_experiment` (`list`) under `--read-only`; accurate `idempotent_hint=False` for non-idempotent tools; portrait FFmpeg short-crop support and Windows UTF-8 fixes across `subprocess.run` and skill CLI helpers.
