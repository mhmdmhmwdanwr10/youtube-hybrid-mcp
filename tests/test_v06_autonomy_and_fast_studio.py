from __future__ import annotations

import asyncio
import json
from pathlib import Path

from yt_mcp.cli.main import build_studio_chrome_command
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import Settings
from yt_mcp.server.app import create_mcp_server
from yt_mcp.studio_bridge.fallback_advisor import FAST_STUDIO_ANALYTICS_JS, advise_studio_handoff

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = PROJECT_ROOT / "src" / "yt_mcp" / "skills"


def test_mcp_does_not_hardcode_strategic_decision_engine(tmp_mcp_home: Path, sample_client_secret: Path):
    """Strategic analysis belongs to the LLM + Skills reasoning, NOT hardcoded Python if/elif rules."""
    assert not (PROJECT_ROOT / "src" / "yt_mcp" / "studio_bridge" / "decision_engine.py").exists()

    pm = ProfileManager(tmp_mcp_home)
    pm.add_profile("ch1", "Channel 1", sample_client_secret)
    ro_mcp = create_mcp_server(Settings.from_env(), read_only=True)
    ro_tools = {t.name for t in asyncio.run(ro_mcp.list_tools())}
    assert "diagnose_video_growth" not in ro_tools
    assert "get_latest_studio_snapshot" in ro_tools
    assert "studio_fetch_analytics" in ro_tools
    assert len(ro_tools) == 20

    rw_mcp = create_mcp_server(Settings.from_env(), read_only=False)
    rw_tools = {t.name for t in asyncio.run(rw_mcp.list_tools())}
    assert "diagnose_video_growth" not in rw_tools
    assert "get_latest_studio_snapshot" in rw_tools
    assert "studio_interact" in rw_tools
    assert len(rw_tools) == 38


def test_fast_studio_deep_urls_and_single_pass_dom_extractor():
    plan = advise_studio_handoff(
        "ctr_impressions",
        channel_id="UC75MzTPETxp3_6wB35FBOQQ",
        channel_name="MedVenTure",
    )
    assert "UC75MzTPETxp3_6wB35FBOQQ" in plan.studio_url
    assert "tab-reach_viewers" in plan.studio_url
    assert plan.fast_dom_extractor_js
    assert "Impressions" in FAST_STUDIO_ANALYTICS_JS or "impressions" in FAST_STUDIO_ANALYTICS_JS.lower()

    vid_plan = advise_studio_handoff(
        "ctr_impressions",
        video_id="lwNIKwYwpeM",
        channel_id="UC75MzTPETxp3_6wB35FBOQQ",
    )
    assert "/video/lwNIKwYwpeM/analytics/tab-reach_viewers" in vid_plan.studio_url


def test_studio_chrome_launcher_command_uses_isolated_profile_and_port(tmp_mcp_home: Path):
    cmd = build_studio_chrome_command(port=9222, settings=Settings.from_env())
    joined = " ".join(cmd)
    assert "--remote-debugging-port=9222" in joined
    assert "--user-data-dir=" in joined
    assert "chrome-profile" in joined
    assert "https://studio.youtube.com" in cmd[-1]


def test_skills_keep_reasoning_with_ai_and_user_informed():
    studio_analytics = (SKILLS_DIR / "yt-studio-analytics" / "SKILL.md").read_text(encoding="utf-8")
    assert "tab-reach_viewers" in studio_analytics
    assert "Single-Pass" in studio_analytics or "single-pass" in studio_analytics.lower()

    mastery = (SKILLS_DIR / "yt-analytics-mastery" / "SKILL.md").read_text(encoding="utf-8")
    assert "diagnose_video_growth" not in mastery
    assert "Step-by-Step" in mastery or "خطوة بخطوة" in mastery

    audit = (SKILLS_DIR / "yt-audit" / "SKILL.md").read_text(encoding="utf-8")
    assert "~/.claude/youtube/voice.md" not in audit
    assert "diagnose_video_growth" not in audit


def test_chrome_extension_analytics_plan_exists_and_covers_architecture():
    plan_file = PROJECT_ROOT / "docs" / "CHROME_EXTENSION_ANALYTICS_PLAN.md"
    assert plan_file.exists()
    text = plan_file.read_text(encoding="utf-8")
    assert "Manifest V3" in text
    assert "studio.youtube.com" in text
    assert "sidePanel" in text or "Side Panel" in text
    assert "streamable-http" in text
    assert json.dumps("ok")
