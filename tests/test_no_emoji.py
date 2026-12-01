"""Kestrel's UI uses SVG icons, never emoji: emoji render differently on every system and clash with the line icons.
This scans every file that draws UI (the VS Code panel, the web app, the browser extension, the app's pages).

Run:  uv run pytest tests/test_no_emoji.py
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ["vscode/media", "vscode/extension.js", "vscode/lib.js", "web/components", "web/app", "web/lib", "extension/entrypoints",
      "extension/lib", "kestrel/ui.html", "kestrel/viewer.html"]
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⬀-⯿\U0001F000-\U0001F2FF⌀-⏿]️?")


def test_no_emoji_in_the_ui():
    files = subprocess.run(["git", "ls-files", *UI], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    found = []
    for f in files:
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        found += [f"{f}:{i}: {''.join(EMOJI.findall(line))}" for i, line in enumerate(text.splitlines(), 1) if EMOJI.search(line)]
    assert not found, "Use an SVG icon instead of emoji:\n" + "\n".join(found)
