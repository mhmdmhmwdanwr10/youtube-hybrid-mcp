from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path


def test_built_wheel_contains_bundled_skills_and_templates(tmp_path: Path):
    """Build a real wheel using pip and verify skills/ playbooks are bundled inside it."""
    project_root = Path(__file__).resolve().parents[1]
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()

    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "-w",
            str(wheel_dir),
            str(project_root),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"pip wheel failed: {res.stderr}"
    wheels = list(wheel_dir.glob("*.whl"))
    assert len(wheels) == 1

    with zipfile.ZipFile(wheels[0]) as zf:
        names = set(zf.namelist())

    assert "yt_mcp/skills/yt-studio-upload/SKILL.md" in names
    assert "yt_mcp/skills/yt-analytics-mastery/SKILL.md" in names
    assert "yt_mcp/skills/yt-script/SKILL.md" in names
    assert "yt_mcp/skills/yt-script/hooks.json" in names
    assert "yt_mcp/skills/templates/voice.md" in names
