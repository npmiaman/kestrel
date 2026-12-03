"""Reddit lead lists: Aman's reddit-leads skill (from ~/.claude/skills/reddit-leads) and the reads it needs, inside Kestrel."""
from pathlib import Path


def skill_dir() -> Path:
    return Path(__file__).resolve().parent / "skill"
