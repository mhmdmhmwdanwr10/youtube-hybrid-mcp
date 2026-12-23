---
name: yt-analytics-mastery
description: Complete YouTube Analytics & Studio Channel Management Knowledge Base (EN/AR): every metric formula, healthy benchmarks, traffic source mechanics, retention curve diagnostics, Shorts metrics, monetization (RPM/CPM), and algorithmic decision trees.
---

# YouTube Analytics & Channel Management Mastery (الموسوعة الكاملة لإدارة قنوات يوتيوب)

Use this skill whenever analyzing channel health, diagnosing why a video underperformed, interpreting MCP (`get_channel_analytics`, `get_video_retention`) or Browser (`yt-studio-analytics`) numbers, or advising a creator in Arabic or English.

---

## 1. The Two-Stage YouTube Algorithm (محرك التوصيات ثنائي المراحل)

1. **Candidate Generation (توليد المرشحين):** Matches a viewer's watch history, topic embeddings, and search intent against video title, description hook, transcript/captions, and engagement history.
2. **Ranking (الترتيب والمنافسة):** Scores candidate videos primarily on **Expected Watch Time per Impression** = `CTR × Average View Duration × Viewer Satisfaction (likes, survey scores, session continuation)`.

> **Golden Rule:** Never diagnose **CTR** and **Retention** separately — high CTR with poor Retention kills impressions (clickbait penalty); great Retention with low CTR never gets tested widely.

---

## 2. Complete Glossary of YouTube Analytics Metrics (EN ↔ AR)

### A. Reach & Discovery (الوصول والاكتشاف)
| Metric | Arabic | Meaning & Formula | Diagnostic Benchmarks |
| :--- | :--- | :--- | :--- |
| **Impressions** | **مرات الظهور** | Times your thumbnail appeared on screen for >= 1s (at least 50% visible). | Low impressions = weak topic demand, poor SEO indexing, or early Browse rejection. |
| **Impressions CTR (%)** | **نسبة النقر إلى الظهور (CTR)** | `(Clicks / Impressions) × 100`. Studio-only metric (`yt-studio-analytics`). | **2%–4%:** Weak packaging · **5%–8%:** Healthy · **9%+:** Strong (note: high viral impressions naturally pull CTR down as audience broadens!). |
| **Views** | **المشاهدات** | Legitimate video playbacks. | Tracked alongside Unique Viewers (`Views / Unique Viewers` = repeat-watch intensity). |
| **Unique Viewers** | **المشاهدون الفريدون** | Estimated distinct people watching over the period. | If `Unique Viewers >> Subscribers`, your reach is expanding beyond your core base. |

### B. Engagement & Retention (التفاعل والاحتفاظ بالجمهور)
| Metric | Arabic | Meaning & Formula | Diagnostic Benchmarks |
| :--- | :--- | :--- | :--- |
| **Watch Time (Hours)** | **وقت المشاهدة (بالساعات)** | Total hours viewers spent watching. | Primary growth engine (and 4,000h/12m YPP eligibility gate). |
| **AVD (Average View Duration)** | **متوسط مدة المشاهدة** | `Total Watch Time / Views`. | Compare against your own channel's **1-of-10** baseline, not other niches. |
| **AVP% (Average Percentage Viewed)** | **متوسط نسبة المشاهدة** | `(AVD / Video Length) × 100`. | **Long-form (>10m):** 35%–50%+ is strong. **Short (<5m):** 55%–70%+. **Shorts:** 90%–120%+ (loops). |
| **Hook Retention (0:00–0:30)** | **الاحتفاظ بالبداية (أول 30 ثانية)** | % of viewers still watching at 0:30 (`hook_leak_pct` in MCP). | **>= 70–75% remaining** (< 25–30% leak) = Healthy. **< 60% remaining** = Packaging mismatch or slow intro! |
| **Retention Cliffs** | **منحدرات الهبوط الحادة** | Sudden steep drops (> 0.8%–3%+) at a specific second. | Always inspect the spoken words at that exact timestamp (`get_video_retention` + transcript). |
| **Steady Slide** | **النزيف التدريجي** | Flat downward slope across the middle of the video. | Pacing/bloat problem — fix with tighter editing (`trim_dead_air`), not title changes. |
| **End Screen CTR** | **نسبة نقر شاشة النهاية** | % of viewers reaching the end who click the next video. | Healthy **3%–8%+**. Directly boosts **Session Duration (مدة الجلسة)**. |

### C. Shorts-Specific Metrics (مقاييس الفيديوهات القصيرة)
| Metric | Arabic | Meaning & Benchmark |
| :--- | :--- | :--- |
| **Viewed vs. Swiped Away (%)** | **تمت المشاهدة مقابل التمرير** | % of feed viewers who stayed past the first frame instead of swiping away. **Target: >= 70%–80% Viewed** for viral Shorts distribution. |
| **Loop / Rewatch Rate** | **معدل التكرار** | Causes **AVP > 100%**. Driven by seamless ending-to-beginning loops or high information density. |

### D. Audience & Community (الجمهور والنمو)
| Metric | Arabic | Meaning & Actionable Insight |
| :--- | :--- | :--- |
| **New vs. Returning Viewers** | **المشاهدون الجدد مقابل الدائمون** | **New viewers** prove packaging/topic discovery; **Returning viewers** prove trust & format loyalty. |
| **Subscribers Gained / Lost** | **المشتركون المكتسبون / المفقودون** | Normalize as **Subs per 1,000 views**: **5–15+** per 1k views is strong for educational/niche channels. |
| **Viewer Activity Heatmap** | **أوقات نشاط المشاهدين** | Shows when subscribers are online (used only to time initial notification burst — does NOT affect long-term Search/Browse). |

### E. Traffic Sources (مصادر الزيارات)
| Source | Arabic | What It Tells You |
| :--- | :--- | :--- |
| **Browse features** | **ميزات التصفح (الصفحة الرئيسية)** | Home feed & Subscriptions. Driven by **Thumbnail + Title CTR** and broad appeal. |
| **Suggested videos** | **الفيديوهات المقترحة** | Sidebar / Up Next. Driven by **topic adjacency + session chaining** (playlists, series, End Screens). |
| **YouTube search** | **بحث YouTube** | Intent-driven evergreen traffic. Driven by **Title keywords, first 150-char description hook, chapters, spoken transcript**. |
| **Shorts feed** | **خلاصة Shorts** | Driven by **Viewed vs. Swiped Away %** and **AVP >= 95%**. |
| **External** | **مصادر خارجية** | Google Search, WhatsApp, Telegram, embeds. Good seed traffic if viewers keep watching afterward. |

### F. Monetization & Experiments (الأرباح والتجارب)
| Metric | Arabic | Meaning & Formula |
| :--- | :--- | :--- |
| **RPM (Revenue Per Mille)** | **الأرباح لكل 1,000 مشاهدة** | `(Total Creator Revenue after YouTube cut / Total Views) × 1,000` (includes Ads, Premium, Memberships, Super Chat). |
| **Playback-based CPM** | **التكلفة لكل ألف تشغيل مربح** | Advertiser price per 1,000 **monetized playbacks** (before YouTube's 45% revenue share). |
| **Monetized Playbacks** | **عمليات التشغيل المربحة** | Views where at least one ad impression occurred (affected by ad-blockers, geography, and video length >= 8 min for mid-rolls). |
| **Test & Compare** | **اختبار ومقارنة الصور والعناوين** | Studio's native A/B/C test judging winner by **Watch Time Share %** (NOT raw clicks alone!). |

---

## 3. Diagnostic Decision Trees (شجرة التشخيص السريع)

1. **Low Impressions + Low CTR (< 3%)** -> Packaging or topic mismatch. Run `/yt-package` + `yt-studio-analytics` (check `Test & Compare`).
2. **High Impressions + High CTR (> 7%) + Low AVD (< 30% hook leak)** -> **Intro mismatch / slow preamble.** The thumbnail promised something the first 30 seconds didn't deliver immediately. Run `get_video_retention` and cut/re-hook the opening.
3. **High CTR + High Hook Retention + Sharp Mid-Video Cliff** -> Specific boring tangent, sponsor read, or technical drop. Inspect `cliffs[].said` from `get_video_retention`.
4. **High AVD/Retention + Low Impressions** -> Great video, weak packaging or narrow title. Rewrite title for broader curiosity/search intent (`update_video_metadata` with `dry_run=True`) and test a clearer thumbnail.
5. **High Search Views + Low Suggested/Browse** -> Strong educational value, weak emotional packaging. Keep Search keywords in Description/Chapters while making Title + Thumbnail more outcome-oriented.
6. **1-of-10 Studio Benchmark:** Always compare a new video's first 24h–7d CTR and AVD against the channel's last 10 uploads (`list_channel_videos`), **not** arbitrary internet averages.

---

## 4. Transparent Co-Pilot Philosophy (دور السكيل والعقل البشري مع المستخدم خطوة بخطوة)

This Skill is **domain knowledge to empower the AI's own thinking and reasoning** — it must never replace AI judgment with rigid scripts, and must never act behind the user's back:

1. **Read & Investigate Quietly (بدون إزعاج بأسئلة تقنية):**
   - Collect facts first via `list_channel_videos`, `get_channel_analytics`, `get_video_transcript` (0 Quota), `search_competitor_videos`, and `yt-studio-analytics` (when `CTR%`/`Impressions` are needed).
   - Never ask the user to explain or look up numbers you can read directly.
2. **Think Deeply, Explain Simply (التحليل بذكاء الـ AI ثم الشرح البسيط خطوة بخطوة):**
   - Reason carefully across *why* metrics look this way (channel niche, Arabic/English viewer psychology, video length vs audience intent, competitor patterns).
   - Explain clearly to the user in everyday language — **not** raw jargon dumps — and answer their questions patiently as a partner.
3. **Collaborate Step-by-Step With Clear Consent (كل خطوة بوضوح وموافقة قبل التعديل):**
   - Keep the user fully in the loop on *what* you propose to change and *why* it helps views/retention.
   - Preview drafts cleanly using `dry_run=True` (`update_video_metadata`, `bulk_update_metadata`, `trim_dead_air`, `extract_short_clip`) and **never modify live channel data or publish publicly without the user's clear OK** — without pestering them with repetitive Yes/No popups on harmless read-only checks.
