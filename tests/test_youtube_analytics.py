from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from yt_mcp.clients.youtube_analytics import YouTubeAnalyticsClient
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.quota.ledger import QuotaLedger


def test_get_channel_overview_and_caching(tmp_mcp_home: Path, sample_client_secret: Path):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)
    db = tmp_mcp_home / "state.sqlite"
    analytics_svc = MagicMock()
    analytics_svc.reports().query().execute.side_effect = [
        # 1) totals
        {
            "columnHeaders": [
                {"name": "views"},
                {"name": "estimatedMinutesWatched"},
                {"name": "averageViewDuration"},
                {"name": "averageViewPercentage"},
                {"name": "subscribersGained"},
                {"name": "subscribersLost"},
            ],
            "rows": [[12000, 45000, 225, 48.5, 320, 15]],
        },
        # 2) top videos
        {
            "columnHeaders": [{"name": "video"}, {"name": "views"}, {"name": "estimatedMinutesWatched"}],
            "rows": [["dQw4w9WgXcQ", 8000, 30000]],
        },
        # 3) traffic sources
        {
            "columnHeaders": [{"name": "insightTrafficSourceType"}, {"name": "views"}],
            "rows": [["YT_SEARCH", 7000], ["SUGGESTED", 3500]],
        },
    ]

    client = YouTubeAnalyticsClient(
        service=analytics_svc,
        profile=profile,
        ledger=QuotaLedger(db),
        cache=ResponseCache(db),
    )
    res = client.get_channel_overview(days=28)
    assert res["summary"]["views"] == 12000
    assert res["top_videos"][0]["video"] == "dQw4w9WgXcQ"
    assert res["traffic_sources"][0]["insightTrafficSourceType"] == "YT_SEARCH"
    assert "yt-studio-analytics" in res["impressions_and_ctr_note"]

    # Cached on second call
    res2 = client.get_channel_overview(days=28)
    assert res2["cached"] is True


def test_get_video_retention_computes_hook_cliffs_slide_and_correlates_transcript(
    tmp_mcp_home: Path, sample_client_secret: Path
):
    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)
    db = tmp_mcp_home / "state.sqlite"
    analytics_svc = MagicMock()

    # 10 points (10%..100%) on a 100s video, sharp cliff between 30% (30s) and 40% (40s)
    rows = [
        [0.01, 1.00, 1.1],
        [0.10, 0.88, 1.0],
        [0.20, 0.80, 1.0],
        [0.30, 0.78, 1.0],
        [0.40, 0.55, 0.8],  # -23% cliff at 30s!
        [0.50, 0.53, 0.8],
        [0.60, 0.51, 0.8],
        [0.70, 0.49, 0.8],
        [0.80, 0.47, 0.8],
        [0.90, 0.45, 0.8],
        [1.00, 0.43, 0.8],
    ]
    analytics_svc.reports().query().execute.return_value = {
        "columnHeaders": [
            {"name": "elapsedVideoTimeRatio"},
            {"name": "audienceWatchRatio"},
            {"name": "relativeRetentionPerformance"},
        ],
        "rows": rows,
    }

    cues = [
        {"start": 0.0, "duration": 10.0, "text": "Welcome back everyone"},
        {"start": 28.0, "duration": 6.0, "text": "Now let us read this boring sponsor table"},
    ]

    client = YouTubeAnalyticsClient(
        service=analytics_svc,
        profile=profile,
        ledger=QuotaLedger(db),
        cache=ResponseCache(db),
    )
    rep = client.get_video_retention(
        "dQw4w9WgXcQ",
        duration_seconds=100.0,
        transcript_cues=cues,
    )
    assert rep["hook_leak_pct"] == 22.0  # 100 - 78 at 30s (30% of 100s)
    assert len(rep["cliffs"]) >= 1
    assert rep["cliffs"][0]["lost_pct"] == 23.0
    assert rep["cliffs"][0]["at_seconds"] == 30.0
    assert "boring sponsor table" in rep["cliffs"][0]["said"]
    assert rep["avg_relative_performance"] == 0.88
    assert rep["relative_verdict"] == "below_average"


def test_get_video_retention_retries_transient_503(tmp_mcp_home: Path, sample_client_secret: Path):
    from unittest.mock import patch

    from googleapiclient.errors import HttpError

    pm = ProfileManager(tmp_mcp_home)
    profile = pm.add_profile("ch1", "Channel One", sample_client_secret)
    db = tmp_mcp_home / "state.sqlite"
    analytics_svc = MagicMock()

    err_503 = HttpError(MagicMock(status=503, reason="Unavailable"), b"{}")
    analytics_svc.reports().query().execute.side_effect = [
        err_503,
        {
            "columnHeaders": [
                {"name": "elapsedVideoTimeRatio"},
                {"name": "audienceWatchRatio"},
                {"name": "relativeRetentionPerformance"},
            ],
            "rows": [[0.1, 0.9, 1.2], [0.5, 0.8, 1.1]],
        },
    ]

    client = YouTubeAnalyticsClient(
        service=analytics_svc,
        profile=profile,
        ledger=QuotaLedger(db),
        cache=ResponseCache(db),
    )
    with patch("yt_mcp.clients.youtube_data.time.sleep"):
        rep = client.get_video_retention("dQw4w9WgXcQ")
    assert rep["avg_relative_performance"] == 1.15
    assert rep["relative_verdict"] == "above_average"
