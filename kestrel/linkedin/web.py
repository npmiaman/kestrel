"""Live dashboard: http://127.0.0.1:8787 (only reachable from this Mac)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def state(home: Path, db_name: str) -> dict:
    db = sqlite3.connect(f"file:{home / db_name}?mode=ro", uri=True, timeout=2)
    try:
        start = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        rows = db.execute("select at,account,kind,name,text,extra from events order by at desc limit 250").fetchall()
        events = [{"at": r[0], "account": r[1], "kind": r[2], "name": r[3], "text": r[4], "extra": json.loads(r[5] or "{}")} for r in rows]
        counts = {}
        for kind, extra in db.execute("select kind,extra from events where at>=?", (start,)).fetchall():
            if kind == "reply":
                kind = "reply_in" if '"triage"' in (extra or "") else "reply_out"
            counts[kind] = counts.get(kind, 0) + 1
        kv = dict(db.execute("select k,v from kv where k in ('jobs','job_running','waiting_lists')").fetchall())
    finally:
        db.close()
    log = (home / "logs" / "agent.log")
    tail = log.read_text(errors="ignore").splitlines()[-80:] if log.exists() else []
    lists = sorted(((p.stat().st_mtime, p.name) for p in (home / "lists" / "sent").glob("*.xlsx")), reverse=True)[:40] \
        if (home / "lists" / "sent").exists() else []
    return {"now": _read(home / "now.json", {}), "status": _read(home / "status.json", {}), "counts": counts, "events": events,
            "jobs": json.loads(kv.get("jobs") or "[]"), "running": json.loads(kv.get("job_running") or "null"), "waiting": json.loads(kv.get("waiting_lists") or "[]"),
            "log": tail, "lists": [{"at": t, "name": n} for t, n in lists], "server_time": time.time()}


def start(home: Path, db_name: str, port: int = 8787) -> None:
    page = (Path(__file__).with_name("dashboard.html")).read_bytes()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/":
                return self._send(200, page, "text/html; charset=utf-8")
            if u.path == "/api/state":
                try:
                    return self._send(200, json.dumps(state(home, db_name), ensure_ascii=False).encode(), "application/json")
                except Exception as e:
                    return self._send(500, json.dumps({"error": str(e)}).encode(), "application/json")
            if u.path == "/file":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                base = (home / "lists" / "sent").resolve()
                f = (base / name).resolve()
                if f.parent == base and f.suffix == ".xlsx" and f.exists():
                    return self._send(200, f.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      {"Content-Disposition": f'attachment; filename="{f.name}"'})
            self._send(404, b"not found", "text/plain")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
