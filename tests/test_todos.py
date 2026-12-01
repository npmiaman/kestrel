"""The to-do list: the team's recurring operations. Claude (in the Kestrel panel) checks it every day, does the due items exactly as
their how-to says, and ticks each off with a note. Items nobody has explained yet ("needs how-to") are never guessed at.

Run:  uv run pytest tests/test_todos.py
"""
import datetime as dt
import json

import httpx
import pytest

from kestrel.client import KestrelError
from kestrel.desktop import todo_state
from kestrel.mcp import Backend
from tests.test_server import team_of_three


# ---- server ----
@pytest.mark.usefixtures("backend")
def test_the_team_keeps_one_list_in_order_and_ticks_items_off(mk):
    tid, owner, admin, member, _ = team_of_three(mk)
    a = owner.add_todo(tid, "Update each client's tracker", how="Open the sheet, add today's numbers", every="daily")
    b = member.add_todo(tid, "Make the demo lists")  # anyone on the team can add
    assert [t["title"] for t in admin.todos(tid)] == ["Update each client's tracker", "Make the demo lists"]
    assert (b["how"], b["every"], b["done_at"]) == ("", "", 0)
    done = member.edit_todo(a["id"], done=True, note="Added Monday's numbers for Acme")
    assert done["done_at"] > 0 and done["done_note"] == "Added Monday's numbers for Acme" and done["done_by"] == "mem"  # their name (registration defaults it from the email)
    assert owner.edit_todo(a["id"], done=False)["done_at"] == 0
    owner.edit_todo(b["id"], how="From the leads sheet", every="weekly", title="Make the demo lists for each client")
    assert owner.todos(tid)[1]["every"] == "weekly"
    assert owner.delete_todo(b["id"]) == {"ok": True} and len(owner.todos(tid)) == 1


@pytest.mark.usefixtures("backend")
def test_todo_rules(mk):
    tid, owner, *_ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    t = owner.add_todo(tid, "Acme's Monday update", client_id=acme["id"])
    assert owner.todos(tid)[0]["client"] == "Acme"
    other = owner.create_team("Other")["id"]
    with pytest.raises(KestrelError) as e:
        owner.add_todo(other, "x", client_id=acme["id"])  # another team's client
    assert e.value.status == 400
    with pytest.raises(KestrelError) as e:
        owner.add_todo(tid, "x", every="hourly")
    assert e.value.status == 422
    outsider = mk()
    outsider.register("x@x.io", "password1", invite=owner.invite(other)["code"])
    for call in (lambda: outsider.todos(tid), lambda: outsider.edit_todo(t["id"], done=True), lambda: outsider.delete_todo(t["id"])):
        with pytest.raises(KestrelError):
            call()


# ---- where an item stands today ----
MON_NOON = dt.datetime(2026, 11, 30, 12, 0).timestamp()  # a Monday


@pytest.mark.parametrize("item,state", [
    ({"how": "", "every": "daily", "done_at": 0}, "needs_how"),  # nobody has said how: wait
    ({"how": "x", "every": "", "done_at": 0}, "unscheduled"),
    ({"how": "x", "every": "daily", "done_at": 0}, "due"),
    ({"how": "x", "every": "daily", "done_at": MON_NOON - 3600}, "done"),  # this morning
    ({"how": "x", "every": "daily", "done_at": MON_NOON - 86400}, "due"),  # yesterday
    ({"how": "x", "every": "weekly", "done_at": MON_NOON - 3600}, "done"),
    ({"how": "x", "every": "weekly", "done_at": MON_NOON - 2 * 86400}, "due"),  # last Saturday: a new week started today
    ({"how": "x", "every": "once", "done_at": MON_NOON - 30 * 86400}, "done"),
    ({"how": "x", "every": "once", "done_at": 0}, "due"),
])
def test_todo_state(item, state):
    assert todo_state(item, MON_NOON) == state


# ---- Claude's tools ----
def backend(tmp_path, items, patched=None, client=None):
    def h(r: httpx.Request):
        if r.url.path == "/v1/todos":
            return httpx.Response(200, json=items)
        if r.method == "PATCH":
            body = json.loads(r.content)
            if patched is not None:
                patched.append((r.url.path, body))
            return httpx.Response(200, json={"id": 1, "title": "x", "state": "done"})
        return httpx.Response(200, json=[])
    return Backend(base="http://127.0.0.1:4510/v1", key="k", transport=httpx.MockTransport(h), home=tmp_path, client=client)


ITEMS = [{"id": 1, "title": "Update trackers", "how": "Open the sheet", "every": "daily", "state": "due", "client_id": None},
         {"id": 2, "title": "Book calls", "how": "", "every": "", "state": "needs_how", "client_id": None},
         {"id": 3, "title": "Beta's update", "how": "Email them", "every": "weekly", "state": "due", "client_id": 2}]


def test_claude_sees_whats_due_and_whats_waiting(tmp_path):
    out = backend(tmp_path, ITEMS).todos()
    assert [t["id"] for t in out["due"]] == [1, 3] and len(out["all"]) == 3
    assert "don't guess" in out["note"]
    locked = backend(tmp_path, ITEMS, client=1).todos()  # a chat for one client: its items and the team-wide ones
    assert [t["id"] for t in locked["all"]] == [1, 2]


def test_claude_ticks_off_only_what_it_was_told_how_to_do_and_says_what_it_did(tmp_path):
    patched = []
    b = backend(tmp_path, ITEMS, patched)
    with pytest.raises(RuntimeError, match="no how-to yet"):
        b.todo_done(2, "did it")
    with pytest.raises(RuntimeError, match="Say what you did"):
        b.todo_done(1, "  ")
    with pytest.raises(RuntimeError, match="No to-do 9"):
        b.todo_done(9, "x")
    b.todo_done(1, "Updated all three trackers")
    assert patched == [("/v1/todos/1", {"done": True, "note": "Updated all three trackers"})]
