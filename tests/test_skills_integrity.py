from __future__ import annotations

from pathlib import Path

import pytest

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "yt_mcp" / "skills"

STUDIO_SKILLS = [
    "yt-studio-upload",
    "yt-studio-analytics",
    "yt-studio-engage",
    "yt-studio-elements",
]


def _read_skill(name: str) -> str:
    path = SKILLS_DIR / name / "SKILL.md"
    assert path.exists(), f"Missing skill file: {path}"
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("skill_name", STUDIO_SKILLS)
def test_studio_skill_has_valid_frontmatter_and_security_guardrails(skill_name: str):
    text = _read_skill(skill_name)
    assert text.startswith("---\n")
    assert f"name: {skill_name}" in text
    assert "description:" in text

    lower = text.lower()
    # Must enforce domain allowlist, login safety, forbidden zones, and untrusted DOM warning
    assert "studio.youtube.com" in lower
    assert "accounts.google.com" in lower
    assert "permissions" in lower or "أذونات" in text
    assert "untrusted" in lower or "غير موثوق" in text
    assert "confirm" in lower or "موافقة" in text


def test_analytics_mastery_skill_covers_core_metrics_and_arabic_terms():
    text = _read_skill("yt-analytics-mastery")
    required_terms = [
        "Impressions",
        "CTR",
        "AVD",
        "AVP",
        "RPM",
        "CPM",
        "Browse",
        "Suggested",
        "Search",
        "Swiped Away",
        "Returning Viewers",
        "Test & Compare",
        "نسبة النقر",
        "مرات الظهور",
        "الاحتفاظ بالجمهور",
    ]
    for term in required_terms:
        assert term in text, f"Missing analytics term '{term}' in yt-analytics-mastery"
