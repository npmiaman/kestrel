"""Logos and icons on someone else's laptop: every image is really in git (a local-only file works here and nowhere else), nothing is
loaded from the internet, tab icons are there, and the VS Code panel is readable in light and dark themes.

Run:  uv run pytest tests/test_icons_everywhere.py
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.ux_harness import browser  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "vscode" / "media"
tracked = set(subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n"))


def test_every_image_the_panel_uses_is_in_git():
    pkg = json.loads((ROOT / "vscode/package.json").read_text())
    want = {"vscode/" + p for p in re.findall(r'media/[\w-]+\.(?:svg|png)', json.dumps(pkg))}
    want |= {f"vscode/media/{f}" for f in re.findall(r"url\('([\w-]+\.woff2)'\)", (MEDIA / "main.css").read_text())}
    states = re.search(r"fromEntries\(\[([^\]]+)\]", (MEDIA / "main.js").read_text()).group(1)
    want |= {f"vscode/media/mascot-{s}.svg" for s in re.findall(r"'(\w+)'", states)}
    want |= {f"vscode/media/{f}" for f in re.findall(r"'([\w-]+\.svg)'", (ROOT / "vscode/extension.js").read_text())}
    assert len(want) >= 14 and want <= tracked, f"only on this computer: {sorted(want - tracked)}"
    for f in [f"extension/public/icon/{n}.png" for n in (16, 32, 48, 96, 128)] + ["packaging/icons/kestrel.icns", "packaging/icons/kestrel.ico"]:
        assert f in tracked, f


def test_no_font_or_image_comes_from_the_internet():
    for f in ["kestrel/ui.html", "kestrel/viewer.html", "vscode/media/main.css", "vscode/media/main.js", "web/app/globals.css", "web/app/layout.tsx"]:
        found = re.findall(r"https?://[^\s\"')]+\.(?:png|svg|woff2?|ico|jpg|css)|fonts\.g\w+\.com", (ROOT / f).read_text())
        assert not found, (f, found)


def test_every_app_page_has_its_tab_icon():
    for f in ["kestrel/ui.html", "kestrel/viewer.html"]:
        assert '<link rel="icon" href="data:image/svg+xml' in (ROOT / f).read_text(), f
    assert "icons: { icon: ICON }" in (ROOT / "web/app/layout.tsx").read_text()


THEMES = {"vscode-dark": ("#1e1e1e", "#cccccc"), "vscode-light": ("#ffffff", "#3b3b3b"),
          "vscode-high-contrast": ("#000000", "#ffffff"), "vscode-high-contrast-light": ("#ffffff", "#292929")}
# Contrast of an element's own colour (or fill) against the nearest painted background, WCAG formula.
CONTRAST = """(sel) => { const el = document.querySelector(sel); if (!el) return null;
  const cv = document.createElement('canvas'); cv.width = cv.height = 1; const cx = cv.getContext('2d', { willReadFrequently: true });
  const rgb = c => { cx.clearRect(0,0,1,1); cx.fillStyle = c; cx.fillRect(0,0,1,1); return [...cx.getImageData(0,0,1,1).data]; };
  let bg = null; for (let n = el; n && !bg; n = n.parentElement) { const c = rgb(getComputedStyle(n).backgroundColor); if (c[3] > 200) bg = c; }
  const lum = c => { const f = c.slice(0,3).map(v => { v /= 255; return v <= .03928 ? v/12.92 : ((v+.055)/1.055)**2.4; }); return .2126*f[0]+.7152*f[1]+.0722*f[2]; };
  const a = lum(rgb(getComputedStyle(el).color)), b = lum(bg || [255,255,255]); return (Math.max(a,b)+.05)/(Math.min(a,b)+.05); }"""


@pytest.mark.parametrize("theme", THEMES)
def test_the_panel_is_readable_in_every_theme(browser, tmp_path, theme):
    from tests.test_vscode_client_slash import TODOS, dashboard_data
    bg, fg = THEMES[theme]
    html = tmp_path / "p.html"
    html.write_text(f"""<!doctype html><html style="--vscode-sideBar-background:{bg};--vscode-editor-background:{bg};--vscode-foreground:{fg};--vscode-panel-border:#88888855;--vscode-font-size:13px;--vscode-input-background:{bg};--vscode-input-foreground:{fg}">
<head><meta charset="utf-8"><link rel="stylesheet" href="{(MEDIA / 'main.css').as_uri()}"><script>window.acquireVsCodeApi = () => ({{ postMessage() {{}}, setState() {{}}, getState() {{}} }});</script></head>
<body class="{theme}"><div id="app"></div><script src="{(MEDIA / 'tools.js').as_uri()}"></script><script src="{(MEDIA / 'compose.js').as_uri()}"></script><script src="{(MEDIA / 'main.js').as_uri()}"></script></body></html>""")
    page = browser.new_page(viewport={"width": 560, "height": 900})
    page.goto(html.as_uri())
    page.wait_for_function("[...document.images].length && [...document.images].every(i => i.complete && i.naturalWidth > 0)")  # the mascot loads
    for sel in (".hero", "#view", "#go"):
        assert page.evaluate(CONTRAST, sel) >= 4.5, (theme, sel)
    page.click("#view")
    d = dashboard_data()
    d["todos"] = TODOS
    page.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", d)
    page.wait_for_selector(".dni.on")
    for sel in (".dsc.hot b", ".drow.now svg", ".dni.on span", ".otile b"):  # Overview, and the sidebar
        assert page.evaluate(CONTRAST, sel) >= 4.5, (theme, sel)
    page.click(".dni[data-sec='clients']")
    for sel in (".dpill.live", ".db.pri", ".dstep.next .dnum"):
        assert page.evaluate(CONTRAST, sel) >= 4.5, (theme, sel)
    page.click(".dni[data-sec='todo']")
    page.wait_for_selector(".tl")
    page.click(".tg[data-g='done']")
    assert page.evaluate(CONTRAST, ".ti.done .tc") >= 4.5, theme
    k = page.evaluate("() => { const r = document.querySelector('#view svg').getBoundingClientRect(); return [r.width, r.height]; }")
    assert k == [16, 16]  # 16 units on 16 pixels: sharp on ordinary screens too
    import os
    if (out := os.environ.get("KESTREL_UX_SHOTS")):
        page.screenshot(path=f"{out}/theme-{theme}.png")
    page.close()
