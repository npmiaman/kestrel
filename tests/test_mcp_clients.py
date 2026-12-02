"""Claude and the agency's clients: it can list them, work for one client on that client's sessions only, or go across all of them.
`kestrel mcp --client ID` locks a chat to one client.

Run:  uv run pytest tests/test_mcp_clients.py
"""
import asyncio
import json

import httpx
import pytest

from kestrel.mcp import Backend, build_server

CLIENTS = [{"id": 1, "name": "Acme", "notes": "B2B SaaS", "setup_version": 2}, {"id": 2, "name": "Beta Co", "notes": "", "setup_version": 0}]
PROFILES = [
    {"id": 10, "name": "acme-1", "os": "mac", "running": False, "client_id": 1, "proxy_host": "1.2.3.4:8080", "proxy": {"password": "secret"}},
    {"id": 11, "name": "acme-2", "os": "mac", "running": False, "client_id": 1, "proxy_host": "1.2.3.5:8080"},
    {"id": 20, "name": "beta-1", "os": "mac", "running": False, "client_id": 2, "proxy_host": "5.6.7.8:9000"},
    {"id": 30, "name": "loose", "os": "mac", "running": False, "client_id": None, "proxy_host": ""},
]


def backend(tmp_path, client=None, seen=None):
    def h(r: httpx.Request):
        if seen is not None:
            seen.append((r.method, r.url.path, json.loads(r.content) if r.content else None))
        if r.url.path == "/v1/clients":
            return httpx.Response(200, json=CLIENTS)
        if r.url.path == "/v1/profiles" and r.method == "GET":
            return httpx.Response(200, json=PROFILES)
        if r.url.path == "/v1/profiles" and r.method == "POST":
            return httpx.Response(200, json={"id": 99, **json.loads(r.content)})
        return httpx.Response(200, json={"ok": True})
    return Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=client)


def call(srv, name, args):
    return asyncio.run(srv.call_tool(name, args))


def test_clients_lists_each_client_with_its_sessions_and_the_loose_ones(tmp_path):
    out = backend(tmp_path).clients()
    assert [c["name"] for c in out] == ["Acme", "Beta Co", "(no client)"]
    acme = out[0]
    assert acme["notes"] == "B2B SaaS" and acme["has_shared_setup"] is True
    assert [s["id"] for s in acme["sessions"]] == [10, 11] and acme["sessions"][0]["proxy_host"] == "1.2.3.4:8080"
    assert "secret" not in json.dumps(out)  # proxy credentials never reach Claude
    assert [s["id"] for s in out[2]["sessions"]] == [30]


def test_profiles_say_whose_they_are(tmp_path):
    rows = {p["id"]: p["client"] for p in backend(tmp_path).profiles()}
    assert rows == {10: "Acme", 11: "Acme", 20: "Beta Co", 30: None}


def test_a_client_is_found_by_name_or_id(tmp_path):
    b = backend(tmp_path)
    assert b.resolve_client("acme")["id"] == 1 and b.resolve_client("Beta")["id"] == 2 and b.resolve_client(2)["name"] == "Beta Co"
    with pytest.raises(RuntimeError, match="No client matches 'Gamma'. Clients: Acme, Beta Co"):
        b.resolve_client("Gamma")


def test_a_client_scoped_server_sees_only_that_client(tmp_path):
    b = backend(tmp_path, client=1)
    assert [c["name"] for c in b.clients()] == ["Acme"]  # no other clients, no loose sessions
    assert [p["id"] for p in b.profiles()] == [10, 11]
    assert [p["id"] for p in b.fleet()] == []  # nothing live, and the fleet only ever counts this client's sessions


def test_a_client_scoped_server_refuses_other_clients_sessions(tmp_path):
    srv = build_server(backend(tmp_path, client=1))
    with pytest.raises(Exception, match=r"Profile 20 \(beta-1\) belongs to Beta Co, not Acme"):
        call(srv, "agent_status", {"id": 20})
    with pytest.raises(Exception, match=r"Profile 30 \(loose\) belongs to no client, not Acme"):
        call(srv, "profiles_start", {"ids": [10, 30]})
    with pytest.raises(Exception, match="belongs to Beta Co"):
        call(srv, "fleet_dispatch", {"tasks": [{"id": 20, "kind": "scan", "args": {}}]})
    with pytest.raises(Exception, match="belongs to Beta Co"):
        call(srv, "proxy_check", {"id": 20})


def test_an_unscoped_server_works_across_clients(tmp_path):
    srv = build_server(backend(tmp_path))
    out = call(srv, "proxy_check", {"id": 20})  # any client's session is fine without --client
    assert "beta-1" in json.dumps(out, default=str)


def test_new_sessions_go_to_the_named_client_and_need_a_proxy(tmp_path):
    seen = []
    b = backend(tmp_path, seen=seen)
    with pytest.raises(RuntimeError, match="needs its own proxy"):
        b.profile_create("acme-3", client="Acme")
    b.profile_create("acme-3", proxy="http://u:p@9.9.9.9:80", client="acme")
    b.profile_create("plain")  # without a client, as before
    posts = [body for m, path, body in seen if m == "POST"]
    assert [p["client_id"] for p in posts] == [1, None]


def test_a_scoped_server_puts_new_sessions_under_its_client(tmp_path):
    seen = []
    b = backend(tmp_path, client=2, seen=seen)
    b.profile_create("beta-2", proxy="http://9.9.9.9:80")
    assert [body["client_id"] for m, _, body in seen if m == "POST"] == [2]
    with pytest.raises(RuntimeError, match="works only for one client"):
        b.profile_create("x", proxy="http://9.9.9.9:80", client="Acme")


def test_the_standalone_tools_cant_send_live_in_a_client_chat(monkeypatch):
    from kestrel import mcp_server
    monkeypatch.setattr(mcp_server, "CLIENT_SCOPED", True)
    out = mcp_server.send_reddit_dm("someone", "hi", dry_run=False)
    assert out["ok"] is False and "works for one client" in out["error"]
    out = mcp_server.post_reddit_comment("https://www.reddit.com/r/x/comments/abc/t/", "hi", dry_run=False)
    assert out["ok"] is False and "works for one client" in out["error"]


def test_claude_is_told_how_clients_work():
    from kestrel.mcp import INSTRUCTIONS
    from kestrel.playbooks import get
    assert "CLIENTS:" in INSTRUCTIONS and "never use one client's" in INSTRUCTIONS
    assert get("work_for_a_client")["steps"][0]["tool"] == "clients"
    assert get("work_across_all_clients")["steps"][0]["tool"] == "clients"


# ---- client_run / client_stop: the agent on all of one client's sessions ----
ACME4 = [
    {"id": 10, "name": "acme-1", "client_id": 1, "proxy_host": "1.1.1.1:80", "running": None},
    {"id": 11, "name": "acme-2", "client_id": 1, "proxy_host": "1.1.1.2:80", "running": None},
    {"id": 12, "name": "acme-3", "client_id": 1, "proxy_host": "1.1.1.3:80", "running": None},
    {"id": 13, "name": "acme-4", "client_id": 1, "proxy_host": "1.1.1.4:80", "running": {"by": "Priya", "device": "laptop"}},
    {"id": 20, "name": "beta-1", "client_id": 2, "proxy_host": "5.5.5.5:80", "running": None},
]


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    """A backend over ACME4 where `live` says which sessions are open here, and starting/running/stopping is recorded."""
    from kestrel import control
    live, calls = {10}, []
    monkeypatch.setattr(control, "is_live", lambda pid, home=None: pid in live)

    def h(r: httpx.Request):
        if r.url.path == "/v1/clients":
            return httpx.Response(200, json=CLIENTS)
        return httpx.Response(200, json=ACME4)

    def make(client=None, send=True, max_live=2):
        b = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=client, send=send)
        b.max_live = max_live

        def start(ids, headless=False, **kw):
            calls.append(("start", list(ids)))
            live.update(ids)
            return {"profiles": [{"id": i, "started": True, "ready": True} for i in ids], "warnings": []}
        b.profiles_start = start
        b.job = lambda pid, kind, **a: (calls.append((kind, pid, a.get("mode"))), {"ok": True})[1]
        b.stop = lambda pid: (calls.append(("agent_stop", pid)), {"ok": True})[1]
        b.profile_stop = lambda pid: (calls.append(("close", pid)), {"ok": True})[1]
        return b
    return make, live, calls


def test_client_run_opens_what_fits_and_runs_the_agent_on_every_open_session(fleet):
    make, live, calls = fleet
    out = make().client_run("Acme", "find")
    # 10 was open; one free slot (limit 2) opens 11; 12 waits; 13 is open on Priya's laptop; Beta is never touched
    assert calls == [("start", [11]), ("run", 10, "find"), ("run", 11, "find")]
    assert [r["id"] for r in out["running"]] == [10, 11] and [r["id"] for r in out["started"]] == [11]
    assert [(r["id"], "limit (2)" in r["why"]) for r in out["waiting"]] == [(12, True)]
    assert [(r["id"], r["why"]) for r in out["skipped"]] == [(13, "open on another computer by Priya")]
    assert "running 'find' on 2 of Acme's 4 sessions" in out["note"] and "client_run again" in out["note"]


def test_client_run_with_room_opens_them_all(fleet):
    make, live, calls = fleet
    out = make(max_live=5).client_run("acme")
    assert calls[0] == ("start", [11, 12]) and len(out["running"]) == 3 and not out["waiting"]


def test_client_run_refuses_what_it_should(fleet):
    make, *_ = fleet
    with pytest.raises(RuntimeError, match="only mode 'find'"):
        make(send=False).client_run("Acme", "dm")
    with pytest.raises(RuntimeError, match="Say which client"):
        make().client_run()
    with pytest.raises(RuntimeError, match="works only for one client, not Acme"):
        make(client=2).client_run("Acme")
    with pytest.raises(RuntimeError, match="No client matches"):
        make().client_run("Gamma")


def test_a_locked_chat_runs_its_own_client_without_naming_it(fleet):
    make, live, calls = fleet
    live.clear()
    out = make(client=2).client_run()
    assert out["client"] == "Beta Co" and calls == [("start", [20]), ("run", 20, "find")]


def test_a_client_with_no_sessions_says_so(fleet, tmp_path):
    make, *_ = fleet
    b = make()
    b._api = lambda m, p, body=None: CLIENTS if p == "/clients" else []
    with pytest.raises(RuntimeError, match="Beta Co has no browser sessions yet"):
        b.client_run("Beta Co")


def test_client_stop_stops_only_that_clients_open_sessions(fleet):
    make, live, calls = fleet
    live.update({11, 20})
    out = make().client_stop("Acme")
    assert calls == [("agent_stop", 10), ("agent_stop", 11)] and [s["agent"] for s in out["sessions"]] == ["stopped", "stopped"]
    calls.clear()
    make().client_stop("Acme", close_browsers=True)
    assert calls == [("agent_stop", 10), ("close", 10), ("agent_stop", 11), ("close", 11)]


def test_in_the_panel_client_run_is_live_only_when_it_sends():
    import subprocess
    js = ("const t=require('./vscode/media/tools.js');"
          "console.log(JSON.stringify([t.isLive('mcp__kestrel__client_run',{mode:'find'}),t.isLive('mcp__kestrel__client_run',{mode:'dm'}),"
          "t.present('mcp__kestrel__client_run',{client:'Acme',mode:'full'}).title]))")
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, cwd=__file__.rsplit("/tests/", 1)[0]).stdout
    assert json.loads(out) == [False, True, "Agent full on all of Acme's sessions"]


# ---- live: activity() and already_handled() ----
def live_backend(tmp_path, client=None, seen_log=None):
    def h(r: httpx.Request):
        if r.url.path == "/v1/clients":
            return httpx.Response(200, json=CLIENTS)
        if r.url.path == "/v1/activity":
            assert r.url.params["client_id"] == str(client or 0)
            return httpx.Response(200, json={"now": 1000, "working": [{"profile": "acme-1", "profile_id": 10, "client": "Acme", "client_id": 1, "doing": "Messaging u/bob", "url": "x", "updated": 999}],
                                             "events": [{"id": 5, "kind": "dm", "target": "alice", "status": "claimed", "profile": "acme-2", "client": "Acme", "subreddit": "saas", "updated": 998, "error": ""}]})
        if r.url.path == "/v1/seen":
            body = json.loads(r.content)
            if seen_log is not None:
                seen_log.append(body)
            return httpx.Response(200, json={"seen": {"alice": {"kind": "dm", "status": "done", "profile": "acme-2", "subreddit": "saas", "at": 1, "body": "sealed"}}})
        return httpx.Response(200, json=PROFILES)
    return Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=client)


def test_activity_says_who_is_working_on_what_and_what_just_happened(tmp_path):
    out = live_backend(tmp_path).activity(minutes=30)
    assert out["working_now"] == [{"profile": "acme-1", "profile_id": 10, "client": "Acme", "doing": "Messaging u/bob", "updated": 999}]
    assert out["recent"][0]["status"] == "claimed" and "url" not in out["recent"][0]
    assert "don't start the same thing" in out["note"]


def test_a_locked_chat_sees_its_own_clients_activity(tmp_path):
    live_backend(tmp_path, client=1).activity()  # the fake app checks client_id=1 was asked for


def test_already_handled_splits_the_list_into_handled_and_free(tmp_path):
    log = []
    out = live_backend(tmp_path, seen_log=log).already_handled("dm", ["alice", " bob ", ""])
    assert log == [{"kind": "dm", "targets": ["alice", "bob"]}]
    assert out["free"] == ["bob"] and out["handled"]["alice"]["profile"] == "acme-2" and "body" not in out["handled"]["alice"]
    with pytest.raises(RuntimeError, match="kind must be"):
        live_backend(tmp_path).already_handled("email", ["x"])
    assert live_backend(tmp_path).already_handled("dm", []) == {"handled": {}, "free": []}



def test_every_browser_claude_opens_is_a_real_window(tmp_path, monkeypatch):
    import inspect
    srv = build_server(backend(tmp_path))
    tools = {t.name: t for t in asyncio.run(srv.list_tools())}
    for name in ("profile_start", "profiles_start", "client_run"):
        assert "headless" not in json.dumps(getattr(tools[name], "input_schema", None) or getattr(tools[name], "inputSchema")), name  # Claude can't ask for a hidden browser
    from kestrel import mcp_server
    monkeypatch.delenv("KESTREL_HEADLESS", raising=False)
    assert mcp_server._hidden() is False  # Claude's own reading of Reddit opens a window you can watch
    monkeypatch.setenv("KESTREL_HEADLESS", "1")
    assert mcp_server._hidden() is True  # servers and tests can still hide it


# ---- each client's Google Sheet tracker ----
def test_claude_reads_a_clients_tracker_log_and_saves_its_sheet_link(tmp_path):
    seen = []
    rows = [{"id": 1, "kind": "comment", "status": "done", "body": "hello", "account": "acme_writer"}]

    def h(r: httpx.Request):
        seen.append((r.method, r.url.path, dict(r.url.params), json.loads(r.content) if r.content else None))
        if r.url.path == "/v1/clients":
            return httpx.Response(200, json=[dict(CLIENTS[0], sheet_url="https://docs.google.com/spreadsheets/d/a"), CLIENTS[1]])
        if r.url.path == "/v1/clients/1/log":
            return httpx.Response(200, json=rows)
        if r.url.path == "/v1/clients/2" and r.method == "PATCH":
            return httpx.Response(200, json=dict(CLIENTS[1], **json.loads(r.content)))
        return httpx.Response(200, json=PROFILES)
    b = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path)
    assert b.clients()[0]["sheet_url"].endswith("/a") and b.clients()[1]["sheet_url"] is None
    out = b.tracker_log("acme", days=3)
    assert out["rows"] == rows and out["client"] == "Acme" and out["sheet_url"].endswith("/a")
    assert ("GET", "/v1/clients/1/log", {"days": "3.0"}, None) in seen
    assert b.client_sheet("Beta", "https://docs.google.com/spreadsheets/d/b")["sheet_url"].endswith("/b")
    with pytest.raises(RuntimeError, match="isn't a Google Sheet link"):
        b.client_sheet("Beta", "https://example.com/x")
    scoped = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=1)
    with pytest.raises(RuntimeError, match="only for one client"):
        scoped.tracker_log("Beta")


def test_tracker_open_hands_the_panel_the_sheet_and_says_when_there_is_none(tmp_path):
    def h(r: httpx.Request):
        if r.url.path == "/v1/clients":
            return httpx.Response(200, json=[dict(CLIENTS[0], sheet_url="https://docs.google.com/spreadsheets/d/a"), CLIENTS[1]])
        return httpx.Response(200, json=PROFILES)
    b = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path)
    out = b.tracker_open("Acme")
    assert out["client"] == "Acme" and out["sheet_url"].endswith("/a")
    with pytest.raises(RuntimeError, match="Beta Co has no tracker sheet yet"):
        b.tracker_open("Beta")


def test_claude_makes_a_document_and_hears_what_is_missing(tmp_path):
    seen = []
    doc = {"id": 3, "kind": "invoice", "number": "PGN-2026-003", "client": "Ishit", "pdf": "/x/Invoice_PGN-2026-003_Ishit_2026-12-02.pdf",
           "file_name": "Invoice_PGN-2026-003_Ishit_2026-12-02.pdf", "preview": ["/x/p1.png"], "missing": ["our IFSC"], "amount": 40000.0}

    def h(r: httpx.Request):
        seen.append((r.method, r.url.path, json.loads(r.content) if r.content else None))
        return httpx.Response(200, json=doc)
    b = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path)
    out = b.invoice_create(client="Ishit", items=[{"description": "Pilot", "rate": 40000}], notes="", date="")
    assert seen[-1] == ("POST", "/v1/documents/invoice", {"client": "Ishit", "items": [{"description": "Pilot", "rate": 40000}]})  # blanks left out
    assert out["pdf"].endswith(".pdf") and out["preview"] == ["/x/p1.png"] and "our IFSC" in out["note"] and "billing_details" in out["note"]
    assert b.document_open(3)["file_name"] == doc["file_name"] and seen[-1][:2] == ("GET", "/v1/documents/3")


def test_claude_can_add_a_client_when_asked(tmp_path):
    seen = []

    def h(r: httpx.Request):
        seen.append((r.method, r.url.path, json.loads(r.content) if r.content else None))
        return httpx.Response(200, json={"id": 7, "name": "Chitra", "notes": ""})
    b = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path)
    out = b.client_add(" Chitra ")
    assert seen == [("POST", "/v1/clients", {"name": "Chitra", "notes": ""})] and out["id"] == 7 and "tracker sheet" in out["note"]
    with pytest.raises(RuntimeError, match="needs a name"):
        b.client_add("  ")
    locked = Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=1)
    with pytest.raises(RuntimeError, match="one client only"):
        locked.client_add("Someone")
