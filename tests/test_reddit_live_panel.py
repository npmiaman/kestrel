"""The live team panel and the "already handled" badges on Reddit pages, in a real browser: the extension's activity code (bundled
from extension/lib/page/activity.ts) on a page with Reddit's post and comment elements, fed the way the Kestrel session feeds it.

Run:  uv run pytest tests/test_reddit_live_panel.py   (needs node; builds the bundle with esbuild)
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from tests.ux_harness import browser  # noqa: F401  (fixture)

EXT = Path(__file__).resolve().parent.parent / "extension"
PAGE = """<!doctype html><meta charset="utf-8"><body style="font-family:system-ui;background:#fff">
<shreddit-post permalink="/r/saas/comments/abc/need_a_crm/" author="Alice"><a slot="title" href="#">Need a CRM for my agency</a></shreddit-post>
<shreddit-post permalink="/r/saas/comments/def/other/" author="dave"><a slot="title" href="#">Something else</a></shreddit-post>
<shreddit-comment author="Bob" permalink="/r/saas/comments/abc/need_a_crm/c1/"><div slot="comment">I'd pay for that</div></shreddit-comment>
<shreddit-comment author="carol" permalink="/r/saas/comments/abc/need_a_crm/c2/"><div slot="comment">same</div></shreddit-comment>
</body>"""


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    if not shutil.which("npx") or not (EXT / "node_modules").exists():
        pytest.skip("needs node and the extension's node_modules")
    out = tmp_path_factory.mktemp("live") / "activity.js"
    subprocess.run(["npx", "esbuild", "lib/page/activity.ts", "--bundle", "--format=iife", "--global-name=KA", f"--outfile={out}"],
                   cwd=EXT, check=True, capture_output=True)
    return out.read_text()


@pytest.fixture
def page(browser, bundle, tmp_path):
    html = tmp_path / "reddit.html"
    html.write_text(PAGE)
    p = browser.new_page(viewport={"width": 1100, "height": 760})
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    p.goto(html.as_uri())
    p.add_script_tag(content=bundle + "\nwindow.panel = new KA.ActivityPanel(); KA.startActivity(window.panel);")
    yield p
    assert not p.errors, p.errors
    p.close()


def post(page, data):
    page.evaluate("d => window.postMessage({ __kestrelActivity: d }, '*')", data)


NOW = time.time()
DATA = {"me": 10, "doing": "Browsing <b>r/saas</b> <img src=x onerror=alert(1)>",
        "working": [{"profile_id": 10, "profile": "acme-1", "client": "Acme", "doing": "Browsing r/saas", "updated": NOW},
                    {"profile_id": 11, "profile": "acme-2", "client": "Acme", "doing": "Messaging u/eve", "updated": NOW}],
        "events": [{"id": 1, "kind": "comment", "target": "/r/saas/comments/abc/need_a_crm", "title": "Need a CRM for my agency", "subreddit": "saas",
                    "status": "done", "profile": "acme-2", "at": NOW - 3600, "updated": NOW - 3600},
                   {"id": 2, "kind": "dm", "target": "bob", "subreddit": "saas", "status": "claimed", "profile": "beta-1", "at": NOW - 30, "updated": NOW - 30},
                   {"id": 3, "kind": "dm", "target": "carol", "status": "failed", "profile": "beta-1", "at": NOW, "updated": NOW}],
        "at": NOW}


def ui(page, sel):
    """Text inside the panel. Its shadow root is closed on purpose (Reddit's own scripts can't read the team's activity), so the test
    reads it through the panel object, as only Kestrel's own code can."""
    return page.evaluate("s => { const e = window.panel.root.querySelector(s); return e && !e.hidden ? e.textContent : null }", sel)


def test_the_pill_says_how_many_are_working_and_opens_the_panel(page):
    page.wait_for_selector("kestrel-activity", state="attached")
    assert ui(page, ".pill") == "Team live"  # nothing yet
    post(page, DATA)
    page.wait_for_function("window.panel.root.querySelector('.pill').textContent === 'Team live · 2 working'")
    assert ui(page, ".card") is None  # closed until clicked
    page.evaluate("() => window.panel.root.querySelector('.pill').click()")
    text = ui(page, ".card")
    assert "This session: Browsing <b>r/saas</b> <img src=x onerror=alert(1)>" in text  # shown as text, never run as HTML
    assert page.evaluate("() => window.panel.root.querySelectorAll('img').length") == 0
    assert "acme-2 (Acme): Messaging u/eve" in text
    assert "Already handled on this page" in text and 'acme-2 commented on "Need a CRM for my agency"' in text
    assert "beta-1 is DMing u/bob" in text  # in progress counts: don't start it too
    if (d := os.environ.get("KESTREL_UX_SHOTS")):
        page.screenshot(path=os.path.join(d, "reddit-live-panel.png"))


def test_badges_mark_what_the_team_already_handled_and_nothing_else(page):
    post(page, DATA)
    page.wait_for_function("document.querySelectorAll('kestrel-mark').length === 2")
    marks = page.evaluate("""() => [...document.querySelectorAll('kestrel-mark')].map(m => [m.closest('shreddit-post, shreddit-comment').getAttribute('author'), m.dataset.kind])""")
    assert sorted(marks) == [["Alice", "comment"], ["Bob", "dm"]]  # carol's DM failed: she's still free; dave was never touched
    post(page, DATA)  # the same data again adds nothing
    page.wait_for_timeout(900)
    assert page.evaluate("document.querySelectorAll('kestrel-mark').length") == 2


def test_posts_reddit_loads_later_get_their_badge_too(page):
    post(page, DATA)
    page.wait_for_function("document.querySelectorAll('kestrel-mark').length === 2")
    page.evaluate("""() => { const p = document.createElement('shreddit-post'); p.setAttribute('permalink', '/r/x/comments/zzz/new/'); p.setAttribute('author', 'BOB');
                            p.innerHTML = '<a slot="title" href="#">Loaded later</a>'; document.body.append(p); }""")
    page.wait_for_function("document.querySelectorAll('kestrel-mark').length === 3")


def test_a_page_cant_feed_it_garbage(page):
    page.evaluate("() => window.postMessage({ __kestrelActivity: { working: 'nope', events: 5 } }, '*')")
    page.wait_for_timeout(300)
    assert ui(page, ".pill") == "Team live"  # still waiting for real data; nothing broke
