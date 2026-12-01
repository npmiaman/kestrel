"""The Kestrel panel in VS Code: picking the client a chat works for with /client. Runs the real webview script (vscode/media) in a
browser with a stub for VS Code's messaging.

Run:  uv run pytest tests/test_vscode_client_slash.py
"""
from pathlib import Path

import pytest

from tests.ux_harness import browser  # noqa: F401  (fixture)

MEDIA = Path(__file__).resolve().parent.parent / "vscode" / "media"
CLIENTS = [{"id": 1, "name": "Acme"}, {"id": 2, "name": "Beta Co"}, {"id": 3, "name": "Acme Labs"}]


@pytest.fixture
def panel(browser, tmp_path):
    html = tmp_path / "panel.html"
    html.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{(MEDIA / 'main.css').as_uri()}">
<script>window.sent = []; window.acquireVsCodeApi = () => ({{ postMessage: m => window.sent.push(m), setState() {{}}, getState() {{}} }});</script></head>
<body><div id="app"></div><script src="{(MEDIA / 'tools.js').as_uri()}"></script><script src="{(MEDIA / 'compose.js').as_uri()}"></script>
<script src="{(MEDIA / 'main.js').as_uri()}"></script></body></html>""")
    page = browser.new_page(viewport={"width": 520, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(html.as_uri())
    page.evaluate("cs => window.postMessage({ type: 'clients', clients: cs }, '*')", CLIENTS)
    page.wait_for_selector("#client:not([hidden])")
    yield page
    assert not page.errors, page.errors
    page.close()


def sent(page, kind):
    return page.evaluate("k => window.sent.filter(m => m.type === k)", kind)


def rows(page):
    return page.locator("#slashMenu .pi .sn").all_inner_texts()


def test_slash_client_lists_every_client(panel):
    panel.fill("#in", "/cl")
    assert "/client" in rows(panel)
    panel.keyboard.press("Enter")  # picks /client: the box becomes "/client " and the menu lists the clients
    assert panel.input_value("#in") == "/client "
    assert rows(panel) == ["/client All clients", "/client Acme", "/client Beta Co", "/client Acme Labs", "+ New client"]


def test_typing_narrows_the_list_and_enter_picks(panel):
    panel.fill("#in", "/client be")
    assert rows(panel) == ["/client Beta Co", "+ New client"]
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient") == [{"type": "setClient", "id": 2}]
    assert panel.inner_text("#client").strip() == "Beta Co" and panel.locator("#client svg").count() == 1 and panel.input_value("#in") == ""
    assert not sent(panel, "send"), "a /client command is never sent to Claude"


def test_arrows_choose_among_several_matches(panel):
    panel.fill("#in", "/client acme")
    assert rows(panel) == ["/client Acme", "/client Acme Labs", "+ New client"]
    panel.keyboard.press("ArrowDown")
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient")[-1]["id"] == 3


def test_all_clients_goes_back_to_working_across_them(panel):
    panel.evaluate("() => window.postMessage({ type: 'client', client: { id: 1, name: 'Acme' } }, '*')")
    panel.wait_for_function("document.getElementById('client').textContent.includes('Acme')")
    panel.fill("#in", "/client all")
    assert rows(panel) == ["/client All clients", "+ New client"]
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient")[-1] == {"type": "setClient", "id": None}
    assert panel.inner_text("#client").strip() == "All clients"


def test_the_switch_shows_in_the_chat(panel):
    panel.evaluate("() => window.postMessage({ type: 'clientNote', text: 'Now working for Acme only' }, '*')")
    panel.wait_for_selector("[data-client-note]:has-text('Now working for Acme only')")


def test_no_clients_yet_offers_to_add_one(panel):
    panel.evaluate("() => window.postMessage({ type: 'clients', clients: [] }, '*')")
    panel.fill("#in", "/client ")
    panel.wait_for_selector("#slashMenu:has-text('no clients yet')")
    assert rows(panel) == ["+ New client"]
    panel.keyboard.press("Enter")  # "+ New client": asks for the name
    assert panel.input_value("#in") == "/client new "
    panel.wait_for_selector("#slashMenu:has-text(\"Type the client's name\")")
    panel.keyboard.press("Enter")  # no name yet: nothing happens
    assert not sent(panel, "createClient")
    panel.type("#in", "Acme Inc")
    assert rows(panel) == ["+ Create client “Acme Inc”"]
    panel.keyboard.press("Enter")
    assert sent(panel, "createClient") == [{"type": "createClient", "name": "Acme Inc"}]
    assert panel.input_value("#in") == "" and not sent(panel, "send")


def test_a_name_that_matches_no_client_can_be_created_from_the_list(panel):
    panel.fill("#in", "/client gamma")
    assert rows(panel) == ["+ Create client “gamma”"]
    panel.fill("#in", "/client ac")
    assert rows(panel)[-1] == "+ New client"  # something matches: no "create ac", but adding one is still there
    panel.keyboard.press("Escape")
    panel.fill("#in", "/client new Gamma Co")  # typed in one go, menu closed
    panel.evaluate("() => document.getElementById('slashMenu').hidden = true")
    panel.press("#in", "Enter")
    assert sent(panel, "createClient")[-1] == {"type": "createClient", "name": "Gamma Co"}


def test_a_refused_client_says_why(panel):
    panel.evaluate("() => window.postMessage({ type: 'clientError', text: 'Only owners and admins can add clients.' }, '*')")
    panel.wait_for_selector(".msg.err:has-text('Only owners and admins can add clients.')")


# ---- the live chip and drawer: what every session is doing, in the VS Code panel ----
def live(panel, working, events):
    panel.evaluate("([w, e]) => window.postMessage({ type: 'activity', working: w, events: e }, '*')", [working, events])


def test_the_live_chip_counts_whos_working_and_opens_the_drawer(panel):
    import time as _t
    now = _t.time()
    live(panel, [{"profile": "acme-1", "client": "Acme", "client_id": 1, "doing": "Messaging u/bob", "updated": now},
                 {"profile": "beta-1", "client": "Beta Co", "client_id": 2, "doing": "Browsing r/x", "updated": now}],
         [{"kind": "dm", "target": "alice", "status": "done", "profile": "acme-2", "client_id": 1, "subreddit": "saas", "updated": now - 120},
          {"kind": "comment", "target": "/r/x/comments/1/t", "title": "Need a CRM", "status": "claimed", "profile": "beta-1", "client_id": 2, "updated": now}])
    panel.wait_for_selector("#live:not([hidden])")
    assert panel.inner_text("#live").strip() == "2 working" and panel.locator("#live svg").count() == 1
    panel.click("#live")
    text = panel.inner_text("#livePanel")
    assert "acme-1 (Acme): Messaging u/bob" in text and "beta-1 (Beta Co): Browsing r/x" in text
    assert "acme-2 DMed u/alice · r/saas" in text and 'beta-1 is commenting on "Need a CRM"' in text
    # a chat for one client shows that client's work only
    panel.evaluate("() => window.postMessage({ type: 'client', client: { id: 1, name: 'Acme' } }, '*')")
    panel.wait_for_function("document.getElementById('live').textContent.includes('1 working')")
    text = panel.inner_text("#livePanel")
    assert "acme-1" in text and "beta-1" not in text
    panel.mouse.click(5, 400)  # clicking elsewhere closes it
    assert panel.locator("#livePanel").is_hidden()


def test_nobody_working_says_live_and_nothing_yet(panel):
    live(panel, [], [])
    panel.wait_for_selector("#live:not([hidden])")
    assert panel.inner_text("#live").strip() == "Live"
    panel.click("#live")
    assert "Nobody is working right now." in panel.inner_text("#livePanel") and "Nothing yet." in panel.inner_text("#livePanel")
