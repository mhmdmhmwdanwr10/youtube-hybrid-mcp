# YouTube Hybrid MCP (`youtube-hybrid-mcp`)

[![PyPI version](https://img.shields.io/pypi/v/youtube-hybrid-mcp.svg)](https://pypi.org/project/youtube-hybrid-mcp/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![MCP Spec](https://img.shields.io/badge/MCP-38%20Tools%20%7C%204%20Resources%20%7C%204%20Prompts-purple)](#6-complete-mcp-reference-tools--resources--prompts)
[![Skills](https://img.shields.io/badge/Agent%20Skills-16%20Bundled-orange)](#7-the-16-bundled-agent-skills)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Security Hardened](https://img.shields.io/badge/security-hardened-brightgreen)](#4-security-architecture--user-protection)

> **Choose Language / اختر اللغة:** [🇺🇸 English Documentation](#-english-documentation) · [🇪🇬 التوثيق الكامل بالعربية](#-التوثيق-بالعربية)

**YouTube Hybrid MCP** is an open-source, security-hardened, multi-user **Model Context Protocol (MCP)** server that turns any AI assistant (**Antigravity, Claude Desktop, Cursor, OpenAI Codex, LangChain, LangGraph, CrewAI**) into a complete YouTube Channel Co-Pilot.

It solves the real-world limits of Google's official APIs by uniting **4 layers** in one local server (100% **BYOK** — no paid hosting, no shared quota bottlenecks):
1. **Fast YouTube Data API v3 & Analytics API v2** (titles, SEO, playlists, captions, comments, retention curves, SQLite daily quota ledger & TTL cache).
2. **Direct Playwright / CDP Remote Control of YouTube Studio** (`studio_fetch_analytics`, `studio_inspect_page`, `studio_interact`, `studio_upload_file`) — extracts live **CTR%**, **Impressions**, **Watch Time**, **Avg. View Duration**, **Traffic Sources**, and **Real-time 48h views** directly from the Chrome DOM in seconds (`0` API quota), and bypasses the 1,600-unit API upload cap & OAuth `Private` lock.
3. **Zero-Quota Transcripts & Local Media Prep** (`youtube-transcript-api` + `yt-dlp` + `ffmpeg` + `faster-whisper` for dead-air trimming, `9:16` Shorts cropping, and local `.srt` generation).
4. **16 Bundled Agent Skills (`skills/`)** — strategic reasoning playbooks that let AI understand CTR, retention, hooks, competitor outliers, and Studio workflows cleanly while keeping the creator informed step-by-step.

---

<a name="-english-documentation"></a>
# 🇺🇸 English Documentation

## Table of Contents (EN)
1. [Why Hybrid Architecture?](#1-why-hybrid-architecture)
2. [Quickstart & One-Step Setup (`yt-mcp init`)](#2-quickstart--one-step-setup-yt-mcp-init)
3. [Capabilities Matrix (API vs. Browser Remote Control)](#3-capabilities-matrix-api-vs-browser-remote-control)
4. [Security Architecture & User Protection](#4-security-architecture--user-protection)
5. [CLI Reference (`yt-mcp`) & Environment Variables](#5-cli-reference-yt-mcp--environment-variables)
6. [Complete MCP Reference (Tools · Resources · Prompts)](#6-complete-mcp-reference-tools--resources--prompts)
7. [The 16 Bundled Agent Skills](#7-the-16-bundled-agent-skills)
8. [Client Integration Snippets](#8-client-integration-snippets)
9. [Plugin & Commercial Extension SDK](#9-plugin--commercial-extension-sdk)
10. [Testing & Verification](#10-testing--verification)

---

## 1. Why Hybrid Architecture?

Using **only** the official YouTube Data API v3 hits strict Google walls:
- Uploading 1 video costs **1,600 quota units** out of Google's **10,000/day** default (~6 uploads/day max).
- Unverified OAuth apps force API-uploaded videos to stay **Private**.
- YouTube hides **Impressions**, **CTR%**, **Comment Pinning**, **End Screens**, and **Info Cards** from third-party APIs completely.

**`youtube-hybrid-mcp` solves this with a hybrid design:**

```mermaid
flowchart LR
    AI["AI Client\n(Claude / Codex / Antigravity / Cursor / LangGraph / CrewAI)"]
    MCP["youtube-hybrid-mcp v0.6.0\n(38 Tools · 4 Resources · 2 Templates · 4 Prompts)"]
    Guard["Security Guard\n(Path Jail · SSRF · Prompt-Injection Sanitizer · Secret Redaction)"]
    Quota["SQLite WAL Quota Ledger (Pacific Time Reset) + TTL Cache + Rollback Snapshots"]
    API["YouTube Data v3 & Analytics v2\n0-Quota Transcripts\nLocal FFmpeg / Whisper"]
    Browser["Fast Studio Remote Control (Playwright / CDP)\nchrome-profile + Quiet Mode (0 Quota)"]

    AI --> MCP
    MCP --> Guard --> Quota --> API
    MCP --> Browser
```

---

## 2. Quickstart & One-Step Setup (`yt-mcp init`)

### Step A: Install
```bash
# Recommended: includes Playwright browser remote control for Studio CTR/Impressions & uploads
pip install "youtube-hybrid-mcp[browser]"

# Full bundle: adds static-ffmpeg + faster-whisper for silence trimming, Shorts cropping, local .srt
pip install "youtube-hybrid-mcp[media,browser]"

# Or run from source:
git clone https://github.com/mhmdmhmwdanwr10/youtube-hybrid-mcp.git
cd youtube-hybrid-mcp
pip install -e ".[media,browser,dev]"
```

If you plan to use the Studio browser tools (`studio_fetch_analytics`, etc.) and Chromium isn't using local Google Chrome, Playwright works out-of-the-box with your installed Google Chrome (`channel="chrome"`).

### Step B: Get Your Free `client_secret.json` (BYOK — Runs 100% Locally)
No cloud server is needed. Google Cloud Console only provides your free personal API identity (**10,000 units/day** for your own use):
1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a project.
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Under **OAuth consent screen**, choose `External` and add your Gmail address under **Test users**.
4. Under **Credentials -> Create Credentials -> OAuth client ID**, choose **Desktop app** and download `client_secret.json`.

### Step C: Run One-Step Setup (`yt-mcp init`)
```bash
yt-mcp init --lang en --setup-chrome
# Or in Arabic:
yt-mcp init --lang ar --setup-chrome
```
What `yt-mcp init` does in one flow:
1. Saves your channel profile cleanly in `~/.youtube-mcp/profiles/<slug>/`.
2. Completes OAuth2 authentication (supports `--headless` for SSH/Docker).
3. Auto-discovers a free Chrome debugging port (skips occupied ports like `9222` automatically, writes `~/.youtube-mcp/studio-cdp.json`), and opens the isolated Creator Chrome profile (`~/.youtube-mcp/chrome-profile`) for a **one-time Google sign-in**.
4. Prints ready-to-paste configs for **Antigravity, Claude Desktop, Cursor, Codex, LangChain/LangGraph, and CrewAI**.

> **Zero repetitive logins:** After you sign in once inside the Creator Chrome profile, cookies remain saved inside `~/.youtube-mcp/chrome-profile`. Subsequent calls either attach silently to your open Studio Chrome (`cdp_port` auto-discovered via `studio-cdp.json`) or run Chrome quietly off-screen (`quiet=True`) in ~20–26 seconds without disturbing you.

---

## 3. Capabilities Matrix (API vs. Browser Remote Control)

| Area | Via Fast MCP API / Local Tools | Via Studio Browser Remote Control + `yt-studio-*` |
| :--- | :--- | :--- |
| **Video Uploads** | `upload_video_api` (fallback, 1,600 units) | `studio_upload_file` + `yt-studio-upload` (bypasses 6/day limit & `Private` lock) |
| **SEO & Metadata** | `update_video_metadata`, `bulk_update_metadata`, `rollback_video_metadata` (`dry_run=True`) | A/B thumbnail tests, paid promotion / AI disclosure checkboxes via `studio_interact` |
| **Localization** | `update_video_localizations` (multi-language titles & descriptions) | Multi-language audio tracks / Studio UI |
| **Thumbnails** | `set_video_thumbnail` (`.jpg/.png` <= 2MB, path-jail enforced) | Test & Compare thumbnail workflows |
| **Playlists** | `manage_playlist` (`list`, `list_items`, `create`, `add_video` deduped, `remove_item`, `reorder_item`) | Mark playlist as Podcast |
| **Captions & Transcripts** | `list_captions`, `upload_captions`, `delete_captions`, `get_video_transcript` (**0 quota**) | Studio subtitle timing review |
| **Comments & Community** | `get_video_comments` (paginated), `post_comment`, `reply_to_comment`, `moderate_comment` | `yt-studio-engage` (Pin comment, Creator Heart, Community Posts/Polls) |
| **Analytics & CTR** | `get_channel_analytics`, `get_video_retention` (maps drop cliffs to spoken transcript) | `studio_fetch_analytics` (extracts `Impressions`, `CTR%`, `AVD`, `Traffic Sources`, `48h views` in ~25s from `hub_content` + `hub_overview`, **0 quota**) |
| **Competitor Research** | `search_competitor_videos`, `get_video_transcript` (0 quota), `score_hook`, `validate_chapters` | Studio Inspiration / Research tab via `studio_inspect_page` |
| **Local Media Prep** | `trim_dead_air`, `extract_short_clip` (`9:16` smart crop), `generate_srt_local` (`faster-whisper`) | `yt-studio-elements` (End Screens, Info Cards, Editor Blur/Trim, Copyright checks) |

---

## 4. Security Architecture & User Protection

- **Token Isolation (No `pickle`):** OAuth tokens are persisted strictly as JSON (`token.json`) inside per-channel profile folders (`~/.youtube-mcp/profiles/<slug>/`) with restricted file permissions (`0600` on POSIX, ACL on Windows via `icacls`).
- **Secret Redaction (`redact_secrets`):** Any `access_token`, `refresh_token`, `GOCSPX-*`, or `Bearer` token is stripped from exceptions and tool outputs.
- **Strict Browser Sandboxing:**
  - `assert_allowed_studio_url` restricts Playwright/CDP strictly to `https://studio.youtube.com/*` (blocks Gmail, MyAccount, `file://`, localhost/private IPs).
  - `assert_safe_studio_action` blocks sensitive Studio zones (`Permissions`, `Delete forever`, `AdSense`, `Payment`).
  - Destructive Studio clicks (`publish`, `schedule`, `save`) require `confirm=True`.
- **Prompt Injection Defense (`wrap_untrusted_text`):** All third-party comments, competitor titles, transcripts, and scraped Studio DOM text are stripped of invisible bidi override characters, scanned for injection phrases, and tagged with `untrusted_external_content: true`.
- **Path Jail & No-SSRF:** File tools reject traversal, symlinks escaping root, `.env`, `token.json`, `client_secret.json`, `.ssh`, executables, and honor `YOUTUBE_MCP_ALLOWED_MEDIA_DIR`. Video URLs allow HTTPS YouTube hosts only. Subprocess calls (`ffmpeg`, Chrome) never use `shell=True`.
- **Safe Transports & Confirmation Gates:** Default transport is `stdio` (zero open ports). `streamable-http` binds strictly to `127.0.0.1` unless `--allow-remote`, requires constant-time `Authorization: Bearer <token>`, supports `--allow-extension-origin` CORS allowlisting, `--read-only`, and `--toolsets` filtering.

---

## 5. CLI Reference (`yt-mcp`) & Environment Variables

| Command | Purpose |
| :--- | :--- |
| `yt-mcp init [--lang en\|ar] [--setup-chrome] [--headless]` | Interactive/CLI channel onboarding, OAuth2 auth, 1-step Chrome setup, and client config snippets |
| `yt-mcp studio-chrome [--port 9222]` | Launch isolated Creator Chrome (`~/.youtube-mcp/chrome-profile`), auto-skipping busy ports & saving `studio-cdp.json` |
| `yt-mcp serve [--transport stdio\|streamable-http] [--read-only] [--toolsets ...]` | Start MCP server (`stdio` or Bearer-protected `streamable-http`) |
| `yt-mcp auth [--profile <slug>] [--headless]` | Authenticate or refresh OAuth2 token for a profile |
| `yt-mcp install-skills --target claude\|cursor\|codex\|antigravity\|custom` | Copy all 16 bundled skills into your AI agent directory |
| `yt-mcp quota [--profile <slug>]` | Inspect SQLite daily quota ledger (Pacific Time reset) |
| `yt-mcp doctor` | Check environment, active profile, analytics scope, `ffmpeg`, and `yt-dlp` availability |

### Key Environment Variables (`.env.example`)
- `YOUTUBE_MCP_HOME`: Profile & SQLite storage root (default: `~/.youtube-mcp`).
- `YOUTUBE_MCP_ALLOWED_MEDIA_DIR`: Optional directory jail for all media/thumbnail/caption file paths.
- `YOUTUBE_MCP_DAILY_QUOTA`: Daily API quota budget (default: `10000`).
- `YOUTUBE_MCP_FALLBACK_THRESHOLD`: Ratio triggering automatic Studio browser recommendation (default: `0.85`).
- `YOUTUBE_MCP_BROWSER_QUIET`: Run background Studio Chrome off-screen when not already open via CDP (`1` default, `0` to force visible window).
- `YOUTUBE_MCP_HTTP_TOKEN`: Bearer token required in `streamable-http` mode.
- `YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS` / `YOUTUBE_MCP_PLUGINS_DIR`: Opt-in directory for commercial local Python plugins.

---

## 6. Complete MCP Reference (Tools · Resources · Prompts)

The server exposes **38 Tools** (`read_write`), **20 Tools** (`--read-only`), **4 Resources**, **2 Resource Templates**, and **4 Prompts** across toolsets (`channels`, `videos`, `playlists`, `captions`, `comments`, `analytics`, `media`, `browser`):

- **Channels, Quota, Plugins & Studio Bridge (6):**
  `list_channels`, `add_channel_profile`, `switch_channel`, `get_quota_status`, `advise_studio_action`, `list_installed_plugins`
- **Fast YouTube Studio Browser Remote Control via Playwright/CDP (4):**
  `studio_fetch_analytics` *(read-only)*, `studio_inspect_page` *(read-only)*, `studio_interact` *(write)*, `studio_upload_file` *(write)*
- **Videos, SEO, Localization & Rollback (9):**
  `list_channel_videos`, `get_video_details`, `list_video_snapshots`, `update_video_metadata`, `bulk_update_metadata`, `rollback_video_metadata`, `update_video_localizations`, `set_video_thumbnail`, `upload_video_api`
- **Playlists (1):**
  `manage_playlist` (`list | list_items | create | add_video | remove_item | reorder_item`)
- **Captions & 0-Quota Transcripts (4):**
  `list_captions`, `upload_captions`, `delete_captions`, `get_video_transcript`
- **Comments & Moderation (4):**
  `get_video_comments`, `post_comment`, `reply_to_comment`, `moderate_comment`
- **Analytics, Retention, Competitors & Writing Helpers (7):**
  `get_channel_analytics`, `get_video_retention`, `get_latest_studio_snapshot`, `search_competitor_videos`, `validate_chapters`, `score_hook`, `track_ab_experiment`
- **Local FFmpeg & Whisper Media Prep (3):**
  `trim_dead_air`, `extract_short_clip`, `generate_srt_local`

### Resources & Templates
- `youtube://channels` — configured channel profiles & active selection
- `youtube://quota/status` — daily quota ledger status (Pacific Time)
- `youtube://studio/snapshot` — latest synced/scraped Studio Analytics snapshot (`CTR%`, `Impressions`, `48h views`)
- `youtube://skills` — list of bundled skills
- `youtube://video/{video_id}/context` — combined metadata, top comments & transcript
- `youtube://skills/{skill_name}` — read any skill's `SKILL.md` playbook

### Prompts
- `optimize_video_seo(video_id, channel="")`
- `diagnose_video_retention(video_id, channel="")`
- `audit_channel_health(channel="")`
- `channel_copilot_session(channel="")`

---

## 7. The 16 Bundled Agent Skills

Installable anytime via `yt-mcp install-skills --target <client>` or readable via `youtube://skills/{skill_name}`:

- **Studio Browser & Analytics Intelligence:**
  `yt-analytics-mastery`, `yt-studio-analytics`, `yt-studio-upload`, `yt-studio-engage`, `yt-studio-elements`
- **YouTube Growth & Production:**
  `yt-audit`, `yt-plan`, `yt-viral` (+ `swipe.py`), `yt-script` (+ `hookscore.py` & `hooks.json`), `yt-package` (+ `title.py`), `yt-seo`, `yt-chapters` (+ `chapters.py`), `yt-retention` (+ `retention.py`), `yt-edit` (+ `deadair.py`), `yt-shorts`, `yt-comment`

---

## 8. Client Integration Snippets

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
*(Or `"command": "uvx", "args": ["youtube-hybrid-mcp"]`, or full `.venv` path on Windows: `"D:\\path\\to\\.venv\\Scripts\\yt-mcp-server.exe"`)*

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

### Docker
```bash
docker build -t youtube-hybrid-mcp .
docker run --rm -i -v "$HOME/.youtube-mcp:/root/.youtube-mcp" youtube-hybrid-mcp serve --transport stdio
```

---

## 9. Plugin & Commercial Extension SDK

Load third-party or paid add-on tools cleanly without modifying core server code:
- **Python package entry points:** advertise under `[project.entry-points."yt_mcp.plugins"]`.
- **Optional local commercial scripts:** set `YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS=1` and `YOUTUBE_MCP_PLUGINS_DIR=/path/to/plugins`.
See [docs/COMMERCIAL_EXTENSIONS_GUIDE.md](docs/COMMERCIAL_EXTENSIONS_GUIDE.md) for the exact SDK contract.

---

## 10. Testing & Verification

```bash
# Unit & offline E2E suite
pytest -v
ruff check src tests

# Full live E2E run (requires configured channel via yt-mcp init + network)
YOUTUBE_MCP_RUN_LIVE=1 pytest -v
```

Latest verified test suite on Windows (`v0.6.0`): **`106 passed`** (including live YouTube Data API v3, live 0-quota transcripts, live Chrome CDP discovery & Studio DOM CTR/Impressions extraction, real FFmpeg processing, stdio & streamable-http server tests), **`ruff` clean**, and **`twine check` PASSED**.

---

<a name="-التوثيق-بالعربية"></a>
# 🇪🇬 التوثيق الكامل بالعربية

## فهرس المحتوى (AR)
1. [ما الذي يقدمه المشروع ولماذا المعمارية الهجينة؟](#أولاً-ما-الذي-يقدمه-المشروع-ولماذا-المعمارية-الهجينة)
2. [التثبيت والإعداد السريع في خطوة واحدة (`yt-mcp init`)](#ثانياً-التثبيت-والإعداد-السريع-في-خطوة-واحدة)
3. [مصفوفة القدرات الكاملة (API مقابل التحكم بالمتصفح)](#ثالثاً-مصفوفة-القدرات-الكاملة)
4. [الأمان وحماية حساب المستخدم](#رابعاً-الأمان-وحماية-حساب-المستخدم)
5. [مرجع أوامر الـ CLI ومتغيرات البيئة](#خامساً-مرجع-أوامر-الـ-cli-ومتغيرات-البيئة)
6. [الأدوات والموارد والقوالب والمهارات (38 أداة + 16 مهارة)](#سادساً-الأدوات-والموارد-والقوالب-والمهارات)
7. [أمثلة الربط مع العملاء (Claude / Antigravity / Cursor / Codex / LangGraph / CrewAI)](#سابعاً-أمثلة-الربط-مع-العملاء)
8. [الاختبارات والتطوير](#ثامناً-الاختبارات-والتطوير)

---

## أولاً: ما الذي يقدمه المشروع ولماذا المعمارية الهجينة؟

**YouTube Hybrid MCP** هو خادم **MCP مفتوح المصدر وهجين لإدارة قنوات يوتيوب بالكامل** بالاعتماد على الذكاء الاصطناعي، ويعمل محلياً 100% على جهازك بنظام **BYOK** (كل مستخدم بمفاتيحه وحسابه بدون استضافة أو خوادم خارجية).

### لماذا يجمع بين الـ API والتحكم المباشر في Chrome؟
- **حدود Google APIs الرسمية:**
  - رفع فيديو واحد بالـ API يستهلك **1,600 وحدة** من أصل **10,000 وحدة يومياً** (~6 فيديوهات/يوم فقط)، والتطبيقات غير الموثقة تقفل الفيديوهات المرفوعة على **`Private`**.
  - جوجل تحجب **Impressions** و**CTR%** وتثبيت التعليق **Pin** وشاشات النهاية **End Screens** و**Info Cards** عن كل تطبيقات الـ API.
- **الحل داخل هذا الخادم:**
  1. **السرعة والاعتمادية عبر YouTube Data v3 & Analytics v2:** جلب الفيديوهات، تعديل السيو بالجملة مع `dry_run` و`rollback`، قوائم التشغيل، الترجمات، التعليقات، ومنحنيات الاحتفاظ (`Retention`) مع عدّاد كوتا يومي في **SQLite** بتوقيت Pacific Time.
  2. **التحكم المباشر والسريع في متصفح Chrome عبر Playwright / CDP:** أدوات مدمجة داخل السيرفر (`studio_fetch_analytics`, `studio_inspect_page`, `studio_interact`, `studio_upload_file`) تقرأ الـ **DOM الحقيقي** لاستوديو يوتيوب (`hub_content` و`hub_overview`) لاستخراج **`CTR%` و`Impressions` و`Watch time` و`AVD` و`Real-time 48h` ومصادر الزيارات** خلال ~25 ثانية وبـ **0 Quota**، وبدون بطء تصوير الشاشة أو أسئلة Yes/No المزعجة.
  3. **سحب النصوص مجاناً + معالجة الفيديو محلياً:** سحب نصوص أي فيديو بـ **0 Quota** عبر `youtube-transcript-api` و`yt-dlp`، وقص الصمت وتجهيز Shorts العمودية `9:16` وتوليد `.srt` محلياً عبر `ffmpeg` و`faster-whisper`.
  4. **16 مهارة متخصصة (`16 مهارة`):** تمنح الذكاء الاصطناعي فهم استراتيجيات يوتيوب، قراءة الأرقام باللغة البسيطة، ومشاورة صانع المحتوى خطوة بخطوة قبل أي تعديل.

---

## ثانياً: التثبيت والإعداد السريع في خطوة واحدة

### 1. التثبيت
```bash
# التثبيت الموصى به (يشمل التحكم السريع بالمتصفح عبر Playwright):
pip install "youtube-hybrid-mcp[browser]"

# التثبيت الشامل (+ قص الصمت والشورتس بـ FFmpeg وتفريغ الصوت بـ Whisper):
pip install "youtube-hybrid-mcp[media,browser]"

# أو من الكود المصدري مباشرة:
git clone https://github.com/mhmdmhmwdanwr10/youtube-hybrid-mcp.git
cd youtube-hybrid-mcp
pip install -e ".[media,browser,dev]"
```

### 2. استخراج `client_secret.json` مجاناً (بدون فيزا أو استضافة)
1. افتح [Google Cloud Console](https://console.cloud.google.com/) وأنشئ مشروعاً جديداً.
2. فعّل **YouTube Data API v3** و**YouTube Analytics API**.
3. من **OAuth consent screen** اختر `External` وأضف إيميلك في **Test users**.
4. من **Credentials -> Create Credentials -> OAuth client ID** اختر **Desktop app** وحمّل الملف باسم `client_secret.json`.

### 3. معالج الإعداد الموحّد (`yt-mcp init`)
```bash
yt-mcp init --lang ar --setup-chrome
```
يقوم المعالج تلقائياً بـ:
1. إنشاء ملف تعريف معزول لقناتك داخل `~/.youtube-mcp/profiles/<slug>/`.
2. ربط القناة عبر OAuth2.
3. البحث عن منفذ متاح تلقائياً (وتخطي المنافذ المشغولة مثل `9222`) وحفظ المنفذ في `~/.youtube-mcp/studio-cdp.json`، ثم فتح نافذة **Creator Chrome** المعزولة (`~/.youtube-mcp/chrome-profile`) لتسجيل الدخول بحساب القناة **مرة واحدة فقط**.
4. طباعة كود الربط الجاهز لكل عملاء الذكاء الاصطناعي.

> **راحة كاملة للمستخدم بعد المرة الأولى:** بمجرد تسجيل الدخول مرة واحدة في نافذة Chrome، تُحفظ الجلسة داخل `chrome-profile`. أي استدعاء تالٍ إما يتصل بصمت بالمتصفح المفتوح عبر `studio-cdp.json`، أو يفتح المتصفح في الوضع الصامت (`quiet=True` خارج حدود الشاشة) لقراءة البيانات في ~25 ثانية وإغلاقه دون تدخل منك.

---

## ثالثاً: مصفوفة القدرات الكاملة

| المجال | عبر أدوات API / المحلية | عبر التحكم السريع بـ Chrome (`studio_*` + `yt-studio-*`) |
| :--- | :--- | :--- |
| **رفع الفيديوهات** | `upload_video_api` (احتياطي، 1,600 وحدة) | `studio_upload_file` + `yt-studio-upload` (يكسر حد 6/يوم وقفل `Private`) |
| **السيو والبيانات** | `update_video_metadata`، `bulk_update_metadata`، `rollback_video_metadata` | تجربة A/B للثامنيل وإعدادات إفصاح AI والإعلان المدفوع عبر `studio_interact` |
| **تعدد اللغات** | `update_video_localizations` للعنوان والوصف بلغات متعددة | الدبلجة وإدارة اللغات من الاستوديو |
| **الصور المصغرة** | `set_video_thumbnail` (فحص `.jpg/.png` <= 2MB) | اختبارات الثامنيل داخل الاستوديو |
| **قوائم التشغيل** | `manage_playlist` (إنشاء، عرض، إضافة بدون تكرار، حذف، إعادة ترتيب) | تمييز القائمة كبودكاست |
| **الترجمة والنصوص** | `upload_captions`، `delete_captions`، `get_video_transcript` (**0 Quota**) | مراجعة التوقيت من الاستوديو |
| **التعليقات والمجتمع** | `get_video_comments`، `post_comment`، `reply_to_comment`، `moderate_comment` | `yt-studio-engage` (تثبيت التعليق `Pin`، `Heart`، منشورات واستطلاعات المنتدى) |
| **التحليلات والاحتفاظ** | `get_channel_analytics` + `get_video_retention` (يربط الهبوط بالكلام المنطوق) | `studio_fetch_analytics` (يسحب `Impressions`, `CTR%`, `AVD`, `48h views`, `Traffic Sources` في ثوانٍ بـ **0 Quota**) |
| **المنافسون والسكربت** | `search_competitor_videos`، `get_video_transcript`، `score_hook`، `validate_chapters` | فحص تبويب Research عبر `studio_inspect_page` |
| **تجهيز الفيديو محلياً** | `trim_dead_air` (قص الصمت)، `extract_short_clip` (`9:16`)، `generate_srt_local` | `yt-studio-elements` (End Screens، Info Cards، Editor Blur/Trim، Copyright) |

---

## رابعاً: الأمان وحماية حساب المستخدم

- **تخزين آمن للتوكنات بدون `pickle`:** حفظ الجلسات في `token.json` مع تقييد الصلاحيات (`0600` على Linux/macOS و`icacls` على Windows) وعزل كل قناة في مجلدها الخاص.
- **إخفاء الأسرار تلقائياً (`redact_secrets`):** إزالة أي `access_token` أو `refresh_token` أو `GOCSPX-*` أو `Bearer` من كل الأخطاء والمخرجات.
- **حماية صارمة للمتصفح:**
  - `assert_allowed_studio_url` يمنع المتصفح من فتح أي موقع خارج `https://studio.youtube.com/*` (يحظر Gmail وMyAccount والروابط المحلية والملفات).
  - `assert_safe_studio_action` يمنع لمس `Permissions` أو `Delete forever` أو `AdSense` أو الدفع.
  - أي ضغطة نشر أو جدولة أو حفظ (`publish` / `schedule` / `save`) تتطلب تمرير `confirm=True`.
- **الحماية من Prompt Injection:** تنظيف محارف الاتجاه الخفية (`bidi`) ووسم التعليقات والنصوص وصفحات الاستوديو بـ `untrusted_external_content: true` مع فحص محاولات الحقن.
- **منع Path Traversal وSSRF وحقن الأوامر:** حظر قراءة ملفات الأسرار والمفاتيح، دعم `YOUTUBE_MCP_ALLOWED_MEDIA_DIR` لحصر ملفات الوسائط، وعدم استخدام `shell=True`.
- **حماية وضع `streamable-http`:** الوضع الافتراضي `stdio` بدون منافذ مفتوحة؛ ووضع HTTP يُربط محلياً بـ `127.0.0.1` مع إلزام `Authorization: Bearer <token>` ودعم `--allow-extension-origin` و`--read-only` و`--toolsets`.

---

## خامساً: مرجع أوامر الـ CLI ومتغيرات البيئة

| الأمر | الوظيفة |
| :--- | :--- |
| `yt-mcp init [--lang ar\|en] [--setup-chrome] [--headless]` | إعداد قناة جديدة + OAuth2 + فتح Chrome الكريتور للتسجيل مرة واحدة + طباعة إعدادات العملاء |
| `yt-mcp studio-chrome [--port 9222]` | فتح بروفايل Chrome الكريتور المعزول مع اختيار منفذ متاح تلقائياً وحفظه في `studio-cdp.json` |
| `yt-mcp serve [--transport stdio\|streamable-http] [--read-only] [--toolsets ...]` | تشغيل خادم MCP مع دعم وضع القراءة فقط وتصفية مجموعات الأدوات |
| `yt-mcp auth --profile <slug> [--headless]` | تجديد أو إعادة مصادقة OAuth لقناة محددة |
| `yt-mcp install-skills --target claude\|cursor\|codex\|antigravity\|custom` | تثبيت كل المهارات (16 مهارة) تلقائياً في مسار العميل |
| `yt-mcp quota [--profile <slug>]` | عرض استهلاك الكوتا اليومي بتوقيت Pacific Time |
| `yt-mcp doctor` | فحص القنوات والتوكنات و`ffmpeg` و`yt-dlp` والبيئة |

### أهم متغيرات البيئة (`.env.example`)
- `YOUTUBE_MCP_HOME`: مسار حفظ القنوات وقاعدة بيانات SQLite وبروفايل المتصفح (الافتراضي `~/.youtube-mcp`).
- `YOUTUBE_MCP_ALLOWED_MEDIA_DIR`: حصر ملفات الفيديو والثامنيل والترجمة داخل مجلد واحد آمن.
- `YOUTUBE_MCP_DAILY_QUOTA`: الحد اليومي للكوتا (الافتراضي `10000`).
- `YOUTUBE_MCP_FALLBACK_THRESHOLD`: نسبة الكوتا التي تقترح التحويل للمتصفح (الافتراضي `0.85`).
- `YOUTUBE_MCP_BROWSER_QUIET`: تشغيل Chrome في الخلفية خارج حدود الشاشة (`1` افتراضياً، `0` لإظهار النافذة).
- `YOUTUBE_MCP_HTTP_TOKEN`: توكن الحماية عند تشغيل `--transport streamable-http`.
- `YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS` و`YOUTUBE_MCP_PLUGINS_DIR`: لتفعيل الإضافات التجارية المحلية اختيارياً.

---

## سادساً: الأدوات والموارد والقوالب والمهارات

يوفر الخادم **38 أداة** في الوضع الكامل (و**20 أداة** في وضع `--read-only`) + **4 موارد** + **2 قوالب موارد** + **4 برومبتات جاهزة** + **16 مهارة**:

- **الحسابات والكوتا والإضافات وتوجيه الاستوديو (6):** `list_channels`, `add_channel_profile`, `switch_channel`, `get_quota_status`, `advise_studio_action`, `list_installed_plugins`
- **التحكم المباشر بمتصفح YouTube Studio عبر Playwright/CDP (4):** `studio_fetch_analytics`, `studio_inspect_page`, `studio_interact`, `studio_upload_file`
- **الفيديوهات والسيو والترجمة المترجمة والتراجع (9):** `list_channel_videos`, `get_video_details`, `list_video_snapshots`, `update_video_metadata`, `bulk_update_metadata`, `rollback_video_metadata`, `update_video_localizations`, `set_video_thumbnail`, `upload_video_api`
- **قوائم التشغيل (1):** `manage_playlist`
- **الترجمات والنصوص بـ 0 Quota (4):** `list_captions`, `upload_captions`, `delete_captions`, `get_video_transcript`
- **التعليقات والإشراف (4):** `get_video_comments`, `post_comment`, `reply_to_comment`, `moderate_comment`
- **التحليلات والمنافسون والسكربت (7):** `get_channel_analytics`, `get_video_retention`, `get_latest_studio_snapshot`, `search_competitor_videos`, `validate_chapters`, `score_hook`, `track_ab_experiment`
- **معالجة الوسائط المحلية (3):** `trim_dead_air`, `extract_short_clip`, `generate_srt_local`

> **دعم الإضافات والملحقات التجارية (Plugin SDK):** راجع [docs/COMMERCIAL_EXTENSIONS_GUIDE.md](docs/COMMERCIAL_EXTENSIONS_GUIDE.md) لمعرفة طريقة بناء أو بيع إضافات مستقلة عبر `yt_mcp.plugins`.

### الموارد والقوالب الجاهزة
- **Resources:** `youtube://channels` · `youtube://quota/status` · `youtube://studio/snapshot` · `youtube://skills`
- **Templates:** `youtube://video/{video_id}/context` · `youtube://skills/{skill_name}`
- **Prompts:** `optimize_video_seo` · `diagnose_video_retention` · `audit_channel_health` · `channel_copilot_session`

### المهارات المدمجة (16 مهارة)
`yt-analytics-mastery`, `yt-studio-analytics`, `yt-studio-upload`, `yt-studio-engage`, `yt-studio-elements`, `yt-audit`, `yt-plan`, `yt-viral`, `yt-script`, `yt-package`, `yt-seo`, `yt-chapters`, `yt-retention`, `yt-edit`, `yt-shorts`, `yt-comment`

---

## سابعاً: أمثلة الربط مع العملاء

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
*(أو باستخدام `uvx`: `"command": "uvx", "args": ["youtube-hybrid-mcp"]`)*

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

## ثامناً: الاختبارات والتطوير

```bash
# فحص الكود والاختبارات المعزولة
ruff check src tests
pytest -v

# تشغيل كامل الاختبارات مع الاختبارات الحية (بعد ربط قناة عبر yt-mcp init)
YOUTUBE_MCP_RUN_LIVE=1 pytest -v
```

---

**License:** MIT · **Repository:** https://github.com/mhmdmhmwdanwr10/youtube-hybrid-mcp · **PyPI:** https://pypi.org/project/youtube-hybrid-mcp/
