"""Every Kestrel chat from the VS Code panel, kept in a database: ~/.kestrel-app/chats.db (SQLite, on this computer).

The panel used to keep chats only as JSON files in VS Code's own storage for the extension. Those vanish with that folder, and two
VS Code windows each rewrote the one history list from memory, dropping the other's chats. Now the panel writes every chat here
as it goes (title, settings, and every event: messages, tool calls and results, attachments, the queue) and rebuilds its
history from here on start. Its local files stay as a cache for when the app isn't running.

A chat's log is stored event by event (seq 0, 1, 2...), so a save only sends what's new. Deleting a chat leaves a tombstone, so
a window that still has it can't bring it back.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', meta TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL DEFAULT 0, updated REAL NOT NULL DEFAULT 0, deleted REAL NOT NULL DEFAULT 0, events INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS chat_events(chat_id TEXT NOT NULL, seq INTEGER NOT NULL, event TEXT NOT NULL, PRIMARY KEY(chat_id, seq));
CREATE INDEX IF NOT EXISTS chats_by_updated ON chats(deleted, updated);
"""
MAX_EVENTS = 20000  # per save; the panel keeps at most 4000 per chat


class ChatDB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        with self.con() as c:
            c.executescript(SCHEMA)

    @contextlib.contextmanager
    def con(self):
        """A connection for one piece of work: committed (or rolled back) and always closed after."""
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
            with c:
                yield c
        finally:
            c.close()

    def index(self, include_deleted: bool = False) -> list[dict]:
        """Every chat's metadata, newest first (with tombstones when asked: {id, deleted})."""
        q = "SELECT id, meta, updated, deleted, events FROM chats" + ("" if include_deleted else " WHERE deleted=0") + " ORDER BY updated DESC"
        with self.con() as c:
            out = []
            for r in c.execute(q):
                if r["deleted"]:
                    out.append({"id": r["id"], "deleted": r["deleted"]})
                else:
                    out.append(dict(json.loads(r["meta"]), id=r["id"], events=r["events"]))
            return out

    def get(self, cid: str) -> dict | None:
        with self.con() as c:
            r = c.execute("SELECT meta, deleted FROM chats WHERE id=?", (cid,)).fetchone()
            if not r or r["deleted"]:
                return None
            log = [json.loads(e["event"]) for e in c.execute("SELECT event FROM chat_events WHERE chat_id=? ORDER BY seq", (cid,))]
            return {"meta": dict(json.loads(r["meta"]), id=cid), "log": log}

    def save(self, cid: str, meta: dict, events: list, start: int = 0) -> dict:
        """Store the chat's metadata and its events from position `start` on (anything already stored from there is replaced;
        start=0 replaces the whole log). Refused for a deleted chat, so a stale window can't resurrect it."""
        if not cid or len(cid) > 100:
            raise ValueError("bad chat id")
        if len(events) > MAX_EVENTS:
            raise ValueError("too many events in one save")
        start = max(0, int(start))
        meta = {k: v for k, v in (meta or {}).items() if k != "id"}
        with self.lock, self.con() as c:
            r = c.execute("SELECT deleted, events FROM chats WHERE id=?", (cid,)).fetchone()
            if r and r["deleted"]:
                return {"id": cid, "deleted": r["deleted"]}
            have = r["events"] if r else 0
            if start > have:  # a gap: the panel must send the whole log
                return {"id": cid, "events": have, "need_from": have}
            c.execute("DELETE FROM chat_events WHERE chat_id=? AND seq>=?", (cid, start))
            c.executemany("INSERT INTO chat_events(chat_id, seq, event) VALUES(?,?,?)",
                          [(cid, start + i, json.dumps(e, separators=(",", ":"))) for i, e in enumerate(events)])
            n = start + len(events)
            c.execute("INSERT INTO chats(id, title, meta, created, updated, events) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                      "title=excluded.title, meta=excluded.meta, updated=excluded.updated, events=excluded.events",
                      (cid, str(meta.get("title") or ""), json.dumps(meta), float(meta.get("created") or time.time() * 1000),
                       float(meta.get("updated") or time.time() * 1000), n))
            return {"id": cid, "events": n}

    def delete(self, cid: str) -> dict:
        with self.lock, self.con() as c:
            now = time.time() * 1000
            c.execute("INSERT INTO chats(id, deleted, updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET deleted=excluded.deleted, "
                      "meta='{}', title='', events=0", (cid, now, now))
            c.execute("DELETE FROM chat_events WHERE chat_id=?", (cid,))
            return {"id": cid, "deleted": now}


_db: ChatDB | None = None


def db() -> ChatDB:
    """The chats database in Kestrel's home folder (~/.kestrel-app unless KESTREL_HOME says otherwise)."""
    global _db
    from .client import HOME
    path = Path(HOME) / "chats.db"
    if _db is None or _db.path != path:
        _db = ChatDB(path)
    return _db
