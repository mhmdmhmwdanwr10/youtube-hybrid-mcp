from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register_prompts(mcp: MCPServer) -> None:
    @mcp.prompt(
        name="optimize_video_seo",
        description="Audit and optimize a YouTube video's title (<55 chars), thumbnail synergy, description, chapters, and tags.",
    )
    def optimize_video_seo(video_id: str, channel: str = "") -> str:
        ch_hint = f" on channel '{channel}'" if channel else ""
        return (
            f"Inspect video '{video_id}'{ch_hint} by calling get_video_details and get_video_transcript. "
            "Then draft:\n"
            "1. 3 CTR-optimized titles (<= 55 chars, front-loaded hook, no duplicate text with thumbnail).\n"
            "2. A semantic 150-char hook + 00:00 chapters + 3-4 focused hashtags.\n"
            "3. Run update_video_metadata with dry_run=True first and present the diff before applying."
        )

    @mcp.prompt(
        name="diagnose_video_retention",
        description="Correlate YouTube Analytics retention drops with spoken transcript cues.",
    )
    def diagnose_video_retention(video_id: str, channel: str = "") -> str:
        ch_hint = f" on channel '{channel}'" if channel else ""
        return (
            f"Call get_video_retention(video_id='{video_id}', include_transcript_context=True){ch_hint}. "
            "Report: (1) Hook leak in the first 30s, (2) Top retention cliffs with exact seconds and spoken words, "
            "(3) Concrete pacing or opening-line fixes."
        )

    @mcp.prompt(
        name="audit_channel_health",
        description="Run a high-leverage channel audit combining Analytics API stats, transcripts, and AI reasoning via yt-analytics-mastery.",
    )
    def audit_channel_health(channel: str = "") -> str:
        ch_hint = f" for channel '{channel}'" if channel else ""
        return (
            f"Call get_channel_analytics(days=28){ch_hint}, list_channel_videos(max_results=10), and get_video_transcript on recent uploads. "
            "If CTR% and Impressions are needed, call advise_studio_action('ctr_impressions') and run fast_dom_extractor_js in ONE pass. "
            "Use yt-analytics-mastery to reason through the findings, explain clearly in plain language without jargon, and agree step-by-step on the highest-leverage fix."
        )

    @mcp.prompt(
        name="channel_copilot_session",
        description="Transparent creator co-pilot: read data silently, reason using yt-analytics-mastery, explain clearly step-by-step, and apply changes only with consent.",
    )
    def channel_copilot_session(channel: str = "") -> str:
        ch_hint = f" on channel '{channel}'" if channel else ""
        return (
            f"Act as the creator's expert YouTube strategist{ch_hint}:\n"
            "1. Gather facts first without pestering the user (list_channel_videos, get_channel_analytics, get_video_transcript, search_competitor_videos).\n"
            "2. Reason with your own intelligence using yt-analytics-mastery benchmarks (never guess numbers).\n"
            "3. Explain what is happening and WHY in simple human words step-by-step, answering any user questions clearly.\n"
            "4. Draft concrete improvements with dry_run=True and ask clearly before mutating anything on the channel."
        )
