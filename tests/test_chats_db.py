"""The VS Code panel's chats in a database (~/.kestrel-app/chats.db): saved event by event, listed newest first, and a deleted
chat stays deleted even if a stale window tries to save it again.

Run:  uv run pytest tests/test_chats_db.py
"""
from fastapi.testclient import TestClient

import kestrel.client as lc
from kestrel.chats import ChatDB
from kestrel.desktop import api_key, make_app


def test_a_chat_is_saved_in_pieces_and_read_back_whole(tmp_path):
    d = ChatDB(tmp_path / "chats.db")
    meta = {"id": "c1", "title": "Ishit tracker", "created": 1, "updated": 2, "client": {"id": 1, "name": "Ishit"}}
    assert d.save("c1", meta, [{"type": "user", "text": "hi"}, {"type": "text", "text": "hello"}]) == {"id": "c1", "events": 2}
    assert d.save("c1", dict(meta, updated=3), [{"type": "done", "ms": 5}], start=2) == {"id": "c1", "events": 3}
    got = d.get("c1")
    assert [e["type"] for e in got["log"]] == ["user", "text", "done"] and got["meta"]["client"]["name"] == "Ishit"
    assert d.save("c1", meta, [{"type": "user", "text": "x"}], start=9)["need_from"] == 3  # a gap asks for the whole log
    assert d.save("c1", dict(meta, updated=4), [{"type": "user", "text": "fresh"}], start=0)["events"] == 1  # start=0 replaces it
    assert [e["text"] for e in d.get("c1")["log"]] == ["fresh"]


def test_history_is_newest_first_and_deleted_chats_stay_deleted(tmp_path):
    d = ChatDB(tmp_path / "chats.db")
    d.save("old", {"title": "old", "updated": 1}, [])
    d.save("new", {"title": "new", "updated": 5}, [])
    assert [c["id"] for c in d.index()] == ["new", "old"]
    d.delete("old")
    assert [c["id"] for c in d.index()] == ["new"] and d.get("old") is None
    assert d.save("old", {"title": "old", "updated": 9}, [{"type": "user"}])["deleted"]  # a stale window can't bring it back
    assert {c["id"]: bool(c.get("deleted")) for c in d.index(include_deleted=True)} == {"old": True, "new": False}


def test_the_app_serves_the_chats_database_with_the_api_key(tmp_path, monkeypatch):
    monkeypatch.setattr(lc, "HOME", tmp_path / "home")
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "home" / "config.json")
    app = TestClient(make_app(), base_url="http://127.0.0.1")
    h = {"X-API-Key": api_key()}
    assert app.put("/v1/chats/c1", json={"meta": {"title": "t", "updated": 1}, "events": [{"type": "user", "text": "a"}]}, headers=h).json() == {"id": "c1", "events": 1}
    assert app.get("/v1/chats", headers=h).json()[0]["title"] == "t"
    assert app.get("/v1/chats/c1", headers=h).json()["log"] == [{"type": "user", "text": "a"}]
    assert (tmp_path / "home" / "chats.db").exists()
    assert app.delete("/v1/chats/c1", headers=h).status_code == 200 and app.get("/v1/chats/c1", headers=h).status_code == 404
    assert app.get("/v1/chats", headers={}).status_code == 401
