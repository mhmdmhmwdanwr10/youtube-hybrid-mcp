# YouTube Hybrid MCP (`youtube-hybrid-mcp`)

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![MCP 2.x](https://img.shields.io/badge/MCP-Tools%20%7C%20Resources%20%7C%20Prompts-purple)](#6-mcp-primitives-tools-resources-prompts)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Security Hardened](https://img.shields.io/badge/security-hardened-brightgreen)](#5-الأمان-وحماية-المستخدم-security-model)

خادم **MCP مفتوح المصدر وهجين لإدارة قنوات يوتيوب بالكامل**، يجمع بين سرعة **YouTube Data & Analytics APIs** وقوة **أتمتة متصفح YouTube Studio** ومعالجة الفيديو المحلية بـ **FFmpeg** و**16 مهارة متخصصة (Agent Skills)** — ومصمم ليعمل مع أي مستخدم بنظام **BYOK** (بدون سيرفرات أو استضافة مدفوعة) عبر:
**Antigravity · Claude Desktop · Cursor · OpenAI Codex · LangChain · LangGraph · CrewAI**

---

## 1. ما الذي بنيناه بالضبط؟ (What This Project Is)

هذا المشروع عبارة عن منظومة متكاملة من **3 طبقات** تعمل معاً لإدارة قناة يوتيوب من الفكرة والسكربت حتى الرفع والتحليل والرد على الجمهور:

1. **طبقة التنفيذ البرمجي السريع (`src/yt_mcp/` — خادم MCP):**
   - يتصل مباشرة بـ **YouTube Data API v3** و**YouTube Analytics API v2**.
   - يسحب نصوص وترجمات أي فيديو يوتيوب مجاناً وبـ **0 Quota** عبر `youtube-transcript-api` مع بديل تلقائي عبر `yt-dlp`.
   - يدير تعدد القنوات ديناميكياً عبر ملفات تعريف معزولة (`~/.youtube-mcp/profiles/<slug>/`).
   - يحمي الكوتا اليومية (10,000 وحدة بتوقيت Pacific Time) بقاعدة بيانات **SQLite** تحتوي على عدّاد يومي وكاش ذكي (TTL) يُبطل تلقائياً عند التعديل.
2. **طبقة المتصفح لكسر قيود جوجل (`skills/yt-studio-*`):**
   - أي أداة تعتمد على الـ API الرسمي مقيدة بـ **1,600 وحدة لرفع الفيديو الواحد** (~6 فيديوهات/يوم) وبقفل **`Private` للتطبيقات غير الموثقة**، كما تحجب جوجل أرقام **CTR%** و**Impressions** وتثبيت التعليقات و**End Screens**.
   - اسكيلز المتصفح الأربع (`yt-studio-upload`, `yt-studio-analytics`, `yt-studio-engage`, `yt-studio-elements`) توجه الوكيل لتنفيذ هذه المهام على متصفح المستخدم المسجل دخول في `studio.youtube.com`، وبمجرد اقتراب الكوتا من **85%** يقترح السيرفر التحويل للمتصفح تلقائياً.
3. **طبقة العقل والاستراتيجية (`skills/yt-*` — 11 مهارة + 6 أدوات Python):**
   - مهارات كتابة الهوكات والسكربتات (`yt-script`, `hookscore.py`)، فحص العنوان مع الصورة المصغرة (`yt-package`, `title.py`)، تحليل الاحتفاظ (`yt-retention`, `retention.py`)، الفصول (`yt-chapters`, `chapters.py`)، قص الصمت (`yt-edit`, `deadair.py`)، البحث عن الفيديوهات الفيرال (`yt-viral`, `swipe.py`)، السيو (`yt-seo`)، الرد على التعليقات (`yt-comment`)، التخطيط الأسبوعي (`yt-plan`)، الشورتس (`yt-shorts`)، ومراجعة القناة (`yt-audit`).

---

## 2. المعمارية الهجينة (Hybrid Architecture)

```mermaid
flowchart LR
    Agent["AI Client\n(Antigravity / Cursor / Codex / LangGraph / CrewAI)"]
    MCP["youtube-hybrid-mcp\n(38 Tools · 4 Resources · 2 Resource Templates · 4 Prompts)"]
    Sec["Security Guard\n(Path Jail · SSRF · Prompt-Injection Tagging · Redaction)"]
    Quota["SQLite Quota Ledger (PT Reset) + TTL Cache"]
    API["YouTube Data API v3\nYouTube Analytics API v2\n0-Quota Transcripts\nLocal FFmpeg / Whisper"]
    Studio["YouTube Studio Browser Skills\n(studio.youtube.com)"]

    Agent --> MCP
    MCP --> Sec --> Quota --> API
    MCP -. "Quota >= 85% أو مهام Studio الحصرية\n(رفع Public / CTR / Pin / End Screens)" .-> Studio
```

---

## 3. ماذا يقدر أن يفعل؟ (Capabilities Matrix)

| المجال | عبر خادم MCP (سريع / آلي) | عبر اسكيلز المتصفح (`yt-studio-*`) |
| :--- | :--- | :--- |
| **رفع الفيديوهات** | `upload_video_api` (احتياطي، 1,600 وحدة) | `yt-studio-upload` (أساسي: يكسر حد 6/يوم وقفل `Private`) |
| **السيو والبيانات** | تعديل العنوان، الوصف، Tags، التصنيف، اللغة، الخصوصية + `dry_run` | اختبار A/B الثامنيل (`Test & Compare`) + إفصاح AI والإعلان المدفوع |
| **تعدد اللغات** | `update_video_localizations` لترجمة العنوان والوصف لعدة لغات | الدبلجة الصوتية متعددة اللغات |
| **الصور المصغرة** | `set_video_thumbnail` (فحص `.jpg/.png` <= 2MB) | اختيار وتجربة A/B داخل الاستوديو |
| **قوائم التشغيل** | `manage_playlist` (إنشاء، جلب، إضافة مع منع التكرار، حذف، إعادة ترتيب) | تمييز القائمة كبودكاست |
| **الترجمة والنصوص** | `upload_captions` (`.srt/.vtt`)، `delete_captions`، `get_video_transcript` (0 Quota) | — |
| **التعليقات والمجتمع** | `get_video_comments`، `post_comment`، `reply_to_comment`، `moderate_comment` | `yt-studio-engage` (تثبيت التعليق `Pin`، `Heart`، منشورات واستطلاعات المنتدى) |
| **التحليلات والاحتفاظ** | `get_channel_analytics` + `get_video_retention` (يربط الهبوط بالنص المنطوق) | `yt-studio-analytics` (سحب `Impressions` و`CTR%` و`Trends` و`Real-time 48h`) |
| **المنافسون** | `search_competitor_videos` + `get_video_transcript` (0 Quota) + `swipe.py` | تبويب Research / Inspiration |
| **تجهيز الفيديو محلياً** | `trim_dead_air` (قص الصمت)، `extract_short_clip` (`9:16`)، `generate_srt_local` | `yt-studio-elements` (End Screens، Info Cards، Editor Trim/Blur، Copyright) |

---

## 4. الأمان وحماية المستخدم (Security Model)

تم تصميم المشروع لحماية المستخدم العادي من اختراق الحساب أو تسريب المفاتيح أو استغلال الوكلاء:

- **تخزين آمن للتوكنات بدون `pickle`:** حفظ الجلسات بصيغة JSON (`token.json`) مع تقييد الصلاحيات (`0600` على Linux/macOS) وعزل كل قناة في مجلد مستقل داخل `~/.youtube-mcp/profiles/`.
- **تصفية وإخفاء الأسرار (`redact_secrets`):** مسح أي `access_token` أو `refresh_token` أو `GOCSPX-...` أو `Bearer` تلقائياً من رسائل الأخطاء ومخرجات الأدوات.
- **الحماية من Prompt Injection:** تعقيم النصوص القادمة من أطراف ثالثة (تعليقات المشاهدين، عناوين المنافسين، النصوص المسحوبة)، إزالة محارف التحكم والاتجاه الخفية (`bidi overrides`)، فحص عبارات الحقن، ووسم البيانات بـ `untrusted_external_content: true`.
- **حظر Path Traversal وحماية الملفات الحساسة:** منع أي أداة من قراءة `client_secret.json` أو `token.json` أو `.env` أو مفاتيح `.ssh`، مع دعم المتغير `YOUTUBE_MCP_ALLOWED_MEDIA_DIR` لحصر ملفات الفيديو والصور داخل مجلد واحد محدد.
- **منع SSRF وحقن الأوامر:** التحقق من الروابط عبر قائمة نطاقات يوتيوب الرسمية (`HTTPS` فقط)، وتشغيل `ffmpeg` عبر قوائم معاملات صريحة بدون `shell=True`.
- **حماية وضع `streamable-http`:** النقل الافتراضي هو `stdio` (بدون أي منافذ مفتوحة). وعند تشغيل HTTP يُربط السيرفر بـ `127.0.0.1` فقط ويُفرض `Authorization: Bearer <token>` لمنع هجمات المتصفح (CSRF / DNS Rebinding).
- **بوابات المعاينة والتأكيد (`dry_run` & `confirm`):** كل أدوات التعديل تدعم `dry_run=True` للمعاينة قبل التنفيذ، والأدوات التدميرية (`delete_captions`، ورفض/حظر التعليقات) تتطلب `confirm=True`.

---

## 5. التثبيت والإعداد السريع (Quickstart)

### 1. التثبيت
```bash
pip install -e .

# لإضافة معالجة الفيديو والترجمة التلقائية المحلية (FFmpeg + faster-whisper):
pip install -e ".[media]"

# لإضافة أدوات المطورين والاختبارات:
pip install -e ".[dev]"
```

### 2. استخراج `client_secret.json` مجاناً (BYOK — بدون استضافة سحابية)
الخادم يعمل **محلياً 100% على جهازك**. ملف `client_secret.json` هو مجرد تصريح مجاني من Google Cloud يمنحك 10,000 وحدة يومياً لحسابك وحدك:
1. افتح [Google Cloud Console](https://console.cloud.google.com/) وأنشئ مشروعاً جديداً.
2. فعّل **YouTube Data API v3** و**YouTube Analytics API**.
3. من **OAuth consent screen** اختر `External` وأضف إيميلك في **Test users**.
4. من **Credentials -> Create Credentials -> OAuth client ID** اختر **Desktop app** وحمّل الملف باسم `client_secret.json`.

### 3. تشغيل معالج الإعداد (`yt-mcp init`)
```bash
yt-mcp init --lang ar   # أو --lang en
```
يقوم المعالج بربط القناة عبر OAuth2، فحص الاتصال، وطباعة إعدادات الربط الجاهزة لكل من:
- **Antigravity / Claude Desktop / Cursor** (`mcpServers` JSON)
- **OpenAI Codex** (`~/.codex/config.toml`)
- **LangChain / LangGraph** (`MultiServerMCPClient`)
- **CrewAI** (`MCPServerAdapter`)

### أوامر الـ CLI المتاحة (`yt-mcp`)
| الأمر | الوظيفة |
| :--- | :--- |
| `yt-mcp init [--lang ar\|en] [--headless]` | معالج إعداد قناة جديدة وطباعة إعدادات العملاء (يدعم SSH/Docker بـ `--headless`) |
| `yt-mcp serve [--transport stdio\|streamable-http] [--read-only] [--toolsets ...]` | تشغيل خادم MCP مع دعم وضع القراءة فقط وتصفية مجموعات الأدوات |
| `yt-mcp auth --profile <slug> [--headless]` | تجديد أو إعادة مصادقة OAuth لقناة |
| `yt-mcp install-skills --target claude\|cursor\|codex\|antigravity` | تثبيت كل المهارات (16 مهارة) تلقائياً في مسار العميل |
| `yt-mcp quota [--profile <slug>]` | عرض استهلاك الكوتا اليومي وتوزيعها بتوقيت PT |
| `yt-mcp doctor` | فحص البروفايلات والتوكنات و`ffmpeg` والبيئة |

---

## 6. MCP Primitives (Tools · Resources · Prompts)

### الأدوات الـ 38 (`Tools`)
- **الحسابات والكوتا والإضافات والربط مع الاستوديو (6):** `list_channels`, `add_channel_profile`, `switch_channel`, `get_quota_status`, `advise_studio_action`, `list_installed_plugins`
- **التحكم السريع بالمتصفح داخل YouTube Studio عبر Playwright/CDP (4):** `studio_fetch_analytics` (يسحب `CTR%` و`Impressions` و`48h` في ثوانٍ), `studio_inspect_page`, `studio_interact`, `studio_upload_file`
- **الفيديوهات والسيو والتراجع (9):** `list_channel_videos`, `get_video_details`, `list_video_snapshots`, `update_video_metadata`, `bulk_update_metadata`, `rollback_video_metadata`, `update_video_localizations`, `set_video_thumbnail`, `upload_video_api`
- **قوائم التشغيل (1):** `manage_playlist` (`list | list_items | create | add_video | remove_item | reorder_item`)
- **الترجمات والنصوص (4):** `list_captions`, `upload_captions`, `delete_captions`, `get_video_transcript` (يدعم `offset`, `limit`, `start_sec`, `end_sec`, `search_query`, `max_chars`)
- **التعليقات (4):** `get_video_comments` (يدعم `page_token` و`max_chars_per_comment`), `post_comment`, `reply_to_comment`, `moderate_comment`
- **التحليلات والمنافسين والسكربتات (7):** `get_channel_analytics`, `get_video_retention`, `get_latest_studio_snapshot`, `search_competitor_videos`, `validate_chapters`, `score_hook`, `track_ab_experiment`
- **الوسائط المحلية (3):** `trim_dead_air`, `extract_short_clip`, `generate_srt_local`

> **دعم الإضافات والملحقات المدفوعة (Plugin SDK):** يدعم الخادم تحميل حزم الإضافات تلقائياً عبر `yt_mcp.plugins` entry points أو السكربتات التجارية الاختيارية عبر `YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS=1` + `YOUTUBE_MCP_PLUGINS_DIR`. راجع [docs/COMMERCIAL_EXTENSIONS_GUIDE.md](docs/COMMERCIAL_EXTENSIONS_GUIDE.md).

### الموارد (`Resources`)
- `youtube://channels` — قائمة القنوات المربوطة والقناة النشطة
- `youtube://quota/status` — حالة الكوتا اليومية بتوقيت `America/Los_Angeles`
- `youtube://video/{video_id}/context` — سياق مجمّع للفيديو (التفاصيل + التعليقات + النص)
- `youtube://skills` و`youtube://skills/{skill_name}` — قراءة المهارات المدمجة مباشرة من أي عميل MCP

### القوالب الجاهزة (`Prompts`)
- `optimize_video_seo(video_id, channel="")`
- `diagnose_video_retention(video_id, channel="")`
- `audit_channel_health(channel="")`

---

## 7. أمثلة ربط العملاء (Client Integrations)

### Antigravity / Claude Desktop / Cursor
```json
{
  "mcpServers": {
    "youtube-hybrid": {
      "command": "yt-mcp-server",
      "args": []
    }
  }
}
```
*(أو `"command": "uvx", "args": ["youtube-hybrid-mcp"]` عند النشر على PyPI)*

### ربط المتصفح الآمن لاسكيلز `yt-studio-*` (اختياري)
- **في Antigravity:** يدعم المتصفح المدمج مباشرة (Accessibility Tree + Screenshots) لقراءة `CTR%` و`Impressions` ورفع الفيديوهات على `studio.youtube.com`.
- **في Claude Desktop / Cursor / Codex:** يمكنك إضافة `chrome-devtools-mcp` ببروفايل مخصص **ثابت لكن معزول** (`--user-data-dir`) حتى لا تضيع جلسة Google بعد كل إغلاق:
```json
{
  "mcpServers": {
    "youtube-hybrid": { "command": "yt-mcp-server", "args": [] },
    "chrome-devtools": {
      "command": "npx",
      "args": ["-y", "chrome-devtools-mcp@latest", "--user-data-dir=~/.youtube-mcp/chrome-profile"]
    }
  }
}
```
> **تنبيه أمني للمتصفح:** استخدم دائماً بروفايل Chrome مخصص لقناتك فقط (بعيداً عن إيميلك الشخصي وحساباتك البنكية). اسكيلز `yt-studio-*` محصورة بنطاق `studio.youtube.com`، ومحظور عليها فتح `Permissions` أو `Delete forever` أو `AdSense`، وتعامل التعليقات كبيانات غير موثوقة (`untrusted`)، وتطلب موافقتك قبل النشر العلني.

### OpenAI Codex (`~/.codex/config.toml`)
```toml
[mcp_servers.youtube-hybrid]
command = "yt-mcp-server"
args = []
```

### LangChain / LangGraph
```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({
    "youtube_hybrid": {
        "transport": "stdio",
        "command": "yt-mcp-server",
        "args": [],
    }
})
tools = await client.get_tools()
```

### CrewAI
```python
from crewai_tools import MCPServerAdapter
from mcp import StdioServerParameters

with MCPServerAdapter(StdioServerParameters(command="yt-mcp-server", args=[])) as youtube_tools:
    ...
```

---

## 8. الاختبارات (Unit Tests vs Practical Integration Tests)

### أ. اختبارات الوحدة المعزولة (Unit Tests — بدون اتصال شبكة)
تتحقق من المنطق، الحسابات، الأمان، وخطوط الأنابيب باستخدام mocks وSQLite مؤقتة:
```bash
pytest -v
ruff check src tests
```

### ب. الاختبارات العملية الحقيقية (Real End-to-End Integration Tests)
اختبارات عملية بدون mocks تُشغّل النظام فعلياً كعمليات حقيقية:
1. **تشغيل خادم MCP فعلياً عبر `stdio`** والاتصال به بعميل `mcp.ClientSession` الحقيقي وتنفيذ `list_tools`, `list_resources`, `list_prompts`, و`call_tool`.
2. **تشغيل خادم `streamable-http` فعلياً** والتحقق من رفض الطلبات غير المصرح بها (401/403) وقبول الطلبات المصرح بها بـ Bearer Token.
3. **معالجة فيديو حقيقي عبر `ffmpeg` الحقيقي** (توليد فيديو اختباري بصمت، قص الصمت بـ `trim_dead_air`, واقتطاع Short عمودي `1080x1920` بـ `extract_short_clip` والتحقق من الأبعاد الفعلية).
4. **اختبار سحب نص حقيقي من يوتيوب (0 Quota)** على فيديو عام عند توفر الإنترنت.
5. **اختبار القراءة الحي لقناتك (Read-Only Live API):**
   ```bash
   # يتطلب تشغيل yt-mcp init مسبقاً لربط قناة حقيقية
   YOUTUBE_MCP_RUN_LIVE=1 pytest tests/test_practical_e2e.py -v -s
   ```
