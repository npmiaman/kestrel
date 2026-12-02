"""Backups: every Kestrel database copied (checked) into a separate folder every few minutes and once a day, kept 30 days, and
restorable; documents keep their PDFs inside the database so a lost file comes back.

Run:  uv run pytest tests/test_backup.py
"""
import contextlib
import datetime as dt
import json
import sqlite3
from pathlib import Path

import pytest

import kestrel.client as lc
from kestrel import backup, documents as d


@pytest.fixture
def homes(tmp_path, monkeypatch):
    app, server, bk = tmp_path / "app", tmp_path / "server", tmp_path / "Kestrel Backups"
    monkeypatch.setattr(lc, "HOME", app)
    monkeypatch.setattr(lc, "CONFIG", app / "config.json")
    monkeypatch.setenv("KESTREL_DATA", str(server))
    monkeypatch.setenv("KESTREL_BACKUP_DIR", str(bk))
    server.mkdir(parents=True)
    with connect(server / "kestrel.db") as c:
        c.execute("CREATE TABLE clients(id INTEGER PRIMARY KEY, name TEXT)")
        c.execute("INSERT INTO clients(name) VALUES('Ishit')")
    (server / "blobs").mkdir()
    (server / "blobs" / "profile-1.bin").write_bytes(b"sealed")
    app.mkdir(parents=True)
    (app / "config.json").write_text('{"token": "t"}')
    return app, server, bk


def connect(db):
    """A connection that's committed and closed after (sqlite3's own `with` only commits)."""
    @contextlib.contextmanager
    def cm():
        c = sqlite3.connect(db)
        try:
            with c:
                yield c
        finally:
            c.close()
    return cm()


def rows(db: Path, q: str):
    with connect(db) as c:
        return c.execute(q).fetchall()


def test_a_run_copies_every_database_and_what_a_restore_needs(homes):
    app, server, bk = homes
    d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}])
    r = backup.run()
    assert set(r["live"]["copied"]) == {"server", "documents"} and r["live"]["errors"] == []
    today = bk / "daily" / dt.date.today().isoformat()
    for folder in (bk / "live", today):
        assert rows(folder / "server.db", "SELECT name FROM clients") == [("Ishit",)]
        assert rows(folder / "documents.db", "SELECT number, length(pdf) > 1000 FROM documents") == [("36916", 1)]  # the PDF is in it
        assert (folder / "server-blobs" / "profile-1.bin").read_bytes() == b"sealed" and (folder / "config.json").exists()
    assert backup.run()["live"]["copied"] == []  # nothing changed: nothing copied again
    with connect(server / "kestrel.db") as c:
        c.execute("INSERT INTO clients(name) VALUES('Chitra')")
    assert backup.run()["live"]["copied"] == ["server"]
    st = backup.status()
    assert st["ok"] and st["snapshots"][0]["date"] == today.name and st["dir"] == str(bk)


def test_snapshots_older_than_30_days_go(homes):
    app, server, bk = homes
    old = bk / "daily" / (dt.date.today() - dt.timedelta(days=31)).isoformat()
    keep = bk / "daily" / (dt.date.today() - dt.timedelta(days=29)).isoformat()
    for f in (old, keep):
        f.mkdir(parents=True)
        (f / "manifest.json").write_text(json.dumps({"at": 0, "files": {}}))
    backup.run()
    assert not old.exists() and keep.exists()


def test_a_restore_puts_everything_back_and_sets_the_current_data_aside(homes):
    app, server, bk = homes
    d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}])
    backup.run()
    (server / "kestrel.db").unlink()  # lost
    (server / "blobs" / "profile-1.bin").unlink()
    with connect(app / "documents.db") as c:
        c.execute("DELETE FROM documents")  # a mistake
    r = backup.restore("live")
    assert {"server", "documents", "server-blobs", "config.json"} <= set(r["restored"])
    assert rows(server / "kestrel.db", "SELECT name FROM clients") == [("Ishit",)]
    assert (server / "blobs" / "profile-1.bin").exists() and d.records().list("Chitra")[0]["number"] == "36916"
    assert rows(Path(r["set_aside"]) / "documents.db", "SELECT count(*) FROM documents") == [(0,)]  # the restore can be undone
    with pytest.raises(ValueError, match="no backup called"):
        backup.restore("1999-01-01")


def test_a_lost_pdf_file_comes_back_from_the_database(homes):
    app, *_ = homes
    a = d.make_invoice("Chitra", [{"description": "Pilot", "rate": 3000}])
    Path(a["path"]).unlink()
    d.records().ensure_file(a["id"])
    assert Path(a["path"]).read_bytes()[:5] == b"%PDF-"


def test_billing_lives_in_the_database_and_an_old_billing_json_moves_in(homes):
    app, *_ = homes
    (app / "billing.json").write_text(json.dumps({"phone": "+91 1", "tax_rate": 18}))
    assert d.billing()["phone"] == "+91 1" and "tax_rate" not in d.billing()  # GST settings aren't carried over
    assert not (app / "billing.json").exists() and (app / "billing.json.moved-into-documents-db").exists()
    d.set_billing({"email": "x@y"})
    assert rows(app / "documents.db", "SELECT key FROM billing ORDER BY key") == [("email",), ("phone",)]


def test_the_command_line_still_builds_with_backups_next_to_the_team_backup():
    from kestrel.cli import build_parser
    ap = build_parser()  # two commands with one name crash every `kestrel` start, the app and server included
    assert ap.parse_args(["backups", "restore", "live"]).which == "live"
    assert ap.parse_args(["backups", "status"]).action == "status"
