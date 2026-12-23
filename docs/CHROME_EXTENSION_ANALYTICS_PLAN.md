# YouTube Studio Analytics Co-Pilot — Chrome Extension Project Plan (Manifest V3)

## 1. Vision & Why We Need a Dedicated Chrome Extension
External browser debugging agents (`DevToolsActivePort` / screenshot loops) suffer from two fatal UX flaws inside YouTube Studio:
1. **Slow multi-second screenshot round-trips:** Taking 15+ full screenshots over the internet takes ~10–15 minutes per Studio check.
2. **Chrome M136+ remote-debugging Yes/No permission popups** interrupting the user on their default browser profile.

By building a dedicated **Manifest V3 Chrome Extension (`YouTube Studio Analytics Co-Pilot`)**, the tool lives **natively inside Chrome**:
- Reads Studio Analytics DOM/metrics in **< 100 milliseconds** (zero PNG screenshot uploads for text numbers).
- Works inside the user's already signed-in Chrome session with **zero `DevToolsActivePort` nagging**.
- Opens a sleek **Chrome Side Panel (`chrome.sidePanel`)** right alongside `https://studio.youtube.com/*` so the creator sees plain-language Arabic/English insights, understands every recommendation step-by-step, and approves actions directly.
- Can be distributed both as a companion tool to `youtube-hybrid-mcp` AND packaged as a **commercial add-on** alongside your paid scripts.

---

## 2. Core Architecture (`Extension <-> AI <-> youtube-hybrid-mcp`)

```mermaid
flowchart LR
    Studio["YouTube Studio Tab\n(studio.youtube.com/*)"]
    CS["Content Script\n(Fast Read-Only DOM & Route Observer)"]
    BG["Service Worker (background.js)\n(Tab State + Token Auth + Local Bridge)"]
    SP["Chrome Side Panel UI\n(EN/AR Analytics Co-Pilot + Step-by-Step Chat)"]
    MCP["youtube-hybrid-mcp\n(http://127.0.0.1:8000/mcp via streamable-http)"]
    LLM["AI Provider / Local Client\n(BYOK API Key or MCP Client)"]

    Studio <-->|"100ms DOM read (Zero screenshots)"| CS
    CS <-->|"chrome.runtime messages"| BG
    BG <--> SP
    BG <-->|"Bearer Token Auth (localhost only)"| MCP
    SP <-->|"AI Reasoning + yt-analytics-mastery Skills"| LLM
```

### Separation of Responsibilities (Zero Hardcoded Strategy)
- **Extension Content Script (`content.js`):** Pure observation only — extracts `Impressions`, `CTR%`, `Views`, `Watch time`, `AVD`, `New vs Returning viewers`, `Traffic Sources`, `Test & Compare` share%, `Real-time 48h`, and current `channel_id`/`video_id` from the URL & DOM in **one pass**.
- **`youtube-hybrid-mcp` (`streamable-http` on `127.0.0.1:8000`):** Supplies Data API history, `get_video_transcript` (0 Quota), competitor benchmarks, local FFmpeg prep, and safe `dry_run=True` execution.
- **AI + Skills (`yt-analytics-mastery`):** Performs **all deep reasoning** with the user — explaining clearly in plain language without jargon dumps, answering user questions, and **never modifying the channel without explicit step-by-step consent**.

---

## 3. Extension Folder Structure (`yt-studio-copilot-extension/`)

```text
yt-studio-copilot-extension/
├── manifest.json                 # Manifest V3, strict studio.youtube.com permissions
├── background.js                 # Service worker: manages sidePanel, MCP HTTP client, storage
├── content/
│   ├── studio_observer.js        # Detects Studio SPA URL changes (channel / video / analytics)
│   ├── analytics_extractor.js    # Read-only DOM/ARIA extractor for EN & AR Studio labels
│   └── sanitizer.js              # Strips control/bidi chars, prevents XSS, tags untrusted DOM
├── sidepanel/
│   ├── index.html                # Bilingual EN/AR RTL-ready UI
│   ├── styles.css                # Clean YouTube-dark / light adaptive dashboard + chat
│   ├── app.js                    # Orchestrates snapshot -> AI explanation -> dry_run consent cards
│   └── ai_client.js              # Pluggable BYOK LLM adapter (Gemini / OpenAI / Anthropic / Local)
├── shared/
│   └── contracts.js              # StudioAnalyticsSnapshot schema matching youtube-hybrid-mcp
└── tests/
    ├── extractor.test.mjs        # Unit tests against saved Studio DOM fixtures (EN & AR)
    └── sanitizer.test.mjs        # Anti-XSS & prompt-injection sanitization tests
```

---

## 4. Strict Security & Privacy Design (حماية حساب القناة والمستخدم)

1. **Minimal `manifest.json` Host Permissions:**
   - `"host_permissions": ["https://studio.youtube.com/*", "http://127.0.0.1/*"]`
   - Never requests `<all_urls>`, `cookies`, `history`, or access to `mail.google.com` / `accounts.google.com`.
   - Note: Even for `127.0.0.1`, `youtube-hybrid-mcp`'s `_BearerAuthMiddleware` validates `Origin` (allow chrome-extension:// ID via explicit config flag or local Bearer token stored in `chrome.storage.local`).
2. **Read-Only Default (`DOM Observation Only`):**
   - Phase 1–2 extension code NEVER clicks `Delete forever`, `Settings -> Permissions`, or `AdSense`.
   - All channel mutations (title/description/chapters/thumbnails) execute via `youtube-hybrid-mcp` API tools after showing a **before/after diff card** in the Side Panel and receiving user click **Approve & Apply**.
3. **Anti-XSS & Anti-Prompt-Injection:**
   - Content script reads text exclusively via `.textContent` / `innerText` (never `innerHTML` with viewer comments/titles).
   - `sanitizer.js` strips bidi overrides (`U+202A..U+202E`, `U+2066..U+2069`), caps strings, and wraps external viewer queries/comments with `untrusted_external_content: true`.
4. **No Remote Telemetry & Local Key Storage:**
   - `YOUTUBE_MCP_HTTP_TOKEN` and optional BYOK AI keys live only in `chrome.storage.local` (never synced to cloud Chrome Sync).

---

## 5. Phased Implementation Roadmap (TDD Mandatory)

### Phase 1: Manifest V3 Skeleton + Safe Content Extractor (`tests/` first)
- Write unit tests using anonymized HTML snapshots of YouTube Studio (EN & AR):
  - `Reach` tab (`Impressions`, `CTR%`, `Traffic Sources`)
  - `Audience` / `Advanced Mode` (`New vs Returning viewers` AVD & views)
  - Video-level Reach + `48h Real-time` card
- Implement `manifest.json`, `sanitizer.js`, and `analytics_extractor.js` returning exact `StudioAnalyticsSnapshot` JSON (`null` when Studio displays `"—"` or `"Not enough data"`).
- **Done criteria:** Zero hardcoded numbers, passes all unit fixture tests in `< 2s`.

### Phase 2: Chrome Side Panel Co-Pilot UI (`sidepanel/`)
- Bilingual (`AR` RTL / `EN`) Side Panel with:
  1. **Live Snapshot Card:** Shows Impressions, CTR%, New vs Returning AVD, Real-time 48h refreshed on demand in 1 click (<100ms).
  2. **"Ask Your AI Analyst" Chat:** Sends `StudioAnalyticsSnapshot` + bundled `yt-analytics-mastery` skill rules to the user's chosen LLM (or copies a 1-click prompt bundle for Antigravity/Claude/ChatGPT if user prefers zero API key setup!).
  3. **Step-by-Step Diff Approval Card:** Displays proposed title/hook/chapters from MCP `dry_run=True` side-by-side with current values before applying.

### Phase 3: Live Local Bridge to `youtube-hybrid-mcp` (`streamable-http`)
- Add `--allow-extension-origin chrome-extension://<ID>` option in `youtube-hybrid-mcp` `_is_allowed_origin` so `youtube-hybrid-mcp serve --transport streamable-http --token <token>` accepts requests safely ONLY from `localhost` and the user's pinned Chrome Extension ID (keeping strict Bearer token required).
- Bridge allows the Side Panel to invoke `get_video_transcript` (0 Quota), `get_video_details`, `search_competitor_videos`, and `update_video_metadata` seamlessly.

### Phase 4: Commercial Readiness (Free Core + Pro Licensing)
- Package cleanly for:
  - Chrome Web Store / unpacked Developer load ZIP.
  - Optional Pro tier features (Bulk competitor niche scanner, Thumbnail A/B history timeline, Automated PDF Arabic/English client audit reports) gated cleanly behind an offline-verifiable license key (Gumroad / LemonSqueezy / CodeCanyon).

---

## 6. Executable Kickoff Prompt for Next Session (البرومبت الجاهز للتنفيذ)

```text
Implement Phase 1 and Phase 2 of docs/CHROME_EXTENSION_ANALYTICS_PLAN.md in a new standalone
folder `d:\downs\yt-studio-copilot-extension\` using strict TDD:
1. Write unit tests first in `tests/extractor.test.mjs` and `tests/sanitizer.test.mjs` using
   representative EN/AR YouTube Studio DOM fixtures (including "—" / "Not enough data" -> null,
   bidi-character stripping, and prompt-injection flagging).
2. Verify tests fail before creating `manifest.json`, `content/sanitizer.js`, `content/analytics_extractor.js`,
   `background.js`, and the bilingual RTL/LTR `sidepanel/` UI (supporting zero-API-key 1-click snapshot export
   PLUS optional BYOK LLM + `127.0.0.1:8000/mcp` Bearer integration).
3. Run all Node/JS tests and verify clean `manifest.json` MV3 compliance before finishing.
```
