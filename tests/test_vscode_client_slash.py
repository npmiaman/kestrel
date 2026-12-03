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
    assert panel.inner_text("#live").strip() == "2 running" and panel.locator("#live svg").count() == 1
    panel.click("#live")
    text = panel.inner_text("#livePanel")
    assert "acme-1 (Acme): Messaging u/bob" in text and "beta-1 (Beta Co): Browsing r/x" in text
    assert "acme-2 DMed u/alice · r/saas" in text and 'beta-1 is commenting on "Need a CRM"' in text
    # a chat for one client shows that client's work only
    panel.evaluate("() => window.postMessage({ type: 'client', client: { id: 1, name: 'Acme' } }, '*')")
    panel.wait_for_function("document.getElementById('live').textContent.includes('1 running')")
    text = panel.inner_text("#livePanel")
    assert "acme-1" in text and "beta-1" not in text
    panel.mouse.click(5, 400)  # clicking elsewhere closes it
    assert panel.locator("#livePanel").is_hidden()


def test_nobody_working_says_live_and_nothing_yet(panel):
    live(panel, [], [])
    panel.wait_for_selector("#live:not([hidden])")
    assert panel.inner_text("#live").strip() == "Right now"
    panel.click("#live")
    assert "Nothing is running." in panel.inner_text("#livePanel") and "Nothing yet." in panel.inner_text("#livePanel")


# ---- Home (dashboard) <-> Agent (chat) ----
def dashboard_data():
    import time as _t
    now = _t.time()
    sess = lambda i, name, **kw: dict({"id": i, "name": name, "open_here": False, "in_use_by": None, "proxy": True, "proxy_name": f"US {i}", "doing": "",
                                       "today": {"dms": 0, "comments": 0, "posts": 0, "replies": 0}, "reddit": None}, **kw)
    return {"clients": [{"id": 1, "name": "Acme", "notes": "B2B SaaS retainer", "has_setup": True, "open": 1, "working": 1,
                         "today": {"dms": 3, "comments": 1, "posts": 0, "replies": 0},
                         "sessions": [sess(10, "Acme 1", open_here=True, doing="Messaging u/bob"), sess(11, "Acme 2", in_use_by="Priya")]},
                        {"id": 2, "name": "Beta Co", "notes": "", "has_setup": False, "open": 0, "working": 0,
                         "today": {"dms": 0, "comments": 0, "posts": 0, "replies": 0}, "sessions": [sess(20, "Beta 1")]}],
            "unfiled": [sess(30, "loose", proxy=False, proxy_name=None)],
            "today": {"dm": 3, "comment": 1, "post": 0, "reply": 0, "upvote": 4, "lead": 9},
            "limits": {"dm": {"used": 3, "cap": 40}, "comment": {"used": 1, "cap": None}, "post": {"used": 0, "cap": None}},
            "stuck": 0, "open_now": 1, "max_open": 2,
            "working": [{"profile": "Acme 1", "profile_id": 10, "client": "Acme", "client_id": 1, "doing": "Messaging u/bob", "updated": now}],
            "recent": [{"id": 1, "kind": "dm", "target": "alice", "status": "done", "profile": "Acme 1", "client_id": 1, "subreddit": "saas", "updated": now - 300}],
            "at": now}


def section(panel, sec):
    panel.click(f".dni[data-sec='{sec}']")  # Home is a dashboard with a sidebar of sections


def home(panel):
    panel.click("#view")
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", dashboard_data())
    section(panel, "clients")
    panel.wait_for_selector("[data-client-card='Acme']")


def test_the_button_swaps_between_home_and_agent(panel):
    assert panel.inner_text("#view").strip() == "Home" and panel.locator("#view svg").count() == 1
    assert panel.locator("#log").is_visible() and panel.locator("#dash").is_hidden()
    panel.click("#view")
    assert panel.inner_text("#view").strip() == "Agent" and panel.inner_text("#dtitle") == "Dashboard"
    assert panel.locator("#dash").is_visible() and panel.locator("#log").is_hidden() and panel.locator("footer").is_hidden()
    assert panel.locator("#hist").is_hidden() and sent(panel, "dashboard"), "it asks the extension for the dashboard"
    assert "Loading the dashboard" in panel.inner_text("#dash")
    panel.click("#view")
    assert panel.inner_text("#view").strip() == "Home" and panel.locator("#log").is_visible() and panel.locator("footer").is_visible()


def test_the_dashboard_shows_clients_sessions_today_and_whats_live(panel):
    home(panel)
    section(panel, "overview")
    text = panel.inner_text(".dmain")
    for want in ("1\nrunning", "1/2\nopen browsers", "3/40\nDMs today", "1 browser has no proxy.", "Right now", "Acme 1 DMed u/alice",
                 "2\nclients"):
        assert want.lower() in text.lower(), want  # section headings are upper-cased by CSS
    section(panel, "clients")
    text = panel.inner_text(".dmain")
    for want in ("B2B SaaS retainer", "2 browsers · 3 DMs today · 1 comment today", "Acme 1 Messaging u/bob", "No client"):
        assert want.lower() in text.lower(), want
    assert panel.inner_text("[data-client-card='Acme'] .dpill") == "Running"
    assert "Acme 2" not in text  # sessions show once a card is opened
    panel.click("[data-client-card='Acme'] [data-act='toggle']")
    text = panel.inner_text("[data-client-card='Acme']")
    assert "Acme 1 US 10\nMessaging u/bob" in text  # working beats "open": it says what it's doing
    assert "Acme 2 US 11\nPriya is using it" in text
    if (d := __import__("os").environ.get("KESTREL_UX_SHOTS")):
        panel.evaluate("() => document.body.style.cssText = 'background:#1e1e1e;color:#ccc;font-family:system-ui'")
        panel.screenshot(path=f"{d}/vscode-dashboard.png", full_page=True)


def test_a_client_that_isnt_ready_shows_whats_next(panel):
    home(panel)
    beta = panel.locator("[data-client-card='Beta Co']")
    assert beta.locator(".dpill").inner_text() == "No product"
    steps = beta.locator(".dstep").all_inner_texts()
    assert len(steps) == 3  # sessions, product, agent
    assert "1 browser" in steps[0] and "Add what they sell" in steps[1] and "Start" in steps[2]
    assert beta.locator(".dstep.next [data-act='setup']").count() == 1 and beta.locator("[data-act='run']").count() == 0
    beta.locator("[data-act='setup']").click()
    assert panel.input_value("#in") == "Here is what Beta Co sells (their website): " and not sent(panel, "send")


def test_add_sessions_from_a_proxy_list_goes_to_kestrel_not_the_chat(panel):
    home(panel)
    panel.click("[data-client-card='Beta Co'] [data-act='add']")
    assert panel.locator("#modal").is_visible() and panel.inner_text("#mtitle") == "Add proxies for Beta Co"
    assert panel.inner_text("#mdesc") == "Paste proxies, one per line. Each proxy gets its own browser."
    assert panel.input_value("#mname") == "Beta Co" and panel.is_disabled("#mgo")
    assert panel.locator("#mlabel").count() == 0 and "{n}" not in panel.inner_text("#modal")  # nothing technical on show
    panel.fill("#mproxies", "1.2.3.4:8080:u:p\n\n# provider\n5.6.7.8:8080:u:p")
    assert panel.inner_text("#mcount") == "2 proxies = 2 browsers" and panel.inner_text("#mgo") == "Add 2 proxies"
    assert panel.inner_text("#mprev") == "Named Beta Co 1, Beta Co 2"
    panel.click("#mgo")
    assert sent(panel, "bulkSessions") == [{"type": "bulkSessions", "cid": 2, "proxies": "1.2.3.4:8080:u:p\n\n# provider\n5.6.7.8:8080:u:p", "name": "Beta Co {n}", "proxy_name": ""}]
    assert not sent(panel, "send"), "proxy credentials never go to Claude"
    panel.evaluate("() => window.postMessage({ type: 'bulkResult', ok: false, error: 'Line 2 repeats line 1: each session needs its own proxy.' }, '*')")
    panel.wait_for_selector("#merr:has-text('Line 2 repeats line 1')")
    assert panel.locator("#modal").is_visible() and not panel.is_disabled("#mgo")  # fix the list and try again
    panel.click("#mgo")
    panel.evaluate("() => window.postMessage({ type: 'bulkResult', ok: true, created: 2 }, '*')")
    panel.wait_for_selector("#modal", state="hidden")
    assert "Added 2 browsers to Beta Co." in panel.inner_text("#dash")


def test_the_add_dialog_closes_with_escape_or_cancel(panel):
    home(panel)
    panel.click("[data-client-card='Acme'] [data-act='add']")
    panel.keyboard.press("Escape")
    assert panel.locator("#modal").is_hidden()
    panel.click("[data-client-card='Acme'] [data-act='add']")
    panel.click(".mfoot [data-m='close']")
    assert panel.locator("#modal").is_hidden()


def test_start_agent_switches_to_the_chat_for_that_client_with_the_request_typed(panel):
    home(panel)
    panel.click("[data-client-card='Acme'] [data-act='run']")
    assert panel.inner_text("#view").strip() == "Home" and panel.locator("#log").is_visible()
    assert sent(panel, "setClient")[-1] == {"type": "setClient", "id": 1}
    assert panel.input_value("#in") == "Start all of Acme's browsers and find people for them."
    assert not sent(panel, "send"), "typed for you, never sent behind your back"


def test_chat_and_new_client_go_to_the_agent(panel):
    home(panel)
    panel.click("[data-client-card='Beta Co'] [data-act='chat']")
    assert sent(panel, "setClient")[-1]["id"] == 2 and panel.input_value("#in") == ""
    home(panel)
    panel.click("#dash .dh [data-act='newClient']")
    assert panel.input_value("#in") == "/client new "


def test_slash_home_opens_the_dashboard(panel):
    panel.fill("#in", "/home")
    panel.keyboard.press("Enter")
    assert panel.locator("#dash").is_visible() and panel.inner_text("#view").strip() == "Agent"


def test_an_error_shows_in_place_of_the_dashboard(panel):
    panel.click("#view")
    panel.evaluate("() => window.postMessage({ type: 'dashboard', error: 'Sign in to Kestrel to see the dashboard.' }, '*')")
    panel.wait_for_selector("#dash:has-text('Sign in to Kestrel to see the dashboard.')")


def test_the_live_chip_stays_hidden_until_there_is_activity(panel):
    assert panel.locator("#live").is_hidden()


def test_a_client_with_no_sessions_has_one_clear_next_step(panel):
    panel.click("#view")
    d = dashboard_data()
    d["clients"] = [dict(d["clients"][1], name="Ishit", id=3, sessions=[])]
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", d)
    section(panel, "clients")
    card = panel.locator("[data-client-card='Ishit']")
    card.wait_for()
    assert card.locator(".dpill").inner_text() == "No proxies"
    assert card.locator("[data-act='add']").count() == 1 and card.locator("[data-act='run']").count() == 0
    card.locator("[data-act='add']").click()
    assert panel.inner_text("#mtitle") == "Add proxies for Ishit"


# ---- Claude's to-do list on Home: a to-do app ----
def todo_home(panel, todos):
    panel.click("#view")
    d = dashboard_data()
    d["todos"] = todos
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", d)
    section(panel, "todo")
    panel.wait_for_selector(".tl")


TODOS = [{"id": 1, "title": "Update each client's tracker", "how": "Open the sheet", "every": "daily", "state": "due", "client": None, "done_note": ""},
         {"id": 2, "title": "Send Monday updates", "how": "Email", "every": "weekly", "state": "done", "client": "Acme", "done_note": "Sent to Acme"},
         {"id": 3, "title": "Book calls with prospects", "how": "", "every": "", "state": "needs_how", "client": None, "done_note": ""}]


def test_today_comes_first_and_the_rest_folds_away(panel):
    todo_home(panel, TODOS)
    text = panel.inner_text(".tl")
    assert "1 of 2 done today" in text
    assert panel.locator(".ti").count() == 1 and panel.inner_text(".ti .tt") == "Update each client's tracker"  # only today's, open
    assert "Daily" in panel.inner_text(".ti .tm")
    groups = panel.locator(".tg").all_inner_texts()
    assert [g.replace("\n", " ") for g in groups] == ["Waiting for how-to 1", "Done 1"]
    assert "Claude does these" in panel.inner_text("#dash") and "Do today's list" in panel.inner_text("#dash")
    panel.click(".tg[data-g='waiting']")
    assert panel.is_disabled("[data-todo='3'] .tc") and "Needs how-to" in panel.inner_text("[data-todo='3']"), "nothing to do until someone says how"
    panel.click(".tg[data-g='done']")
    assert "done" in panel.get_attribute("[data-todo='2']", "class") and "Sent to Acme" in panel.inner_text("[data-todo='2']")


def test_ticking_and_adding_go_to_kestrel(panel):
    todo_home(panel, TODOS)
    panel.click("[data-todo='1'] .tc")
    assert sent(panel, "todo")[-1] == {"type": "todo", "op": "done", "id": 1}
    assert "2 of 2 done today" in panel.inner_text(".tl") and "All done for today" in panel.inner_text(".tl")
    panel.click(".tg[data-g='done']")
    panel.click("[data-todo='2'] .tc")
    assert sent(panel, "todo")[-1] == {"type": "todo", "op": "undo", "id": 2}
    panel.click(".tadd")
    panel.fill("#todoNew", "Send reminders before meetings")
    panel.press("#todoNew", "Enter")
    assert sent(panel, "todo")[-1] == {"type": "todo", "op": "add", "title": "Send reminders before meetings"}


def test_do_todays_list_asks_claude_in_the_chat(panel):
    todo_home(panel, TODOS)
    panel.click("[data-act='todoRun']")
    assert panel.locator("#log").is_visible() and panel.input_value("#in") == "Go through today's to-do list."
    assert not sent(panel, "send"), "typed for you, not sent"


def test_a_long_waiting_list_stays_one_line_until_opened(panel):
    many = [dict(TODOS[2], id=i, title=f"Item {i}") for i in range(1, 19)]
    todo_home(panel, many)
    assert panel.locator(".ti").count() == 0 and "Nothing due today" in panel.inner_text(".tl")
    assert panel.inner_text(".tg[data-g='waiting']").replace("\n", " ") == "Waiting for how-to 18"
    panel.click(".tg[data-g='waiting']")
    assert panel.locator(".ti").count() == 18
    panel.click(".tg[data-g='waiting']")
    assert panel.locator(".ti").count() == 0



# ---- Home as a dashboard: sidebar sections, documents in a folder per client ----
DOCS = [{"id": 2, "kind": "invoice", "number": "PGN-2026-002", "client": "Acme", "client_id": 1, "date": "2026-12-02", "amount": 56050, "currency": "INR", "status": "sent", "missing": []},
        {"id": 1, "kind": "agreement", "number": "AGR-2026-001", "client": "Acme Inc", "client_id": 1, "date": "2026-12-01", "amount": None, "currency": "INR", "status": "signed", "missing": []},
        {"id": 3, "kind": "invoice", "number": "PGN-2026-003", "client": "Northwind", "date": "2026-12-03", "amount": 100, "currency": "INR", "status": "draft", "missing": ["our GSTIN"]}]


def test_the_sidebar_switches_sections_and_overview_links_to_them(panel):
    panel.click("#view")
    d = dashboard_data()
    d["documents_total"] = 3
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", d)
    panel.wait_for_selector(".dni.on")
    assert [panel.locator(".dni").nth(i).get_attribute("title") for i in range(6)] == ["Overview", "Clients", "Documents", "LinkedIn", "Chats", "To-do"]
    assert panel.locator(".dni.on").get_attribute("title") == "Overview"
    panel.click(".otile[data-sec='documents']")
    assert panel.locator(".dni.on").get_attribute("title") == "Documents" and sent(panel, "documents")


def test_documents_are_folders_per_client_and_open_a_preview(panel):
    panel.click("#view")
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", dashboard_data())
    section(panel, "documents")
    panel.evaluate("items => window.postMessage({ type: 'documents', items }, '*')", DOCS)
    panel.wait_for_selector(".dfold:has-text('Not linked')")
    folders = panel.locator(".dfold")
    # a folder for every client, matched by id (the agreement says "Acme Inc" but it's Acme's); Northwind isn't a client
    assert [f.split("\n")[0] for f in folders.all_inner_texts()] == ["Acme", "Beta Co", "Not linked to a client"]
    assert "1 invoice · 1 agreement" in folders.nth(0).inner_text() and "Empty" in folders.nth(1).inner_text()
    folders.nth(0).click()
    assert "Documents\nAcme" in panel.inner_text(".dcrumb").replace("  ", "")
    assert panel.locator(".dmain .crow").count() == 2
    panel.click(".dtab[data-kind='agreement']")
    assert panel.locator(".dmain .crow").count() == 1 and "AGR-2026-001" in panel.inner_text(".dmain .crow")
    panel.click(".dmain .crow")
    assert sent(panel, "openDocument") == [{"type": "openDocument", "id": 1}]
    panel.click("[data-act='docFolder'][data-folder='']")
    assert panel.locator(".dfold").count() == 3


# ---- the LinkedIn agent on Home ----
def linkedin_data(**kw):
    import time as _t
    now = _t.time()
    li = {"running": True, "dry_run": True, "accounts": ["Lakshya", "Thea"], "targets": 120, "last_cycle": "2026-12-03T14:05:00+05:30",
          "per_account": {"Lakshya": {"login": True, "fu_queue": 3}, "Thea": {"login": False}}, "doing": "Checking Thea's inbox",
          "other_agent_last_seen": {"Lakshya": now - 3600, "Thea": 0}, "quiet_hours": 48,
          "wins": [{"name": "Neha Shah", "brand": "Naya N Coco", "account": "Lakshya", "email": "neha@nayancoco.com", "urn": "u3", "said": "lets start", "at": now}],
          "flags": [{"at": now - 60, "account": "Thea", "kind": "flag", "name": "Asha M", "text": "what does it cost?", "reason": "pricing"}],
          "compare": {"both": 4, "his_only": 1, "ours_only": 2}, "sent": {},
          "recent": [{"at": now - 30, "account": "Thea", "kind": "dry_FU2", "name": "Ravi K"}]}
    li.update(kw)
    return li


def show_linkedin(panel, li):
    panel.click("#view")
    d = dashboard_data()
    d["linkedin"] = li
    panel.evaluate("d => window.postMessage({ type: 'dashboard', data: d }, '*')", d)
    panel.wait_for_selector(".dni.on")
    panel.click(".dni[data-sec='linkedin']")


def test_linkedin_section_shows_wins_flags_and_the_other_agent(panel):
    show_linkedin(panel, linkedin_data())
    text = panel.inner_text(".dmain")
    assert "dry run" in text and "Lakshya signed in" in text.replace("\n", " ") and "Thea not signed in" in text.replace("\n", " ")
    assert "Lakshya's own agent is still sending" in text and "4 the same · 1 only his · 2 only Kestrel's" in text
    assert "Neha Shah" in text and "Asha M" in text and "what does it cost?" in text and "Follow-up 2 (would send)" in text
    panel.click("[data-act='liAsk'][data-q*='Neha Shah']")
    assert "Neha Shah (Naya N Coco) said yes on LinkedIn" in panel.input_value("#in") and "Ask me the price" in panel.input_value("#in")
    assert not sent(panel, "send"), "typed for you, not sent"


def test_linkedin_buttons_go_to_the_extension(panel):
    show_linkedin(panel, linkedin_data())
    panel.click("[data-act='li'][data-op='live']")
    panel.click("[data-act='li'][data-op='win_done']")
    assert [(m["op"], m["urn"]) for m in sent(panel, "linkedin")] == [("live", ""), ("win_done", "u3")]


def test_linkedin_section_when_not_set_up(panel):
    show_linkedin(panel, None)
    assert "Not set up yet" in panel.inner_text(".dmain")


def test_demo_lists_wait_for_a_look_and_approve(panel):
    li = linkedin_data(lists={"waiting": [{"name": "Mayank Jain", "brand": "Gud Gum"}], "review": [
        {"file": "Oh G Snack Demo List.xlsx", "path": "/tmp/Oh G Snack Demo List.xlsx", "at": 1, "verdict": "kept 9 of 40"}], "approved": []})
    show_linkedin(panel, li)
    text = panel.inner_text(".dmain")
    assert "1 being made: Gud Gum" in text and "Oh G Snack Demo List" in text and "kept 9 of 40" in text
    panel.click("[data-act='li'][data-op='approve_list']")
    panel.click("[data-act='li'][data-op='open_list']")
    assert [(m["op"], m["file"]) for m in sent(panel, "linkedin")] == [("approve_list", "Oh G Snack Demo List.xlsx"), ("open_list", "/tmp/Oh G Snack Demo List.xlsx")]
