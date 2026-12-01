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
    assert rows(panel) == ["/client All clients", "/client Acme", "/client Beta Co", "/client Acme Labs"]


def test_typing_narrows_the_list_and_enter_picks(panel):
    panel.fill("#in", "/client be")
    assert rows(panel) == ["/client Beta Co"]
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient") == [{"type": "setClient", "id": 2}]
    assert panel.inner_text("#client") == "💼 Beta Co" and panel.input_value("#in") == ""
    assert not sent(panel, "send"), "a /client command is never sent to Claude"


def test_arrows_choose_among_several_matches(panel):
    panel.fill("#in", "/client acme")
    assert rows(panel) == ["/client Acme", "/client Acme Labs"]
    panel.keyboard.press("ArrowDown")
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient")[-1]["id"] == 3


def test_all_clients_goes_back_to_working_across_them(panel):
    panel.evaluate("() => window.postMessage({ type: 'client', client: { id: 1, name: 'Acme' } }, '*')")
    panel.wait_for_function("document.getElementById('client').textContent.includes('Acme')")
    panel.fill("#in", "/client all")
    assert rows(panel) == ["/client All clients"]
    panel.keyboard.press("Enter")
    assert sent(panel, "setClient")[-1] == {"type": "setClient", "id": None}
    assert panel.inner_text("#client") == "💼 All clients"


def test_the_switch_shows_in_the_chat(panel):
    panel.evaluate("() => window.postMessage({ type: 'clientNote', text: 'Now working for Acme only' }, '*')")
    panel.wait_for_selector("[data-client-note]:has-text('Now working for Acme only')")


def test_no_clients_yet_says_where_to_add_them(panel):
    panel.evaluate("() => window.postMessage({ type: 'clients', clients: [] }, '*')")
    panel.fill("#in", "/client ")
    panel.wait_for_selector("#slashMenu:has-text('No clients yet')")
    panel.keyboard.press("Enter")
    assert not sent(panel, "setClient") and not sent(panel, "send")
