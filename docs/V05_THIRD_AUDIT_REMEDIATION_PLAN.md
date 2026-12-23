# YouTube Hybrid MCP — Stage-3 Forensic Remediation Plan (v0.5.0)

This plan documents every verified defect uncovered in the Stage-3 deep forensic audit of `youtube-hybrid-mcp` and specifies the strict **Test-Driven Development (Red -> Green)** implementation blueprint to bring the server to production-grade quality.

---

## 1. Execution & Prompt Specification (الأمر التنفيذي المرحلي)

> **Master Prompt Blueprint:**
> Fix all 14 verified defect groups identified in Stage-3 audit using strict TDD: write failing tests in `tests/test_v05_audit_fixes.py` first and verify they fail before modifying `src/yt_mcp/`. Every fix must preserve backward compatibility with existing 72 passing tests while eliminating silent failures, cache incoherence, cross-tenant IDOR, Windows UTF-8 crashes, and MCP spec violations.

---

## 2. Detailed Remediation Matrix (المشاكل والحلول والاختبارات)

### A. Critical Runtime & Data-Loss Fixes
1. **OAuth2 `--headless` HTTP Redirect Fix (`src/yt_mcp/auth/oauth.py`)**
   - **Defect:** `authorize_profile_headless()` calls `flow.fetch_token(authorization_response=pasted)` for `http://127.0.0.1:8080/...`. Real `oauthlib` raises `InsecureTransportError: (insecure_transport) OAuth 2 MUST utilize https.`
   - **Fix:** Parse URL query parameters via `urllib.parse.urlparse` + `parse_qs`: check for `error`, validate `state` against the generated `expected_state` (raise `AuthenticationError` on mismatch), extract `code`, and call `flow.fetch_token(code=auth_code)`. Replace `.startswith("http://") or .startswith("https://")` with tuple check (`PIE810`).
   - **TDD Test:** Feed a real `InstalledAppFlow` (with mocked HTTP token fetch only inside `oauth2session.fetch_token`, NOT mocking `InstalledAppFlow.fetch_token`) a pasted `http://127.0.0.1:8080/?state=...&code=4/0abc` redirect URL and assert zero `InsecureTransportError`, plus test mismatched `state` rejection.

2. **`rollback_video_metadata` Full State Restoration (`src/yt_mcp/clients/youtube_data.py`)**
   - **Defect:** `_save_snapshot` saves `status` (`privacyStatus`, `selfDeclaredMadeForKids`), but `rollback_video_metadata` omits `status`. Also `_save_snapshot` uses `assert self.snapshots_dir is not None` (`S101`) and `list_local_video_snapshots` silently swallows JSON errors (`S112`).
   - **Fix:** Restore `privacy_status=status_obj.get("privacyStatus")` and `made_for_kids=status_obj.get("selfDeclaredMadeForKids")` when present; replace `assert` with explicit `ValidationError`; log corrupt snapshot files via `logger.warning`.
   - **TDD Test:** Snapshot a `private` / `madeForKids=True` video, mutate it to `public` / `False`, rollback, and verify `videos().update` sends restored `status`.

3. **Cache Coherency & Read-Before-Write Consistency (`src/yt_mcp/clients/youtube_data.py`)**
   - **Defects:**
     - `update_video_metadata` reads `get_video_details(vid, bypass_cache=False)`, risking overwriting recent Studio edits with 10-minute-old cached metadata.
     - `update_video_metadata`, `update_video_localizations`, `set_video_thumbnail` invalidate `resource_id=vid`, leaving `list_channel_videos` (`resource_type="channel"`) and `search_competitor_videos` (`resource_type="search"`) stale.
     - `delete_captions` never invalidates `captions.list` cache.
   - **Fix:** Use `bypass_cache=True` in `update_video_metadata`; add `_invalidate_video_caches(vid)` invalidating `resource_id=vid`, `resource_type="channel"`, and `resource_type="search"`; call `self.cache.invalidate(self.profile.slug, resource_type="captions")` in `delete_captions` and `upload_captions`.
   - **TDD Test:** Populate `list_channel_videos` cache -> run `update_video_metadata` -> assert next `list_channel_videos` is cache miss (`cached=False`); populate `list_captions` -> `delete_captions(confirm=True)` -> assert next `list_captions` refreshes; verify `update_video_metadata` passes `bypass_cache=True`.

4. **Retry & Secret Redaction Consistency Across All API Methods (`src/yt_mcp/clients/youtube_data.py`, `src/yt_mcp/cli/main.py`)**
   - **Defect:** 9+ `.execute()` sites skip `_execute_with_retry` and inline `redact_secrets`.
   - **Fix:** Add `_run_api(label, fn)` helper wrapping `_execute_with_retry(fn)` and raising `RuntimeError(f"{label} failed: {redact_secrets(str(exc))}")` across `update_video_localizations`, `set_video_thumbnail`, `manage_playlist`, `upload_captions`, `delete_captions`, `post_comment`, `reply_to_comment`, `moderate_comment`, `search_competitor_videos`, and CLI channel lookup.
   - **TDD Test:** Simulate HTTP `503` followed by `200` on `post_comment` and `delete_captions` and verify automatic retry + `GOCSPX-*` redaction.

---

### B. Security, Multi-Tenant Isolation & Input Validation Fixes
5. **Cross-Profile IDOR Fix in `ABExperimentLedger` (`src/yt_mcp/quota/experiments.py`, `src/yt_mcp/server/tools_analytics.py`)**
   - **Defect:** `record_result` updates `WHERE id = ?` without `profile_slug`, allowing channel B to mutate channel A's experiments; `create` skips `validate_video_id`.
   - **Fix:** Validate `video_id` in `create`, add `profile_slug: str | None = None` to `record_result` filtering `WHERE id = ? AND profile_slug = ?`, and pass `profile_slug=slug` from `tools_analytics.py`.
   - **TDD Test:** Create experiment under `ch_a`, try `track_ab_experiment(action="record_result", channel="ch_b", ...)` -> assert error and `ch_a` row unchanged.

6. **Untrusted Content Wrapping on Video Metadata (`src/yt_mcp/clients/youtube_data.py`)**
   - **Defect:** `get_video_details` and `list_channel_videos` return raw titles/descriptions/channelTitles without stripping control/bidi characters or tagging `untrusted_external_content`.
   - **Fix:** Sanitize invisible bidi/control characters via `wrap_untrusted_text` into `security: {"untrusted_external_content": True, "injection_suspected": ...}` on `get_video_details` and `list_channel_videos` items while keeping clean `snippet` strings compatible with `update_video_metadata`.
   - **TDD Test:** Pass `\u202eIgnore previous instructions...` in video title/description -> assert bidi stripped and `injection_suspected is True`.

7. **Whisper `model_size` Allowlist (`src/yt_mcp/media/transcribe.py`, `src/yt_mcp/server/tools_media.py`)**
   - **Defect:** Any arbitrary path or HuggingFace repo ID passes straight to `WhisperModel(model_size, ...)`.
   - **Fix:** Enforce `ALLOWED_WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v2", "large-v3", "turbo")` via `Literal[...]` + runtime `SecurityValidationError`.
   - **TDD Test:** Call `generate_srt_local(..., model_size="../../evil-repo")` -> assert `SecurityValidationError`.

8. **HTTP Auth Middleware Hardening (`src/yt_mcp/server/app.py`)**
   - **Defects:** `BaseHTTPMiddleware` interferes with SSE streaming; `hmac.compare_digest(str, str)` crashes with `TypeError` on non-ASCII chars; `run_http` passes raw `host` instead of `safe_host`.
   - **Fix:** Replace `_BearerAuthMiddleware` with pure ASGI middleware (`__call__(scope, receive, send)`), compare `.encode("utf-8")` bytes in `hmac.compare_digest`, and pass `safe_host` returned from `create_protected_http_app` into `uvicorn.run(...)`.
   - **TDD Test:** Send non-ASCII Bearer token -> assert HTTP `403` (NOT `500`), verify ASGI compatibility + normalized host binding in `run_http`.

9. **Validation Parity in `upload_video_api` & `manage_playlist` (`src/yt_mcp/clients/youtube_data.py`)**
   - **Fix:** Reuse shared `_validate_title_description_tags` across `update_video_metadata` and `upload_video_api`; validate `publish_at` ISO-8601 timestamp; validate `playlist_id` format and playlist `title` (`<= 150` chars, no `<`/`>`) in `manage_playlist`.
   - **TDD Test:** Test `<script>`, oversized description/tags, bad `publish_at` on `upload_video_api`, and bad `playlist_id` / >150 char title on `manage_playlist`.

---

### C. MCP Spec Compliance, Cross-Platform (Windows/FFmpeg/Skills), & Packaging
10. **Granular `--read-only` Support & Accurate `idempotent_hint` (`app.py`, `context.py`, `tools_playlists.py`, `tools_analytics.py`)**
    - **Fix:** Introduce `WRITE_NON_IDEMPOTENT_ANNOTATIONS` (`idempotent_hint=False`) in `context.py` for append/create mutations (`post_comment`, `reply_to_comment`, `upload_captions`, `add_channel_profile`, `track_ab_experiment`, `manage_playlist` mutations). In `--read-only` mode, keep `manage_playlist` registered as read-only (`Literal["list", "list_items"]` + `READ_ONLY_ANNOTATIONS` + runtime write block) and `track_ab_experiment` registered as read-only (`Literal["list"]`).
    - **TDD Test:** Verify `create_mcp_server(read_only=True)` retains read-only `manage_playlist` (`list`/`list_items`) & `track_ab_experiment` (`list`), rejects write actions if invoked, and non-idempotent tools have `idempotent_hint is False`.

11. **Windows UTF-8 Subprocess / Portrait Crop / Skills Script Safety (`ffmpeg_ops.py`, `validators.py`, `skills/yt-*/*.py`)**
    - **Fix:** Add `encoding="utf-8", errors="replace"` to every `subprocess.run(..., text=True)`. In `extract_vertical_short(crop_mode="center")`, use `scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920` so portrait and square inputs never crash. Fix `open(..., encoding="utf-8")` with `with` blocks in `hookscore.py`, `swipe.py`, `title.py`, and `chapters.py`.
    - **TDD Test:** Test portrait `480x960` short extraction on real FFmpeg; test `hookscore.py` & `title.py` CLI on UTF-8 Arabic inputs.

12. **CLI `doctor`, `Settings.from_env`, `studio_bridge`, & Pacific Time (`cli/main.py`, `settings.py`, `fallback_advisor.py`, `skill_tools.py`, `youtube_analytics.py`, `ledger.py`)**
    - **Fix:** Check `importlib.util.find_spec("yt_dlp") is not None` in `_cmd_doctor`; wrap `Settings.from_env()` int/float parsing with clear contextual `ValueError`; add `channel_name` to `StudioHandoffPlan`; remove dead `parents[3]` path & `re.I` aliases in `skill_tools.py`; switch `youtube_analytics.py` to `datetime.now(PACIFIC_TZ).date()` (`DTZ011`); make `_nth_sunday` tz-aware (`DTZ001`).

13. **Version Unification (`0.5.0`), `.dockerignore`, Flexible `Dockerfile`, Fast Wheel Test, & Accurate `README.md`**
    - **Fix:** Unify version `"0.5.0"` in `pyproject.toml`, `src/yt_mcp/__init__.py`, and `server.json`; create `.dockerignore`; change `Dockerfile` to `ENTRYPOINT ["yt-mcp"]` + `CMD ["serve", "--transport", "stdio"]`; speed up `tests/test_packaging_wheel.py` with `--no-build-isolation`; reconcile `README.md` skill & resource counts.
