"""Clients: the agency's customers. Each client has several browser sessions (the team's profiles with its client_id), and every
session a client has is on its own proxy.

Run:  uv run pytest tests/test_clients.py
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import kestrel.client as lc
import kestrel.engine as le
from kestrel.client import KestrelError
from kestrel.desktop import make_app
from kestrel.storage import Database
from tests.conftest import FP
from tests.test_server import team_of_three

PROXY = {"server": "http://1.2.3.4:8080", "username": "u", "password": "p"}


# ---- server: every test here runs on SQLite + files and on Postgres + S3 ----
@pytest.mark.usefixtures("backend")
def test_owner_and_admin_manage_clients_and_every_member_sees_them(mk):
    tid, owner, admin, member, _ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme", "monthly retainer")
    beta = admin.create_client(tid, "beta co")
    assert [c["name"] for c in member.clients(tid)] == ["Acme", "beta co"]  # sorted by name, case-insensitive
    assert acme["notes"] == "monthly retainer" and acme["created"] > 0
    with pytest.raises(KestrelError) as e:
        member.create_client(tid, "Nope")
    assert e.value.status == 403
    with pytest.raises(KestrelError) as e:
        member.patch_client(acme["id"], name="Hijack")
    assert e.value.status == 403
    assert admin.patch_client(beta["id"], name="Beta Co", notes="x")["name"] == "Beta Co"


@pytest.mark.usefixtures("backend")
def test_client_names_are_unique_in_a_team_and_never_blank(mk):
    tid, owner, *_ = team_of_three(mk)
    a = owner.create_client(tid, "Acme")
    b = owner.create_client(tid, "Other")
    for bad, status in (("acme ", 409), ("", 422), ("   ", 400)):
        with pytest.raises(KestrelError) as e:
            owner.create_client(tid, bad)
        assert e.value.status == status, bad
    with pytest.raises(KestrelError) as e:
        owner.patch_client(b["id"], name="ACME")
    assert e.value.status == 409
    assert owner.patch_client(a["id"], name="acme")["name"] == "acme"  # its own name in another case is fine


@pytest.mark.usefixtures("backend")
def test_sessions_belong_to_a_client_and_move_between_clients(mk):
    tid, owner, *_ = team_of_three(mk)
    acme, beta = owner.create_client(tid, "Acme"), owner.create_client(tid, "Beta")
    s1 = owner.create_profile(tid, name="acme-1", fingerprint=FP, proxy=PROXY, client_id=acme["id"])
    s2 = owner.create_profile(tid, name="acme-2", fingerprint=FP, proxy=PROXY, client_id=acme["id"])
    loose = owner.create_profile(tid, name="no client", fingerprint=FP)
    by_id = {p["id"]: p["client_id"] for p in owner.profiles(tid)}
    assert by_id == {s1["id"]: acme["id"], s2["id"]: acme["id"], loose["id"]: None}
    assert owner.patch_profile(s2["id"], client_id=beta["id"])["client_id"] == beta["id"]
    assert owner.patch_profile(s2["id"], clear_client=True)["client_id"] is None
    assert owner.patch_profile(s1["id"], name="renamed")["client_id"] == acme["id"]  # other edits leave the client alone


@pytest.mark.usefixtures("backend")
def test_a_session_cant_use_another_teams_client(mk):
    tid, owner, *_ = team_of_three(mk)
    other_tid = owner.create_team("Other agency")["id"]
    theirs = owner.create_client(other_tid, "Theirs")
    with pytest.raises(KestrelError) as e:
        owner.create_profile(tid, name="x", fingerprint=FP, proxy=PROXY, client_id=theirs["id"])
    assert e.value.status == 400
    p = owner.create_profile(tid, name="y", fingerprint=FP, proxy=PROXY)
    with pytest.raises(KestrelError) as e:
        owner.patch_profile(p["id"], client_id=theirs["id"])
    assert e.value.status == 400


@pytest.mark.usefixtures("backend")
def test_a_client_with_sessions_cant_be_deleted(mk):
    tid, owner, admin, member, _ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    s = owner.create_profile(tid, name="acme-1", fingerprint=FP, proxy=PROXY, client_id=acme["id"])
    with pytest.raises(KestrelError) as e:
        admin.delete_client(acme["id"])
    assert e.value.status == 409 and "1 browser session" in e.value.detail
    with pytest.raises(KestrelError) as e:
        member.delete_client(acme["id"])
    assert e.value.status == 403
    owner.delete_profile(s["id"])  # a deleted session doesn't hold the client
    assert admin.delete_client(acme["id"]) == {"ok": True}
    assert owner.clients(tid) == []
    with pytest.raises(KestrelError) as e:
        owner.patch_client(acme["id"], name="gone")
    assert e.value.status == 404


@pytest.mark.usefixtures("backend")
def test_someone_outside_the_team_cant_see_its_clients(mk):
    tid, owner, *_ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    stranger = mk()
    stranger.register("s@x.io", "password1", invite=owner.invite(owner.create_team("Elsewhere")["id"], "member")["code"])
    for call in (lambda: stranger.clients(tid), lambda: stranger.patch_client(acme["id"], name="x"),
                 lambda: stranger.delete_client(acme["id"])):
        with pytest.raises(KestrelError) as e:
            call()
        assert e.value.status == 404


@pytest.mark.usefixtures("backend")
def test_a_team_backup_keeps_each_sessions_client(mk):
    from kestrel.engine import export_team, import_team
    tid, owner, *_ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme", "retainer")
    owner.create_profile(tid, name="acme-1", fingerprint=FP, proxy=PROXY, client_id=acme["id"])
    owner.create_profile(tid, name="loose", fingerprint=FP)
    blob = export_team(owner, tid, "pass", log=lambda m: None)

    fresh = owner.create_team("Fresh")["id"]  # no clients yet: Acme is made, with its notes
    assert import_team(owner, fresh, blob, "pass", log=lambda m: None)["clients"] == 1
    [made] = owner.clients(fresh)
    assert (made["name"], made["notes"]) == ("Acme", "retainer")
    assert {p["name"]: p["client_id"] for p in owner.profiles(fresh)} == {"acme-1": made["id"], "loose": None}

    has_it = owner.create_team("Has Acme")["id"]  # a client of the same name is reused, not doubled
    theirs = owner.create_client(has_it, "ACME")
    assert import_team(owner, has_it, blob, "pass", log=lambda m: None)["clients"] == 0
    assert [c["id"] for c in owner.clients(has_it)] == [theirs["id"]]
    assert {p["name"]: p["client_id"] for p in owner.profiles(has_it)}["acme-1"] == theirs["id"]


# ---- an older database: folders were the same thing under another name ----
def test_an_old_database_with_folders_becomes_clients(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE folders(id INTEGER PRIMARY KEY, team_id INTEGER NOT NULL, name TEXT NOT NULL);
        CREATE TABLE profiles(id INTEGER PRIMARY KEY, team_id INTEGER NOT NULL, name TEXT NOT NULL, os TEXT NOT NULL,
          folder_id INTEGER, notes TEXT DEFAULT '', tags TEXT DEFAULT '[]', proxy TEXT, start_url TEXT DEFAULT '',
          canvas TEXT NOT NULL DEFAULT 'noise', fingerprint TEXT NOT NULL, created_by INTEGER NOT NULL,
          created REAL NOT NULL, updated REAL NOT NULL, version INTEGER NOT NULL DEFAULT 0, deleted INTEGER NOT NULL DEFAULT 0);
        INSERT INTO folders VALUES (7, 1, 'Acme');
        INSERT INTO profiles(id, team_id, name, os, folder_id, fingerprint, created_by, created, updated)
          VALUES (3, 1, 'acme-1', 'windows', 7, 'fp', 1, 0, 0);
    """)
    con.close()
    d = Database(str(db))
    with d.tx() as c:
        assert dict(c.execute("SELECT id, name, notes, created FROM clients").fetchone()) == {"id": 7, "name": "Acme", "notes": "", "created": 0}
        assert c.execute("SELECT client_id FROM profiles WHERE id=3").fetchone()["client_id"] == 7
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='folders'").fetchone()
    Database(str(db))  # and opening it again changes nothing


# ---- the app: a client's sessions are always on a proxy ----
@pytest.fixture
def app(tmp_path, monkeypatch, server):
    ext = tmp_path / "built"
    ext.mkdir()
    (ext / "manifest.json").write_text(json.dumps({"name": "Kestrel", "version": "9.9.9"}))
    monkeypatch.setattr(lc, "HOME", tmp_path / "home")
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "home" / "config.json")
    monkeypatch.setattr(le, "PROFILES", tmp_path / "home" / "profiles")
    monkeypatch.setattr(le, "new_fingerprint", lambda os_name="windows": dict(FP, os=os_name))
    monkeypatch.setenv("KESTREL_EXTENSION_GATE", "on")
    monkeypatch.setenv("KESTREL_EXTENSION_HOME", str(tmp_path / "installed"))
    monkeypatch.setenv("KESTREL_EXTENSION_SRC", str(ext))
    t = TestClient(make_app(), base_url="http://127.0.0.1")
    t.headers["X-Kestrel"] = "1"
    t.post("/api/login", json={"server": server, "email": "a@x.io", "password": "password1", "signup": True})
    t.post("/api/teams", json={"name": "Agency"})
    t.post("/api/extension/install")
    return t


def test_the_app_lists_clients_and_files_sessions_under_them(app):
    acme = app.post("/api/clients", json={"name": " Acme ", "notes": "retainer"}).json()
    assert acme["name"] == "Acme"
    r = app.post("/api/profiles", json={"name": "acme-1", "client_id": acme["id"], "proxy": "http://u:p@1.2.3.4:8080", "proxy_name": "US"})
    assert r.status_code == 200 and r.json()["client_id"] == acme["id"]
    st = app.get("/api/state").json()
    assert [c["name"] for c in st["clients"]] == ["Acme"]
    assert [p["name"] for p in st["profiles"] if p["client_id"] == acme["id"]] == ["acme-1"]
    assert app.patch(f"/api/clients/{acme['id']}", json={"name": "Acme Inc"}).json()["name"] == "Acme Inc"


def test_a_clients_session_must_have_a_proxy(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    r = app.post("/api/profiles", json={"name": "bare", "client_id": acme["id"]})
    assert r.status_code == 400 and "needs its own proxy" in r.json()["detail"]
    pid = app.post("/api/profiles", json={"name": "ok", "client_id": acme["id"], "proxy": "http://1.2.3.4:8080"}).json()["id"]
    r = app.patch(f"/api/profiles/{pid}", json={"proxy": ""})  # can't take its proxy away
    assert r.status_code == 400 and "needs its own proxy" in r.json()["detail"]
    assert app.patch(f"/api/profiles/{pid}", json={"proxy": "http://5.6.7.8:9000"}).status_code == 200  # changing it is fine


def test_a_session_without_a_proxy_cant_move_into_a_client(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    bare = app.post("/api/profiles", json={"name": "bare"}).json()["id"]
    r = app.patch(f"/api/profiles/{bare}", json={"client_id": acme["id"]})
    assert r.status_code == 400 and "bare has no proxy" in r.json()["detail"]
    r = app.patch(f"/api/profiles/{bare}", json={"client_id": acme["id"], "proxy": "http://1.2.3.4:8080"})  # with one, in one step
    assert r.status_code == 200 and r.json()["client_id"] == acme["id"]
    r = app.patch(f"/api/profiles/{bare}", json={"client_id": 0})  # taking it out of the client
    assert r.status_code == 200 and r.json()["client_id"] is None
    assert app.patch(f"/api/profiles/{bare}", json={"proxy": ""}).status_code == 200  # outside a client it may go without


def test_profiles_are_not_capped_only_running_browsers_are(app, monkeypatch):
    monkeypatch.setenv("KESTREL_MAX_LIVE_PROFILES", "1")
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    for i in range(4):
        assert app.post("/api/profiles", json={"name": f"s{i}", "client_id": acme["id"], "proxy": f"http://1.2.3.{i}:8080"}).status_code == 200
    assert app.post("/api/profiles/bulk", json={"count": 2}).status_code == 200
    assert len(app.get("/api/state").json()["profiles"]) >= 6


def test_deleting_a_client_with_sessions_says_why(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    pid = app.post("/api/profiles", json={"name": "s", "client_id": acme["id"], "proxy": "http://1.2.3.4:8080"}).json()["id"]
    r = app.delete(f"/api/clients/{acme['id']}")
    assert r.status_code == 409 and "Acme still has 1 browser session" in r.json()["detail"]
    app.delete(f"/api/profiles/{pid}")
    assert app.delete(f"/api/clients/{acme['id']}").status_code == 200
    assert app.get("/api/state").json()["clients"] == []


def test_the_vscode_panel_can_add_a_client_with_the_api_key(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    r = app.post("/v1/clients", json={"name": " Acme "}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Acme"
    assert [c["name"] for c in app.get("/v1/clients", headers=h).json()] == ["Acme"]
    assert app.get("/v1/dashboard", headers=h).json()["clients"][0]["sheet_url"] == ""
    assert app.post("/v1/clients", json={"name": "acme"}, headers=h).status_code == 409
    assert app.post("/v1/clients", json={"name": "x"}).status_code == 401  # no key, no client


# ---- many sessions for a client from a proxy list ----
def _client_sessions(app, cid):
    return [p for p in app.get("/api/state").json()["profiles"] if p["client_id"] == cid]


def test_a_proxy_list_makes_one_session_per_proxy_under_the_client(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    app.post("/api/profiles", json={"name": "first", "client_id": acme["id"], "proxy": "http://9.9.9.9:80"})
    r = app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": "1.2.3.4:8080:u1:p@ss\n\n# a comment\nu2:pw:5.6.7.8:9000\nsocks5://u3:p@7.7.7.7:1080",
                                                               "proxy_name": "US resi"})
    assert r.status_code == 200 and r.json()["created"] == 3
    made = {p["name"]: p for p in _client_sessions(app, acme["id"])}
    assert sorted(made) == ["Acme 2", "Acme 3", "Acme 4", "first"]  # numbered after the session it already had
    assert made["Acme 2"]["proxy"] == {"server": "http://1.2.3.4:8080", "username": "u1", "password": "p@ss", "name": "US resi 2"}
    assert made["Acme 4"]["proxy"]["server"] == "socks5://7.7.7.7:1080"
    assert made["Acme 3"]["start_url"] == "https://www.reddit.com/login"


def test_a_bad_proxy_list_creates_nothing_and_says_which_lines(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    app.post("/api/profiles", json={"name": "elsewhere", "proxy": "http://u:p@4.4.4.4:80"})  # any session in the team counts
    bad = "1.2.3.4:8080:u:p\nnot a proxy\n1.2.3.4:8080:u2:p\nhttps://u:p@1.2.3.4:8080\n4.4.4.4:80:u:p"
    r = app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": bad})
    assert r.status_code == 400
    d = r.json()["detail"]
    assert "Line 2: can't read 'not a proxy'" in d
    assert "Line 4 repeats line 1" in d  # same exit and user, whatever the scheme
    assert "Line 5 is already the proxy of elsewhere" in d
    assert "Line 3" not in d  # same host, other user: a different exit on most providers
    assert _client_sessions(app, acme["id"]) == []


def test_proxy_list_limits(app):
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    assert app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": "  \n# only a comment"}).status_code == 400
    many = "\n".join(f"10.0.{i // 250}.{i % 250}:8080" for i in range(101))
    r = app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": many})
    assert r.status_code == 400 and "at most 100" in r.json()["detail"]
    assert app.post("/api/clients/999/sessions", json={"proxies": "1.2.3.4:80"}).status_code == 404
    r = app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": "1.2.3.4:80", "name": "acme-run"})  # no {n}: one is added
    assert [p["name"] for p in _client_sessions(app, acme["id"])] == ["acme-run 1"]


def test_the_vscode_home_gets_everything_in_one_call(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    acme = app.post("/api/clients", json={"name": "Acme", "notes": "retainer"}).json()
    app.post(f"/api/clients/{acme['id']}/sessions", json={"proxies": "1.2.3.4:8080:u:p\n5.6.7.8:8080:u:p", "proxy_name": "US"})
    app.post("/api/profiles", json={"name": "loose"})
    d = app.get("/v1/dashboard", headers=h).json()
    [c] = d["clients"]
    assert (c["name"], c["notes"], len(c["sessions"]), c["open"], c["working"]) == ("Acme", "retainer", 2, 0, 0)
    assert c["sessions"][0]["proxy"] is True and c["sessions"][0]["proxy_name"] == "US 1" and c["today"] == {"dms": 0, "comments": 0, "posts": 0, "replies": 0}
    assert [s["name"] for s in d["unfiled"]] == ["loose"] and d["unfiled"][0]["proxy"] is False
    assert d["today"]["dm"] == 0 and set(d["limits"]) == {"dm", "comment", "post"} and d["max_open"] >= 1
    assert "password" not in str(d)  # the proxy's label, never its credentials


# ---- each client's Google Sheet tracker ----
@pytest.mark.usefixtures("backend")
def test_a_new_client_gets_a_to_do_to_make_its_tracker_sheet(mk):
    tid, owner, *_ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    [t] = [t for t in owner.todos(tid) if t["client_id"] == acme["id"]]
    assert t["title"] == "Make Acme's tracker sheet" and t["every"] == "once" and t["client"] == "Acme"
    assert "Acme × Pigeon – Reddit tracker" in t["how"] and "client_sheet('Acme'" in t["how"]


@pytest.mark.usefixtures("backend")
def test_a_clients_tracker_link_is_kept_and_must_be_a_google_sheet(mk):
    tid, owner, _, member, _ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    assert acme["sheet_url"] == ""
    url = "https://docs.google.com/spreadsheets/d/abc/edit"
    assert owner.patch_client(acme["id"], sheet_url=f" {url} ")["sheet_url"] == url
    assert member.clients(tid)[0]["sheet_url"] == url
    with pytest.raises(KestrelError) as e:
        owner.patch_client(acme["id"], sheet_url="https://evil.example/sheet")
    assert e.value.status == 400
    assert owner.patch_client(acme["id"], sheet_url="")["sheet_url"] == ""


def test_the_tracker_log_has_only_that_clients_work_with_the_text_and_username(app):
    from kestrel.client import Client
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    acme = app.post("/api/clients", json={"name": "Acme"}).json()
    beta = app.post("/api/clients", json={"name": "Beta"}).json()
    a1 = app.post("/api/profiles", json={"name": "acme-1", "client_id": acme["id"], "proxy": "http://1.2.3.4:8080"}).json()["id"]
    b1 = app.post("/api/profiles", json={"name": "beta-1", "client_id": beta["id"], "proxy": "http://5.6.7.8:8080"}).json()["id"]
    c = Client(persist=True)
    tid = c.me()["teams"][0]["id"]
    c.kestrel_set_account(tid, a1, "acme_writer")
    e = c.kestrel_claim(tid, kind="comment", target="https://reddit.com/r/x/comments/1/t/", profile_id=a1, subreddit="x",
                        title="Best shampoo?", body=c.seal_text(tid, "Try the one with neem."), url="https://reddit.com/r/x/comments/1/t/c9/")
    c.kestrel_finish(tid, e["id"], "done")
    c.kestrel_claim(tid, kind="dm", target="someone", profile_id=b1, body=c.seal_text(tid, "hi"))
    rows = app.get(f"/v1/clients/{acme['id']}/log", headers=h).json()
    assert [(r["kind"], r["status"], r["account"], r["session"], r["body"]) for r in rows] == [
        ("comment", "done", "acme_writer", "acme-1", "Try the one with neem.")]
    assert rows[0]["url"].endswith("/c9/") and rows[0]["title"] == "Best shampoo?"
    r = app.patch(f"/v1/clients/{acme['id']}", json={"sheet_url": "https://docs.google.com/spreadsheets/d/xyz"}, headers=h)
    assert r.status_code == 200 and r.json()["sheet_url"].endswith("/xyz")


def test_the_tracker_lock_guards_the_same_template_kestrel_copies():
    import re
    from pathlib import Path
    from kestrel import tracker
    guard = (Path(__file__).resolve().parent.parent / "vscode" / "guard.js").read_text()
    assert re.search(r"const TEMPLATE_ID = '([\w-]+)'", guard).group(1) == tracker.TEMPLATE_ID
    for how in (tracker.make_how("Acme"), tracker.UPDATE_HOW):
        assert "format" in how.lower()  # every how-to says the format stays as it is
    assert "ID (" not in tracker.UPDATE_HOW and "Last checked" not in tracker.UPDATE_HOW  # the columns Ishit's sheet dropped


def test_the_panel_learns_who_it_is_talking_to(app):
    from kestrel.desktop import api_key
    r = app.get("/v1/whoami", headers={"X-API-Key": api_key()}).json()
    assert r["team"] == "Agency" and r["business"] in ("Pigeon", "Agency") and set(r) == {"name", "team", "business"}  # nothing secret
