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
