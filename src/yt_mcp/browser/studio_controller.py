from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from yt_mcp.clients.youtube_data import VIDEO_EXTENSIONS
from yt_mcp.security.validators import (
    SecurityValidationError,
    restrict_file_permissions,
    validate_safe_file_path,
    wrap_untrusted_text,
)

_ALLOWED_STUDIO_HOST = "studio.youtube.com"
_FORBIDDEN_ACTION_RE = re.compile(
    r"(?:permissions|delete.?forever|adsense|payment|monetization.?account|أذونات|الحذف\s*النهائي)",
    re.IGNORECASE,
)
_PUBLISH_TEXT_RE = re.compile(r"(?:\bpublish\b|\bschedule\b|\bsave\b|نشر|حفظ|جدولة)", re.IGNORECASE)
_ARABIC_DIGITS_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩\u066b\u066c\u066a", "0123456789.,%")


class BrowserControlError(RuntimeError):
    """Raised when Chrome/Playwright browser control fails or is misconfigured."""


def assert_allowed_studio_url(url: str) -> str:
    """Strictly restrict browser navigation to https://studio.youtube.com/*."""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != _ALLOWED_STUDIO_HOST:
        raise SecurityValidationError(
            f"Disallowed browser URL '{cleaned}'. Browser remote control is strictly restricted to https://studio.youtube.com/*."
        )
    return cleaned


def assert_safe_studio_action(*, url: str, target_text_or_selector: str = "") -> None:
    """Verify URL allowlist and block forbidden Studio zones (Permissions, Delete forever, AdSense)."""
    assert_allowed_studio_url(url)
    if _FORBIDDEN_ACTION_RE.search(url) or _FORBIDDEN_ACTION_RE.search(target_text_or_selector or ""):
        raise SecurityValidationError(
            f"Blocked forbidden YouTube Studio zone/action: '{target_text_or_selector or url}'."
        )


def _parse_metric_value(raw: str | None) -> int | float | None:
    if raw is None:
        return None
    cleaned = raw.translate(_ARABIC_DIGITS_TRANS).strip()
    if not cleaned or cleaned in {"—", "-"}:
        return None
    if re.search(r"not enough data|unavailable|غير متوفر|لا تتوفر بيانات", cleaned, re.IGNORECASE):
        return None
    m = re.match(r"^([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)\s*([KMB])?\s*%?$", cleaned, re.IGNORECASE)
    if not m:
        return None
    base = float(m.group(1).replace(",", ""))
    suffix = (m.group(2) or "").upper()
    if suffix == "K":
        return round(base * 1000)
    if suffix == "M":
        return round(base * 1_000_000)
    if suffix == "B":
        return round(base * 1_000_000_000)
    return int(base) if base.is_integer() else base


def _grab_after_labels(lines: list[str], labels: tuple[str, ...]) -> str | None:
    # First pass: exact label match so e.g. 'Views' wins over 'Engaged views from impressions'
    lowered_labels = [lbl.lower() for lbl in labels]
    for idx, line in enumerate(lines):
        low = line.lower().strip(": \t-")
        if low in lowered_labels and idx + 1 < len(lines):
            return lines[idx + 1]

    for idx, line in enumerate(lines):
        low = line.lower()
        for lbl in labels:
            pos = low.find(lbl.lower())
            if pos == -1:
                continue
            tail = line[pos + len(lbl) :].lstrip(": \t-").strip()
            if tail and not re.match(r"^(?:views|hours)\b", tail, re.IGNORECASE):
                return tail
            if idx + 1 < len(lines):
                return lines[idx + 1]
    return None


def parse_rendered_studio_analytics(
    raw_text: str,
    *,
    url: str = "",
    channel_name: str | None = None,
) -> dict[str, Any]:
    """Parse rendered YouTube Studio Analytics text into a sanitized StudioAnalyticsSnapshot dict."""
    cleaned_full = wrap_untrusted_text(raw_text, source="studio_dom_text")
    lines = [line.strip() for line in str(cleaned_full["text"]).splitlines() if line.strip()]

    vid_match = re.search(r"/video/([a-zA-Z0-9_-]{11})(?:/|$)", url or "")
    ch_match = re.search(r"/channel/(UC[a-zA-Z0-9_-]+)(?:/|$)", url or "")
    scope = "video" if vid_match else "channel"

    ch_wrapped = wrap_untrusted_text(channel_name, source="studio_channel_name") if channel_name else None

    impressions = _parse_metric_value(
        _grab_after_labels(
            lines,
            ("Thumbnail impressions", "Impressions", "مرات ظهور الصورة المصغرة", "مرات الظهور"),
        )
    )
    ctr_percent = _parse_metric_value(
        _grab_after_labels(
            lines,
            (
                "Thumbnail click-through rate",
                "Impressions click-through rate",
                "نسبة النقر إلى ظهور الصورة المصغرة",
                "نسبة النقر إلى الظهور",
            ),
        )
    )
    views = _parse_metric_value(_grab_after_labels(lines, ("Views", "المشاهدات")))
    watch_time_hours = _parse_metric_value(
        _grab_after_labels(lines, ("Watch time (hours)", "وقت المشاهدة (بالساعات)"))
    )
    avd_raw = _grab_after_labels(
        lines,
        ("Average view duration", "Avg. view duration", "متوسط مدة المشاهدة"),
    )
    avd_match = re.search(r"\b(\d{1,2}:\d{2}(?::\d{2})?)\b", avd_raw or "")
    returning_viewers = _parse_metric_value(_grab_after_labels(lines, ("Returning viewers", "المشاهدون الدائمون")))
    new_viewers = _parse_metric_value(_grab_after_labels(lines, ("New viewers", "المشاهدون الجدد")))

    realtime_48h: int | float | None = None
    for idx, line in enumerate(lines):
        if re.search(r"48\s*hour\s*views|مشاهدات\s*آخر\s*48\s*ساعة", line, re.IGNORECASE):
            for candidate_idx in (idx + 1, idx - 1):
                if 0 <= candidate_idx < len(lines):
                    val = _parse_metric_value(lines[candidate_idx])
                    if val is not None:
                        realtime_48h = val
                        break
            if realtime_48h is not None:
                break
        elif re.search(r"last\s*48\s*hours|آخر\s*48\s*ساعة", line, re.IGNORECASE):
            for candidate_idx in (idx - 1, idx + 1):
                if 0 <= candidate_idx < len(lines):
                    val = _parse_metric_value(lines[candidate_idx])
                    if val is not None:
                        realtime_48h = val
                        break
            if realtime_48h is not None:
                break

    traffic_sources: dict[str, Any] = {}
    known_sources = (
        "YouTube search",
        "Browse features",
        "Suggested videos",
        "Other YouTube features",
        "External",
        "Channel pages",
        "Direct or unknown",
        "بحث YouTube",
        "ميزات التصفح",
        "الفيديوهات المقترحة",
    )
    for idx, line in enumerate(lines):
        low = line.lower()
        for src_name in known_sources:
            if not low.startswith(src_name.lower()):
                continue
            pct_m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", line.translate(_ARABIC_DIGITS_TRANS))
            if pct_m:
                traffic_sources[src_name] = {"share_percent": float(pct_m.group(1))}
            elif low == src_name.lower() and idx + 1 < len(lines):
                next_m = re.match(
                    r"^\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*$",
                    lines[idx + 1].translate(_ARABIC_DIGITS_TRANS),
                )
                if next_m:
                    traffic_sources[src_name] = {"share_percent": float(next_m.group(1))}

    return {
        "scope": scope,
        "channel_id": ch_match.group(1) if ch_match else None,
        "video_id": vid_match.group(1) if vid_match else None,
        "channel_verified": str(ch_wrapped["text"]) if ch_wrapped else None,
        "time_window": "last_28_days",
        "impressions": impressions,
        "ctr_percent": ctr_percent,
        "views": views,
        "watch_time_hours": watch_time_hours,
        "avg_view_duration": avd_match.group(1) if avd_match else None,
        "returning_viewers": returning_viewers,
        "new_viewers": new_viewers,
        "traffic_sources": traffic_sources,
        "realtime_48h_views": realtime_48h,
        "research_queries": [],
        "captured_at": datetime.now(UTC).isoformat(),
        "security": {
            "untrusted_external_content": True,
            "injection_suspected": bool(cleaned_full["injection_suspected"])
            or bool(ch_wrapped and ch_wrapped["injection_suspected"]),
        },
    }


def merge_studio_snapshots(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Merge channel overview metrics into primary hub_content analytics without overwriting primary CTR/Impressions."""
    merged = dict(primary)
    for key in (
        "watch_time_hours",
        "realtime_48h_views",
        "returning_viewers",
        "new_viewers",
        "avg_view_duration",
        "impressions",
        "ctr_percent",
        "views",
        "channel_verified",
    ):
        if merged.get(key) is None and secondary.get(key) is not None:
            merged[key] = secondary[key]
    if not merged.get("traffic_sources") and secondary.get("traffic_sources"):
        merged["traffic_sources"] = secondary["traffic_sources"]
    primary_sec = dict(primary.get("security") or {})
    secondary_sec = dict(secondary.get("security") or {})
    merged["security"] = {
        "untrusted_external_content": True,
        "injection_suspected": bool(primary_sec.get("injection_suspected"))
        or bool(secondary_sec.get("injection_suspected")),
    }
    return merged


def _is_cdp_port_open(port: int) -> bool:
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=0.5)
    try:
        conn.request("GET", "/json/version")
        resp = conn.getresponse()
        if resp.status != 200:
            return False
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        return isinstance(payload, dict) and bool(payload.get("webSocketDebuggerUrl"))
    except (http.client.HTTPException, OSError, ValueError):
        return False
    finally:
        conn.close()


def write_studio_cdp_state(home_dir: Path, port: int) -> Path:
    """Persist the active Creator Chrome CDP port in home_dir/studio-cdp.json."""
    home = Path(home_dir)
    home.mkdir(parents=True, exist_ok=True)
    state_path = home / "studio-cdp.json"
    tmp_path = home / "studio-cdp.json.tmp"
    payload = {"port": int(port), "updated_at": datetime.now(UTC).isoformat()}
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(state_path)
    restrict_file_permissions(state_path)
    return state_path


def read_studio_cdp_port(home_dir: Path | None) -> int | None:
    if home_dir is None:
        return None
    state_path = Path(home_dir) / "studio-cdp.json"
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        port = int(data.get("port", 0))
    except (OSError, ValueError, TypeError):
        return None
    return port if 1 <= port <= 65535 else None


def _find_open_cdp_port(preferred_port: int, *, home_dir: Path | None = None) -> int | None:
    candidates: list[int] = [int(preferred_port)]
    saved_port = read_studio_cdp_port(home_dir)
    if saved_port is not None and saved_port not in candidates:
        candidates.append(saved_port)
    if int(preferred_port) == 9222:
        for fallback_port in (9223, 9224, 9225):
            if fallback_port not in candidates:
                candidates.append(fallback_port)
    for port in candidates:
        if _is_cdp_port_open(port):
            return port
    return None


class StudioBrowserController:
    """Fast Playwright/CDP controller restricted strictly to https://studio.youtube.com/*."""

    def __init__(self, *, home_dir: Path, cdp_port: int = 9222, quiet: bool | None = None) -> None:
        self.home_dir = Path(home_dir)
        self.chrome_profile_dir = (self.home_dir / "chrome-profile").resolve()
        self.cdp_port = int(cdp_port)
        if quiet is None:
            raw_q = os.environ.get("YOUTUBE_MCP_BROWSER_QUIET", "1").strip().lower()
            self.quiet = raw_q not in {"0", "false", "no", "off"}
        else:
            self.quiet = bool(quiet)

    def _with_page(self, fn):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserControlError(
                "playwright is not installed. Run: pip install 'youtube-hybrid-mcp[browser]'"
            ) from exc

        self.chrome_profile_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            active_cdp_port = _find_open_cdp_port(self.cdp_port, home_dir=self.home_dir)
            if active_cdp_port is not None:
                browser = None
                page = None
                try:
                    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{active_cdp_port}")
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    for candidate in context.pages:
                        if _ALLOWED_STUDIO_HOST in (candidate.url or ""):
                            page = candidate
                            break
                    if page is None:
                        page = context.new_page()
                except Exception:
                    if browser is not None:
                        with contextlib.suppress(Exception):
                            browser.close()
                    browser = None
                    page = None

                if browser is not None and page is not None:
                    try:
                        return fn(page)
                    finally:
                        browser.close()

            launch_args = [
                "--no-first-run",
                "--no-default-browser-check",
            ]
            if self.quiet:
                launch_args.extend(
                    [
                        "--window-position=-2400,-2400",
                        "--disable-backgrounding-occluded-windows",
                    ]
                )
            context = pw.chromium.launch_persistent_context(
                user_data_dir=str(self.chrome_profile_dir),
                channel="chrome",
                headless=False,
                args=launch_args,
            )
            page = context.pages[0] if context.pages else context.new_page()
            try:
                return fn(page)
            finally:
                context.close()

    @staticmethod
    def _check_login_redirect(page) -> dict[str, Any] | None:
        cur_url = page.url or ""
        if "accounts.google.com" in cur_url:
            return {
                "login_required": True,
                "url": cur_url,
                "message": (
                    "Google login is required in your Creator Chrome profile. "
                    "Sign in manually inside the opened Chrome window (session is saved in chrome-profile), then retry."
                ),
            }
        return None

    def fetch_analytics(
        self,
        *,
        channel_id: str | None = None,
        video_id: str | None = None,
        include_audience: bool = False,
        timeout_ms: int = 30000,
    ) -> dict[str, Any]:
        if video_id:
            target_url = f"https://studio.youtube.com/video/{video_id}/analytics/tab-reach_viewers/period-default"
        elif channel_id:
            target_url = f"https://studio.youtube.com/channel/{channel_id}/analytics/hub_content"
        else:
            target_url = "https://studio.youtube.com/"

        assert_allowed_studio_url(target_url)

        def _run(page):
            page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
            login_gate = self._check_login_redirect(page)
            if login_gate:
                return login_gate

            if target_url == "https://studio.youtube.com/":
                # Discover active channel_id from Studio URL redirect cleanly
                page.wait_for_url("**/studio.youtube.com/channel/**", timeout=timeout_ms)
                m = re.search(r"/channel/(UC[a-zA-Z0-9_-]+)", page.url or "")
                if m:
                    deep = f"https://studio.youtube.com/channel/{m.group(1)}/analytics/hub_content"
                    page.goto(deep, wait_until="domcontentloaded", timeout=timeout_ms)

            # Wait until Polymer Analytics swaps onto the target route and renders real metric cards
            if video_id:
                wait_js = """() => {
                  const t = document.body ? document.body.innerText.trim() : '';
                  const u = location.href || '';
                  return (u.includes('tab-reach') || u.includes('analytics')) && t.length > 80 && /(Thumbnail impressions|Impressions|Thumbnail click-through rate|CTR|Views|مرات الظهور|المشاهدات)/i.test(t);
                }"""
            else:
                wait_js = """() => {
                  const t = document.body ? document.body.innerText.trim() : '';
                  const u = location.href || '';
                  return (u.includes('hub_content') || u.includes('tab-reach')) && t.length > 80 && /(Thumbnail impressions|Impressions|How impressions lead to watch time|مرات ظهور الصورة المصغرة|مرات الظهور)/i.test(t);
                }"""
            page.wait_for_function(wait_js, timeout=timeout_ms)
            page.wait_for_timeout(800)
            reach_text = page.evaluate("() => document.body ? document.body.innerText : ''")
            ch_name = page.evaluate(
                """() => {
                  const el = document.querySelector('#entity-name, #channel-title, ytcp-entity-page #entity-name');
                  return el ? el.textContent.trim() : null;
                }"""
            )
            snap = parse_rendered_studio_analytics(reach_text, url=page.url or target_url, channel_name=ch_name)

            needs_overview = (
                not video_id
                and bool(snap.get("channel_id"))
                and (include_audience or snap.get("watch_time_hours") is None or snap.get("realtime_48h_views") is None)
            )
            if needs_overview:
                overview_url = f"https://studio.youtube.com/channel/{snap['channel_id']}/analytics/hub_overview"
                with contextlib.suppress(Exception):
                    page.goto(overview_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    page.wait_for_function(
                        """() => {
                          const t = document.body ? document.body.innerText.trim() : '';
                          const u = location.href || '';
                          return u.includes('hub_overview') && t.length > 80 && /(Watch time|48 hour views|Monthly audience|وقت المشاهدة)/i.test(t);
                        }""",
                        timeout=min(timeout_ms, 15000),
                    )
                    page.wait_for_timeout(700)
                    ov_text = page.evaluate("() => document.body ? document.body.innerText : ''")
                    ov_snap = parse_rendered_studio_analytics(ov_text, url=overview_url, channel_name=ch_name)
                    snap = merge_studio_snapshots(snap, ov_snap)

            return snap

        return self._with_page(_run)

    def inspect_page(
        self,
        *,
        url: str | None = None,
        include_html_snippet: bool = False,
        max_chars: int = 8000,
        timeout_ms: int = 25000,
    ) -> dict[str, Any]:
        if url:
            assert_safe_studio_action(url=url)

        def _run(page):
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                login_gate = self._check_login_redirect(page)
                if login_gate:
                    return login_gate
                with contextlib.suppress(Exception):
                    page.wait_for_function(
                        "() => document.body && document.body.innerText.trim().length > 40",
                        timeout=min(timeout_ms, 12000),
                    )
                page.wait_for_timeout(500)
            else:
                assert_allowed_studio_url(page.url)

            payload = page.evaluate(
                """(opts) => {
                  const controls = [];
                  const nodes = document.querySelectorAll('button, a[href], [role="button"], [role="tab"], input, textarea');
                  for (const n of nodes) {
                    if (controls.length >= 60) break;
                    const rect = n.getBoundingClientRect();
                    if (rect.width === 0 && rect.height === 0) continue;
                    const label = (n.getAttribute('aria-label') || n.innerText || n.getAttribute('placeholder') || '').trim().slice(0, 80);
                    if (!label) continue;
                    controls.push({
                      tag: n.tagName.toLowerCase(),
                      role: n.getAttribute('role') || n.tagName.toLowerCase(),
                      id: n.id || null,
                      label,
                    });
                  }
                  const text = (document.body ? document.body.innerText : '').slice(0, opts.maxChars);
                  let html = null;
                  if (opts.includeHtml && document.body) {
                    const clone = document.body.cloneNode(true);
                    clone.querySelectorAll('script, style, svg').forEach(e => e.remove());
                    html = clone.innerHTML.slice(0, opts.maxChars);
                  }
                  return { url: location.href, title: document.title, controls, text, html };
                }""",
                {"includeHtml": include_html_snippet, "maxChars": max(500, min(20000, int(max_chars)))},
            )
            wrapped_text = wrap_untrusted_text(payload.get("text", ""), source="studio_page_text")
            return {
                "url": payload.get("url"),
                "title": wrap_untrusted_text(payload.get("title", ""), source="studio_page_title"),
                "controls": payload.get("controls", []),
                "content": wrapped_text,
                "html_snippet": payload.get("html"),
            }

        return self._with_page(_run)

    def interact(
        self,
        *,
        action: Literal["click", "fill", "press", "wait"],
        selector: str = "",
        text: str | None = None,
        url: str | None = None,
        confirm: bool = False,
        dry_run: bool = False,
        timeout_ms: int = 12000,
    ) -> dict[str, Any]:
        target_url = url or "https://studio.youtube.com"
        assert_safe_studio_action(url=target_url, target_text_or_selector=f"{selector} {text or ''}")
        if _PUBLISH_TEXT_RE.search(selector) and not confirm:
            return {
                "confirmation_required": True,
                "action": action,
                "selector": selector,
                "message": "Saving/Publishing/Scheduling changes in YouTube Studio requires confirm=True.",
            }
        if dry_run:
            return {"dry_run": True, "action": action, "selector": selector, "url": url}

        def _run(page):
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                login_gate = self._check_login_redirect(page)
                if login_gate:
                    return login_gate
            assert_allowed_studio_url(page.url)

            if action == "wait":
                page.wait_for_selector(selector, timeout=timeout_ms)
            elif action == "click":
                page.locator(selector).first.click(timeout=timeout_ms)
            elif action == "fill":
                page.locator(selector).first.fill(text or "", timeout=timeout_ms)
            elif action == "press":
                page.locator(selector).first.press(text or "Enter", timeout=timeout_ms)
            return {"success": True, "action": action, "selector": selector, "url": page.url}

        return self._with_page(_run)

    def upload_file(
        self,
        video_path: str | Path,
        *,
        channel_id: str | None = None,
        allowed_media_dir: Path | None = None,
        dry_run: bool = False,
        timeout_ms: int = 20000,
    ) -> dict[str, Any]:
        safe_path = validate_safe_file_path(
            video_path,
            allowed_extensions=VIDEO_EXTENSIONS,
            must_exist=True,
            allowed_dir=allowed_media_dir,
        )
        target_url = (
            f"https://studio.youtube.com/channel/{channel_id}/videos/upload"
            if channel_id
            else "https://studio.youtube.com/"
        )
        assert_allowed_studio_url(target_url)
        if dry_run:
            return {"dry_run": True, "file_path": str(safe_path), "studio_url": target_url}

        def _run(page):
            page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
            login_gate = self._check_login_redirect(page)
            if login_gate:
                return login_gate
            file_input = page.locator("input[type='file']").first
            file_input.wait_for(state="attached", timeout=timeout_ms)
            file_input.set_input_files(str(safe_path))
            return {"success": True, "file_path": str(safe_path), "url": page.url}

        return self._with_page(_run)
