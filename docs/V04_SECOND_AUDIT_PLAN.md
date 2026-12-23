# تقرير الفحص الثاني العميق وخطة الإصلاحات (Second-Pass Audit & v0.4.0 Plan)

هذا التقرير نتيجة فحص نقدي ثانٍ للكود المبني فعلياً (`youtube-hybrid-mcp 0.3.0`)، وبناء حزمة Wheel حقيقية، وفحص حدود الأمان، والتزامن، ومعالجة الوسائط، وتجربة المطور.

---

## ملخص التقييم الصادق (Strengths vs. Real Defects)

### ما نجح بالفعل:
- خادم MCP يعمل فعلياً عبر `stdio` و`streamable-http` مع Bearer Token + فحص `Origin`.
- قص الصمت واقتطاع `1080x1920` يعملان فعلياً عبر `ffmpeg` و`ffprobe`.
- سحب النصوص الحي يعمل بتكلفة `0 Quota` مع كاش SQLite.
- حماية ممتازة من `pickle` وSSRF وPath Traversal وحقن التعليقات.

### 8 عيوب حقيقية مكتشفة في الفحص الثاني:

| # | التصنيف | العيب الحقيقي المكتشف | الحل الدقيق |
| :---: | :--- | :--- | :--- |
| **1** | **Packaging (حرج)** | عند بناء `.whl` فعلياً (`pip wheel`), مجلد `skills/` **غير موجود نهائياً داخل الـ wheel** لأن `MANIFEST.in` لا يدخل في `bdist_wheel`! وبالتالي `yt-mcp install-skills` و`youtube://skills/*` سيفشلان عند التثبيت عبر `uvx`/`pip`. | نقل المهارات كمصدر وحيد داخل `src/yt_mcp/skills/` وتضمينها عبر `[tool.setuptools.package-data]` واستخدام `importlib.resources` + اختبار بناء `.whl` حقيقي. |
| **2** | **Media (`ffmpeg_ops.py`)** | 1) `trim_dead_air` تفشل فوراً إذا كان الفيديو **بدون مسار صوتي** (`[0:a]` crash). 2) لا يوجد `timeout` لـ `subprocess.run`. 3) `tools_media.py` تشغّل FFmpeg على حلقة `asyncio` الرئيسية فتجمّد الخادم. | فحص وجود مسار صوت عبر `ffprobe` (أو عدم طلبه إذا غاب)، إضافة `timeout_seconds=600`، وتشغيل أدوات الوسائط في Thread عبر `anyio.to_thread.run_sync`. |
| **3** | **Security (`validators.py` & `youtube_data.py`)** | 1) `update_video_metadata` لا تمنع `<` و`>` المحظورة في YouTube titles/descriptions (تسبب `400` وتهدر الكوتا). 2) `post_comment`/`reply_to_comment` بلا حد طول (`10,000`). 3) `search_competitor_videos` لا تعقّم `channelTitle`. 4) غياب اختبار هروب `symlink` واختبار حماية مجلد `snapshots`. | إضافة فحص `< >`، حد تعليق `10,000` حرف، تعقيم `channelTitle` بـ `wrap_untrusted_text`، حظر الوصول لمجلد `snapshots`، واختبارات اختراق حقيقية للـ symlink. |
| **4** | **Concurrency (`quota/*.py`)** | SQLite في `ledger.py` و`cache.py` و`experiments.py` لا تستخدم `WAL` mode ولا `busy_timeout` ولا تنظيف الكاش المنتهي (`prune_expired`), مما يسبب `database is locked` عند استدعاءات متوازية. | تفعيل `PRAGMA journal_mode=WAL;` و`PRAGMA busy_timeout=5000;` ودالة `prune_expired()` + اختبار تزامن متوازي (`ThreadPoolExecutor`). |
| **5** | **Analytics (`youtube_analytics.py`)** | `get_video_retention` لا تستخدم `_execute_with_retry` (بعكس `get_channel_overview`)، وتتجاهل `relativeRetentionPerformance` رغم جلبه من API. | إضافة `_execute_with_retry` وحساب `avg_relative_performance` وتقييم مقارنة الأداء بمثيلات الطول. |
| **6** | **Typed Schemas (`tools_videos.py`)** | `bulk_update_metadata` تستخدم `list[dict[str, Any]]` بدون schema واضح للحقول للـ LLM. | استبدالها بنموذج `VideoMetadataUpdateItem(BaseModel)` لتوليد JSON Schema صريح لكل حقل. |
| **7** | **Observability & Snapshots** | 1) لا توجد أداة `list_video_snapshots` لمعرفة النسخ المحفوظة قبل التراجع. 2) `yt-mcp doctor` لا يفحص وجود `yt-analytics.readonly` في التوكن ولا `skills_available` ولا تحذير `allowed_media_dir`. | إضافة `list_video_snapshots` وترقية `yt-mcp doctor` بفحوصات الأمان والـ scopes والمهارات. |
| **8** | **Real E2E Coverage** | غياب اختبار عملي حقيقي يبني `.whl`، واختبار تزامن SQLite، واختبار فيديو صامت بدون مسار صوت، واختبار symlink escape. | توسيع `tests/test_practical_e2e.py` و`tests/test_packaging_wheel.py` لتغطيتها فعلياً. |

---

## ترتيب التنفيذ الصارم (TDD Sequential Execution)
1. **العيب 1:** `test_packaging_wheel.py` (Red) -> نقل المهارات إلى `src/yt_mcp/skills/` + `package-data` + `importlib.resources` -> التحقق 100% ببناء `.whl` حقيقي.
2. **العيب 2:** اختبارات الفيديو بدون صوت + timeout + async thread (Red) -> إصلاح `ffmpeg_ops.py` و`tools_media.py` -> التحقق العملي بـ `ffmpeg` الحقيقي.
3. **العيب 3 و4:** اختبارات `symlink`، `< >`، `snapshots`، وتزامن SQLite `WAL` (Red) -> إصلاح `validators.py`, `youtube_data.py`, `ledger.py`, `cache.py`, `experiments.py` -> التحقق 100%.
4. **العيب 5 و6 و7:** اختبارات `relativeRetentionPerformance`، `VideoMetadataUpdateItem` schema، `list_video_snapshots`، و`doctor` (Red) -> التنفيذ -> التحقق 100% + `ruff` + كامل الاختبارات.
