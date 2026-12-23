# خطة الترقية الشاملة إلى v0.3.0 (World-Class Production Hardening Plan)

هذا المستند يفصّل البحث الهندسي، السبب الجذري (Root Cause)، التصميم الدقيق، خطة الاختبار المسبقة (**TDD**)، ومعيار التحقق (100% Verified) لكل عيب أو نقص تم رصده في مراجعة المشروع.

---

## الفجوة 1: أمان HTTP (فحص Origin)، صلاحيات Windows (`icacls`)، وثبات بروفايل المتصفح
- **السبب الجذري:**
  1. `chrome-devtools-mcp@latest --isolated` يمسح الجلسة بعد كل إغلاق مما يجبر المستخدم على إعادة تسجيل الدخول + 2FA باستمرار.
  2. `_BearerAuthMiddleware` في `server/app.py` لا يفحص ترويسة `Origin` (مخاطرة CSRF من تبويبات المتصفح)، و`run_http()` يطبع التوكن على `stdout`.
  3. `restrict_file_permissions()` في `security/validators.py` لا تطبّق أي تقييد صلاحيات على Windows (`os.name == "nt"`).
- **التصميم والحل:**
  - استخدام `--user-data-dir` داخل `~/.youtube-mcp/chrome-profile` في `build_client_snippets()` لثبات جلسة الاستوديو بعزل تام عن المتصفح الشخصي.
  - إضافة `_is_allowed_origin()` في HTTP middleware لرفض أي `Origin` غير `localhost` / `127.0.0.1` بـ `403`، ودعم `--token-file` مع الطباعة على `stderr`.
  - تطبيق `icacls` بدون وراثة (`/inheritance:r /grant:r "<user>:F"`) على Windows في `restrict_file_permissions()`.
- **الاختبار المسبق (TDD):** `test_http_rejects_evil_origin_header`, `test_restrict_file_permissions_windows_acl`, `test_browser_snippet_uses_persistent_isolated_profile`.

---

## الفجوة 2: نقص `list_items` في `manage_playlist`
- **السبب الجذري:** `manage_playlist` تسمح بـ `remove_item` و`reorder_item` عبر `playlist_item_id` بدون وجود أي أداة أو action يجلب قائمة العناصر ومعرفاتها!
- **التصميم والحل:** إضافة `action="list_items"` مع `max_results`, `page_token` وإرجاع `playlist_item_id`, `video_id`, `title`, `position`, `next_page_token` مع الكاش.
- **الاختبار المسبق (TDD):** `test_manage_playlist_list_items_returns_ids_and_positions`.

---

## الفجوة 3: انفجار نافذة السياق (`Context Window Overflow`) في النصوص والتعليقات
- **السبب الجذري:** `get_video_transcript` يرجع آلاف المقاطع في الفيديوهات الطويلة (> 50k tokens)، و`get_video_comments` لا يدعم pagination أو حد أحرف.
- **التصميم والحل:**
  - إضافة `offset: int = 0`, `limit: int = 100`, `start_sec: float | None = None`, `end_sec: float | None = None`, `search_query: str | None = None`, و`max_chars: int = 12000` في `TranscriptService.fetch()`.
  - إضافة `page_token` و`max_chars_per_comment` في `get_video_comments()`.
  - إرجاع `has_more`, `total_segments`, `next_offset` ليتصفح الوكيل بأمان.
- **الاختبار المسبق (TDD):** `test_transcript_pagination_time_slice_search_and_max_chars`, `test_comments_pagination_and_truncation`.

---

## الفجوة 4: دقة بروتوكول MCP 2.x (`isError=True` و`Structured Output` وفحص Schema)
- **السبب الجذري:** `run_safe` ترجع JSON نصي بخطأ مع `isError=False`، فتظن بعض الوكلاء (LangGraph/CrewAI) أن الأداة نجحت! كما تغيب اختبارات التحقق من توافق JSON Schema مع نماذج OpenAI/Anthropic.
- **التصميم والحل:**
  - إرجاع `CallToolResult(content=[TextContent(...)], is_error=True)` (أو `structured_content` عندما ينجح) مع الحفاظ على التوافق الكامل مع عملاء MCP.
  - إضافة اختبار يتحقق من خلو JSON Schema لجميع الأدوات من بنى مكسورة أو معاملات بدون وصف/نوع.
- **الاختبار المسبق (TDD):** `test_mcp_tool_sets_is_error_true_on_failure`, `test_all_tool_schemas_are_valid_json_schema`.

---

## الفجوة 5: مرونة Google API (`Retry / Exponential Backoff`) وتقارير التقدم (`MCP Progress`)
- **السبب الجذري:** طلبات `googleapiclient` لا تتعامل مع `429/500/502/503/504` و`upload_video_api` / `ffmpeg` لا ترسل `progress` للعميل.
- **التصميم والحل:**
  - دالة `execute_with_retry()` في `YouTubeDataClient` و`YouTubeAnalyticsClient` مع Exponential Backoff لرموز `[429, 500, 502, 503, 504]` (بدون إعادة طلبات `400/401/403/404`).
  - تمرير `progress_callback` في `upload_video_api` وربط `Context.report_progress()` في أدوات الرفع والمعالجة.
- **الاختبار المسبق (TDD):** `test_retry_on_transient_503_and_no_retry_on_400`, `test_upload_reports_chunk_progress`.

---

## الفجوة 6: مصادقة OAuth الحقيقية في البيئات الطرفية (`--headless`)
- **السبب الجذري:** `run_local_server(open_browser=False)` يفتح سيرفر محلي على `127.0.0.1` وهو غير قابل للوصول عن بُعد عبر SSH/WSL/Docker.
- **التصميم والحل:** إضافة مسار `authorize_profile_headless()` الذي يطبع رابط Google OAuth ويستقبل الـ redirect URL (أو code) الذي يلصقه المستخدم، مع استدعاء `flow.fetch_token(authorization_response=...)` مع PKCE/state.
- **الاختبار المسبق (TDD):** `test_oauth_headless_manual_redirect_exchange`.

---

## الفجوة 7: أوضاع الأمان للخادم (`--read-only` و`--toolsets`)
- **السبب الجذري:** تحميل الـ 26 أداة دائماً يزيد استهلاك توكنز الـ system prompt ويعرض القناة لمخاطر التعديل في جلسات التحليل فقط.
- **التصميم والحل:**
  - إضافة `read_only: bool = False` و`toolsets: list[str] | None = None` في `create_mcp_server()` وفي CLI `yt-mcp serve --read-only --toolsets analytics,captions`.
  - في وضع `read_only=True`: يتم تسجيل الأدوات المقروءة فقط (`read_only_hint=True`) وحجب كل أدوات الكتابة والحذف والوسائط المعدّلة.
- **الاختبار المسبق (TDD):** `test_server_read_only_excludes_all_mutating_tools`, `test_server_toolsets_filters_registered_tools`.

---

## الفجوة 8: اللقطات الاحتياطية والتراجع (`Snapshots & Rollback`) + التعديل الجماعي (`Bulk SEO`)
- **السبب الجذري:** تعديل بيانات فيديو قديم أو فيرال بدون نسخة احتياطية يعرّض القناة لخسارة الترتيب، وتعديل سلسلة من 10 فيديوهات يستهلك 10 دورات LLM.
- **التصميم والحل:**
  - حفظ لقطة JSON قبل كل `update_video_metadata` في `~/.youtube-mcp/snapshots/<video_id>/<timestamp>.json`.
  - إضافة أداتي `rollback_video_metadata(video_id, snapshot_id=None, dry_run=False)` و`bulk_update_metadata(updates: list[...], dry_run=True)`.
- **الاختبار المسبق (TDD):** `test_update_creates_snapshot_and_rollback_restores`, `test_bulk_update_metadata_dry_run_and_apply`.

---

## الفجوة 9: حزم السكيلز (`yt-mcp install-skills`) + أدوات السكربتات المدمجة + `ab_experiments`
- **السبب الجذري:**
  1. مجلد `skills/` لا يدخل في الـ wheel عند التثبيت عبر `pip`/`uvx`.
  2. سكربتات `chapters.py` و`hookscore.py` غير مكشوفة كأدوات MCP مباشرة.
  3. جدول `ab_experiments` لتتبع تغييرات العناوين غير منشأ بعد.
- **التصميم والحل:**
  - تضمين `skills/` عبر `pyproject.toml` + أمر `yt-mcp install-skills --target claude|cursor|codex|antigravity` + MCP Resource `youtube://skills/{name}`.
  - إضافة أداتي `validate_chapters` و`score_hook` (0 Quota) + جدول `ab_experiments` في `state.sqlite` مع أداة `track_ab_experiment`.
- **الاختبار المسبق (TDD):** `test_install_skills_copies_to_target`, `test_validate_chapters_and_score_hook_tools`, `test_ab_experiment_ledger`.

---

## الفجوة 10: جاهزية النشر العالمي (`Dockerfile`, `server.json`, Multi-OS CI)
- **التصميم والحل:**
  - إضافة `Dockerfile` خفيف ومؤمّن (non-root user)، وملف `server.json` لمعيار Official MCP Registry.
  - توسيع `.github/workflows/ci.yml` لمصفوفة `ubuntu-latest` و`windows-latest` + تشغيل الاختبارات العملية `test_practical_e2e.py`.
  - تحديث `README.md` وإعادة تشغيل كامل حزمة الاختبارات و`ruff`.
