"""Judgment calls go to Claude Code in headless mode (`claude -p`), on Lakshya's own Claude login."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "prompts"


def available(cmd: str = "claude") -> bool:
    return shutil.which(cmd) is not None


def run(prompt: str, cmd: str = "claude", cwd: str | None = None, tools: str = "", timeout: int = 180) -> str:
    args = [cmd, "-p", "--output-format", "text"]
    if tools:
        args += ["--allowedTools", tools]
    r = subprocess.run(args, input=prompt, capture_output=True, text=True, cwd=cwd, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"claude -p failed: {r.stderr[-400:]}")
    return r.stdout.strip()


def _json(s: str) -> dict:
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0)) if m else {}


def triage(thread_text: str, their_new: str, cmd: str = "claude", headline: str = "") -> dict:
    """Classify what the prospect just said. Returns booleans + a one-line summary."""
    p = (PROMPTS / "triage.md").read_text().replace("{{THREAD}}", thread_text[-6000:]).replace("{{NEW}}", their_new[-2000:]).replace("{{HEADLINE}}", headline or "unknown")
    try:
        return _json(run(p, cmd, timeout=120))
    except Exception as e:
        return {"error": str(e)[:200]}
