from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_CHAPTER_LINE_RE = re.compile(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\s+(.+?)\s*$")
_WEAK_OPENERS_RE = re.compile(
    r"^(?:hey guys|welcome back|hello everyone|in this video|today we|مرحبا بكم|اهلا بكم)",
    re.IGNORECASE,
)


def get_skills_root() -> Path:
    """Locate the bundled skills directory inside yt_mcp package."""
    pkg_candidate = Path(__file__).resolve().parents[1] / "skills"
    if pkg_candidate.exists():
        return pkg_candidate
    raise FileNotFoundError("Could not locate 'skills' directory inside yt_mcp package.")


def validate_chapters_text(chapters_text: str) -> dict[str, Any]:
    """Validate YouTube chapter timestamps against YouTube's official rendering rules."""
    issues: list[str] = []
    chapters: list[dict[str, Any]] = []

    for line_no, raw in enumerate(chapters_text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        m = _CHAPTER_LINE_RE.match(stripped)
        if not m:
            issues.append(f"Line {line_no} does not match 'MM:SS Title' or 'HH:MM:SS Title': {stripped!r}")
            continue
        h = int(m.group(1) or 0)
        mins = int(m.group(2))
        secs = int(m.group(3))
        if mins >= 60 and m.group(1) is not None:
            issues.append(f"Line {line_no}: minutes >= 60 in HH:MM:SS format.")
        if secs >= 60:
            issues.append(f"Line {line_no}: seconds >= 60.")
        total_sec = h * 3600 + mins * 60 + secs
        title = m.group(4).strip()
        chapters.append({"seconds": total_sec, "timestamp": stripped.split()[0], "title": title})

    if not chapters:
        return {"valid": False, "chapter_count": 0, "issues": issues or ["No chapters parsed."], "chapters": []}

    if chapters[0]["seconds"] != 0:
        issues.append("First chapter must start at 00:00 (or 0:00:00).")
    if len(chapters) < 3:
        issues.append("YouTube requires at least 3 chapters to render chapter markers.")

    for i in range(1, len(chapters)):
        gap = chapters[i]["seconds"] - chapters[i - 1]["seconds"]
        if gap <= 0:
            issues.append(f"Chapter '{chapters[i]['title']}' is not strictly chronological.")
        elif gap < 10:
            issues.append(
                f"Gap before '{chapters[i]['title']}' is {gap}s (< 10s minimum required by YouTube)."
            )

    return {
        "valid": len(issues) == 0,
        "chapter_count": len(chapters),
        "issues": issues,
        "chapters": chapters,
    }


def score_hook_text(hook_text: str) -> dict[str, Any]:
    """Score a spoken/title hook (0-100) across clarity, brevity, tension, specificity, and filler avoidance."""
    cleaned = (hook_text or "").strip()
    if not cleaned:
        return {"score": 0, "verdict": "empty", "checks": {}, "suggestions": ["Provide a non-empty opening line."]}

    words = cleaned.split()
    word_count = len(words)
    has_number = bool(re.search(r"\d", cleaned))
    has_curiosity_or_contrast = bool(
        re.search(
            r"\b(?:why|how|never|stop|mistake|secret|actually|without|instead|only|before|until)\b|[؟?]|لماذا|كيف|خطأ|سر|بدون",
            cleaned,
            re.IGNORECASE,
        )
    )
    has_you_or_audience = bool(
        re.search(r"\b(?:you|your|creators?|developers?|students?)\b|أنت|قناتك|مشاهد", cleaned, re.IGNORECASE)
    )
    weak_opener = bool(_WEAK_OPENERS_RE.search(cleaned))
    concise = word_count <= 25

    checks = {
        "concise_under_25_words": concise,
        "has_specific_number": has_number,
        "has_curiosity_or_contrast": has_curiosity_or_contrast,
        "direct_audience_framing": has_you_or_audience,
        "avoids_weak_greeting_filler": not weak_opener,
    }
    score = 0
    score += 25 if concise else 10
    score += 20 if has_number else 0
    score += 25 if has_curiosity_or_contrast else 5
    score += 15 if has_you_or_audience else 0
    score += 15 if not weak_opener else 0

    suggestions = []
    if not concise:
        suggestions.append(f"Trim from {word_count} words to <= 25 words so it fits in the first 8 seconds.")
    if not has_number:
        suggestions.append("Add a concrete number, timeframe, or percentage for specificity.")
    if not has_curiosity_or_contrast:
        suggestions.append("Introduce a knowledge gap or contrast ('why', 'instead of', 'mistake').")
    if weak_opener:
        suggestions.append("Remove generic greeting ('Hey guys / Welcome back') and open directly with the tension.")

    verdict = "strong" if score >= 75 else "moderate" if score >= 50 else "weak"
    return {
        "score": score,
        "verdict": verdict,
        "word_count": word_count,
        "checks": checks,
        "suggestions": suggestions,
    }
