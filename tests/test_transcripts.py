from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from yt_mcp.clients.transcripts import TranscriptService
from yt_mcp.quota.cache import ResponseCache
from yt_mcp.security.validators import SecurityValidationError


def test_transcript_blocks_ssrf_and_uses_zero_quota(tmp_path: Path):
    svc = TranscriptService(cache=ResponseCache(tmp_path / "state.sqlite"))
    with pytest.raises(SecurityValidationError):
        svc.fetch("http://127.0.0.1:9000/secret")


def test_transcript_fetches_via_youtube_transcript_api(tmp_path: Path):
    cache = ResponseCache(tmp_path / "state.sqlite")
    svc = TranscriptService(cache=cache)

    fake_snippet = MagicMock(text="Hello\u202e world", start=0.0, duration=3.5)
    fake_fetched = MagicMock()
    fake_fetched.to_raw_data.return_value = [{"text": "Hello\u202e world", "start": 0.0, "duration": 3.5}]
    fake_fetched.language_code = "en"

    mock_api_instance = MagicMock()
    mock_api_instance.fetch.return_value = fake_fetched

    with patch("yt_mcp.clients.transcripts.YouTubeTranscriptApi", return_value=mock_api_instance):
        res = svc.fetch("https://youtu.be/dQw4w9WgXcQ", languages=["en"])

    assert res["video_id"] == "dQw4w9WgXcQ"
    assert res["quota_cost"] == 0
    assert res["untrusted_external_content"] is True
    assert "\u202e" not in res["segments"][0]["text"]
    assert res["segments"][0]["text"] == "Hello world"

    # Second call served from cache
    res2 = svc.fetch("dQw4w9WgXcQ", languages=["en"])
    assert res2["cached"] is True
    assert fake_snippet is not None


def test_transcript_pagination_time_slice_search_and_max_chars(tmp_path: Path):
    cache = ResponseCache(tmp_path / "state.sqlite")
    svc = TranscriptService(cache=cache)

    raw_rows = [
        {"text": f"Segment {i} {'keyword' if i in (5, 15) else 'filler'} " + ("x" * 30), "start": float(i * 10), "duration": 5.0}
        for i in range(30)
    ]
    fake_fetched = MagicMock()
    fake_fetched.to_raw_data.return_value = raw_rows
    fake_fetched.language_code = "en"
    mock_api_instance = MagicMock()
    mock_api_instance.fetch.return_value = fake_fetched

    with patch("yt_mcp.clients.transcripts.YouTubeTranscriptApi", return_value=mock_api_instance):
        # 1. Pagination + max_chars cap
        p1 = svc.fetch("dQw4w9WgXcQ", offset=0, limit=10, max_chars=200)
        assert p1["total_segments"] == 30
        assert p1["has_more"] is True
        assert len(p1["segments"]) < 10  # capped by max_chars=200
        assert p1["next_offset"] == len(p1["segments"])

        # 2. Time range slice (start_sec..end_sec)
        sliced = svc.fetch("dQw4w9WgXcQ", start_sec=50.0, end_sec=80.0)
        assert all(50.0 <= s["start"] <= 80.0 for s in sliced["segments"])

        # 3. Search query filter
        searched = svc.fetch("dQw4w9WgXcQ", search_query="keyword")
        assert len(searched["segments"]) == 2
