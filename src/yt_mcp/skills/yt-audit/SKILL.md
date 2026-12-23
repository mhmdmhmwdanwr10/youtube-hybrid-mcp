---
name: yt-audit
description: >-
  Audit a YouTube channel end to end - packaging, consistency, the first
  fifteen seconds, and what to fix first. Use for "audit my channel", "why
  isn't my channel growing", "review my videos", or a pasted channel URL.
---

# yt-audit

An audit that lists twenty problems is a way of avoiding the one that matters. This ends in ONE fix.

## Before you start (Read & Think With MCP)

1. Gather facts quietly first using `youtube-hybrid-mcp` without making the user hunt for numbers:
   - `list_channel_videos(max_results=10)` + `get_channel_analytics(days=28)`
   - `get_video_transcript` (0 Quota) on the top 3 recent videos to hear the creator's real voice, pacing, and first 30 seconds
   - `search_competitor_videos` in the channel's niche to benchmark competitor titles and packaging
   - Call `advise_studio_action("ctr_impressions")` when Studio `CTR%` and `Impressions` are needed (`yt-studio-analytics` single-pass deep link).
2. Use your own intelligence guided by `yt-analytics-mastery` to reason through *why* the channel performs as it does — do not rely on rigid heuristics when human/editorial nuance matters.
3. Never invent a number, result, or source. If Studio reports `"Not enough data"`, explain clearly what is missing.

## What to look at, in this order

1. **The last ten titles, as a set.** Read them as a list, the way the channel page shows them. Do
   they promise different things? Run them through `../yt-package/title.py`. A channel where every
   title is the same shape has a format problem, not a title problem.
2. **The thumbnails, at feed size.** Shrink them. What survives? If three of them are unreadable at
   that size, that is the fix and nothing else matters yet.
3. **The first fifteen seconds of the three most recent.** Transcribe them and score with
   `../yt-script/hookscore.py`. This is where most channels lose.
4. **Upload rhythm.** Not frequency - CONSISTENCY. Six videos in one week and then nothing for a
   month is worse than one a fortnight forever.
5. **The retention shape**, if they can export it. `/yt-retention`.

## What to hand back

- The single biggest fix, named, with what to do this week.
- Three things that are already working, so they do not break them. Be specific; "your energy is
  good" is not an observation.
- What NOT to do yet, and why.

Never open an audit with praise you do not mean, and never end one with a list of twenty things.

## The gate (Step-by-Step With User Consent)

Explain the diagnosis and proposed fix clearly in plain words step-by-step (no technical jargon overload), preview changes cleanly with `update_video_metadata(..., dry_run=True)`, and **always get explicit user approval before modifying the channel**.
