from __future__ import annotations

from yt_mcp.studio_bridge.contracts import StudioHandoffPlan

FAST_STUDIO_ANALYTICS_JS = """(() => {
  const txt = document.body ? document.body.innerText : '';
  const grab = (labels) => {
    for (const label of labels) {
      const re = new RegExp(label + '\\\\s*[:\\\\n]+\\\\s*([0-9.,%KMBkmb:]+|—)', 'i');
      const m = txt.match(re);
      if (m) return m[1];
    }
    return null;
  };
  return {
    url: location.href,
    title: document.title,
    impressions: grab(['Impressions', 'مرات الظهور']),
    ctr_percent: grab(['Impressions click-through rate', 'نسبة النقر إلى الظهور']),
    views: grab(['Views', 'المشاهدات']),
    watch_time: grab(['Watch time \\\\(hours\\\\)', 'وقت المشاهدة']),
    avg_view_duration: grab(['Average view duration', 'متوسط مدة المشاهدة']),
    realtime_48h: grab(['48 hours', 'آخر 48 ساعة']),
  };
})()"""


def advise_studio_handoff(
    task_type: str,
    *,
    video_id: str | None = None,
    channel_name: str | None = None,
    channel_id: str | None = None,
    remaining_quota: int | None = None,
) -> StudioHandoffPlan:
    """Return a structured browser-skill handoff plan with direct Studio deep-links and single-pass DOM script."""
    t = task_type.strip().lower()
    base = "https://studio.youtube.com"
    ch_root = f"{base}/channel/{channel_id}" if channel_id else f"{base}"
    vid_url = f"{base}/video/{video_id}/edit" if video_id else ch_root
    identity_step = (
        f"Verify active Studio channel switches to '{channel_name}' only if avatar differs (skip menu clicks if URL already contains {channel_id or 'target channel'})."
        if channel_name
        else "Verify active channel matches target profile in studio.youtube.com."
    )

    if t in {"upload_public", "upload_scheduled", "upload_bulk", "upload"}:
        quota_note = (
            f" (remaining API quota={remaining_quota} < 1600)" if remaining_quota is not None else ""
        )
        return StudioHandoffPlan(
            task_type=task_type,
            recommended_skill="yt-studio-upload",
            studio_url=f"{ch_root}/videos/upload" if channel_id else base,
            channel_name=channel_name,
            channel_id=channel_id,
            reason=f"Avoids 1,600-unit videos.insert cost and OAuth Private lock{quota_note}.",
            quota_saved_units=1600,
            steps=[
                identity_step,
                "Open Upload modal directly -> fill SEO title/description/thumbnail prepared by MCP.",
                "Wait for Checks -> ask user approval ONCE before final Public publish.",
            ],
        )

    if t in {"ctr_impressions", "ab_test", "trends", "realtime"}:
        reach_url = (
            f"{base}/video/{video_id}/analytics/tab-reach_viewers/period-default"
            if video_id
            else (
                f"{base}/channel/{channel_id}/analytics/tab-reach_viewers/period-default"
                if channel_id
                else f"{base}/channel/analytics"
            )
        )
        return StudioHandoffPlan(
            task_type=task_type,
            recommended_skill="yt-studio-analytics",
            studio_url=reach_url,
            channel_name=channel_name,
            channel_id=channel_id,
            reason="Google withholds Impressions, CTR%, Test & Compare, and Research Trends from third-party APIs.",
            quota_saved_units=0,
            fast_dom_extractor_js=FAST_STUDIO_ANALYTICS_JS,
            steps=[
                f"Navigate directly to deep URL: {reach_url} (avoids multi-menu clicks).",
                "Run fast_dom_extractor_js ONCE via evaluate_script (or single Accessibility Snapshot) instead of repeated screenshots.",
                "Use your own reasoning with yt-analytics-mastery to interpret Impressions/CTR%/AVD and guide the creator step-by-step.",
            ],
        )

    if t in {"pin_comment", "creator_heart", "community_post", "poll"}:
        comments_url = (
            f"{base}/video/{video_id}/comments"
            if video_id
            else (f"{base}/channel/{channel_id}/comments/inbox" if channel_id else f"{base}/channel/comments")
        )
        return StudioHandoffPlan(
            task_type=task_type,
            recommended_skill="yt-studio-engage",
            studio_url=comments_url,
            channel_name=channel_name,
            channel_id=channel_id,
            reason="YouTube Data API v3 does not expose Pin Comment, Creator Heart, or Community Post endpoints.",
            quota_saved_units=0,
            steps=[
                f"Navigate directly to {comments_url}.",
                "Confirm target comment/post once with user, then apply Pin/Heart/Post.",
            ],
        )

    elements_url = f"{base}/video/{video_id}/editor" if (video_id and "trim" in t) else vid_url
    return StudioHandoffPlan(
        task_type=task_type,
        recommended_skill="yt-studio-elements",
        studio_url=elements_url,
        channel_name=channel_name,
        channel_id=channel_id,
        reason="End Screens, Info Cards, Editor Trim/Blur, Copyright Checks, and Mid-rolls are Studio-only.",
        quota_saved_units=0,
        steps=[
            f"Navigate directly to {elements_url}.",
            "Configure End Screens/Cards or inspect checks and confirm ONCE before clicking Save.",
        ],
    )
