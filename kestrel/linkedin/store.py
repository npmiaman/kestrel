"""Local state in ~/.kestrel-app/linkedin/linkedin.db: what was sent, what was seen, pauses, events for reports."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
        create table if not exists done (kind text, key text, at real, info text, primary key(kind,key));
        create table if not exists kv (k text primary key, v text);
        create table if not exists events (at real, account text, kind text, name text, text text, extra text);
        """)
        self.db.commit()

    # one-time actions (dedupe)
    def done(self, kind: str, key: str) -> bool:
        return self.db.execute("select 1 from done where kind=? and key=?", (kind, key)).fetchone() is not None

    def mark(self, kind: str, key: str, info: dict | None = None) -> None:
        self.db.execute("insert or replace into done values (?,?,?,?)", (kind, key, time.time(), json.dumps(info or {})))
        self.db.commit()

    def unmark(self, kind: str, key: str) -> None:
        self.db.execute("delete from done where kind=? and key=?", (kind, key))
        self.db.commit()

    def count_since(self, kind: str, since: float, prefix: str = "") -> int:
        return self.db.execute("select count(*) from done where kind=? and at>=? and key like ?",
                               (kind, since, prefix + "%")).fetchone()[0]

    # key/value
    def get(self, k: str, default=None):
        r = self.db.execute("select v from kv where k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set(self, k: str, v) -> None:
        self.db.execute("insert or replace into kv values (?,?)", (k, json.dumps(v)))
        self.db.commit()

    # event log (feeds the Mon/Sat updates and the weekly learning review)
    def event(self, account: str, kind: str, name: str, text: str = "", **extra) -> None:
        self.db.execute("insert into events values (?,?,?,?,?,?)",
                        (time.time(), account, kind, name, text[:500], json.dumps(extra)))
        self.db.commit()

    def events_since(self, since: float) -> list:
        rows = self.db.execute("select at,account,kind,name,text,extra from events where at>=? order by at", (since,)).fetchall()
        return [dict(at=r[0], account=r[1], kind=r[2], name=r[3], text=r[4], **json.loads(r[5] or "{}")) for r in rows]
