from __future__ import annotations

from yt_mcp.studio_bridge.fallback_advisor import advise_studio_handoff


def test_advise_studio_handoff_for_restricted_and_quota_tasks():
    plan_ctr = advise_studio_handoff("ctr_impressions", video_id="dQw4w9WgXcQ", channel_name="MyChannel")
    assert plan_ctr.recommended_skill == "yt-studio-analytics"
    assert "studio.youtube.com" in plan_ctr.studio_url
    assert plan_ctr.reason

    plan_pin = advise_studio_handoff("pin_comment", video_id="dQw4w9WgXcQ")
    assert plan_pin.recommended_skill == "yt-studio-engage"

    plan_end = advise_studio_handoff("end_screens", video_id="dQw4w9WgXcQ")
    assert plan_end.recommended_skill == "yt-studio-elements"

    plan_upload = advise_studio_handoff("upload_public", remaining_quota=800)
    assert plan_upload.recommended_skill == "yt-studio-upload"
    assert plan_upload.quota_saved_units == 1600
