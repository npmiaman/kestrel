"""Desktop app: local web UI + local automation API, bound to 127.0.0.1 only.

* /api/*  - the UI's own API (needs the X-Kestrel header, which other websites can't send).
* /v1/*   - automation API for scripts (needs the API key from `kestrel apikey`).

Each launched profile runs as its own `kestrel run` subprocess so a browser crash never
takes the app down. Stopping sends SIGINT, which closes the browser and syncs.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from .cli import BadInput, parse_proxy, parse_proxy_line, proxy_url
from . import control
from .client import Client, KestrelError, load_config, save_config

UI = Path(__file__).with_name("ui.html")
WEB = Path(__file__).with_name("web_ui")  # the Next.js app (a static export): `npm run build` in web/ copies it here


def api_key() -> str:
    cfg = load_config()
    if not cfg.get("api_key"):
        cfg["api_key"] = "kestrel_" + secrets.token_urlsafe(24)
        save_config(cfg)
    return cfg["api_key"]


def self_cmd(*args: str) -> list[str]:
    """Command that runs this program's CLI, for both source installs and frozen desktop builds."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "kestrel.cli", *args]


def browser_installed() -> bool:
    try:
        from camoufox.pkgman import installed_verstr
        installed_verstr()
        return True
    except Exception:
        return False


class Jobs:
    """Local subprocesses: profile runs and the one-off browser download."""

    def __init__(self):
        self.procs: dict[str, subprocess.Popen] = {}
        self.logs: dict[str, deque] = {}

    def start(self, key: str, args: list[str]) -> None:
        if key in self.procs and self.procs[key].poll() is None:
            raise HTTPException(409, "already running on this machine")
        if key.startswith("run-"):  # a browser: the plan's allowance counts the ones running now
            from . import allowance
            running = sum(1 for k, q in self.procs.items() if k.startswith("run-") and k != key and q.poll() is None)
            if (why := allowance.refusal("running", running)):
                raise HTTPException(403, why)
        p = subprocess.Popen(self_cmd(*args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                             start_new_session=True)  # own process group: our SIGINT reaches only it
        self.procs[key] = p
        log = self.logs[key] = deque(maxlen=50)

        def pump():
            for line in p.stdout:
                if "LeakWarning" not in line and "i_know_what_im_doing" not in line:
                    log.append(line.rstrip())
            log.append(f"exited ({p.wait()})")

        threading.Thread(target=pump, daemon=True).start()

    def stop(self, key: str) -> None:
        p = self.procs.get(key)
        if not p or p.poll() is not None:
            raise HTTPException(404, "not running on this machine")
        if key.startswith("run-"):
            from .engine import request_stop
            request_stop(int(key[4:]))  # run loop sees it, closes the browser, syncs, exits
        else:
            p.send_signal(signal.SIGTERM)

    def alive(self, key: str) -> bool:
        p = self.procs.get(key)
        return bool(p and p.poll() is None)

    def state(self) -> dict:
        return {k: {"alive": p.poll() is None, "log": list(self.logs.get(k, []))[-6:]} for k, p in self.procs.items()}


class LoginIn(BaseModel):
    server: str
    email: str
    password: str
    signup: bool = False
    name: str = ""
    invite: Optional[str] = None
    ca: Optional[str] = None


class NewProfile(BaseModel):
    name: str
    os: Optional[str] = None  # default: this machine's OS
    proxy: str = ""
    start_url: str = ""
    notes: str = ""
    tags: list[str] = []
    canvas: Optional[str] = None  # default: real on this machine's OS, else noise
    proxy_name: str = ""
    client_id: Optional[int] = None  # the client this browser session works for; such a session must have a proxy


class BulkIn(BaseModel):
    count: int
    name: str = "Profile {n}"
    os: Optional[str] = None
    proxies: list[str] = []
    tags: list[str] = []
    start_url: str = ""
    canvas: Optional[str] = None


class EditProfile(BaseModel):
    name: Optional[str] = None
    proxy: Optional[str] = None  # "" clears
    proxy_name: Optional[str] = None  # a label for the proxy, so lists never need to show its address
    start_url: Optional[str] = None
    notes: Optional[str] = None
    canvas: Optional[str] = None
    tags: Optional[list[str]] = None  # None leaves them as they are
    client_id: Optional[int] = None  # move to this client; 0 takes it out of its client


class ClientIn(BaseModel):
    name: str
    notes: str = ""


class ClientBulkIn(BaseModel):
    proxies: str  # a provider's list: one proxy per line, one browser session per proxy
    name: str = ""  # "{n}" = the session's number; default "<client> {n}"
    proxy_name: str = ""  # label for the proxies, e.g. "US residential"; numbered like the sessions


class ClientEdit(BaseModel):
    name: Optional[str] = None
    notes: Optional[str] = None
    sheet_url: Optional[str] = None
    poc_name: Optional[str] = None
    poc_email: Optional[str] = None


NEEDS_PROXY = "Every browser session for a client needs its own proxy, so the client's accounts never share your IP."


class TemplateIn(BaseModel):
    name: str
    os: str = "windows"
    proxy: str = ""
    start_url: str = ""
    tags: list[str] = []
    canvas: str = "noise"


def todo_state(t: dict, now: Optional[float] = None) -> str:
    """Where a to-do stands today, in this computer's time: needs_how (nobody has said how to do it yet: the agent leaves it alone),
    unscheduled (no daily/weekly/once yet), due, or done (today for daily, this week (from Monday) for weekly, ever for once)."""
    import datetime as _dt
    import time as _time
    now = now if now is not None else _time.time()
    if not (t.get("how") or "").strip():
        return "needs_how"
    every, done = t.get("every") or "", t.get("done_at") or 0
    if not every:
        return "unscheduled"
    today = _dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    since = {"daily": today.timestamp(), "weekly": (today - _dt.timedelta(days=today.weekday())).timestamp(), "once": 0.0}[every]
    return "done" if done and done >= since else "due"


def reddit_signed_in(data_dir: Path) -> Optional[bool]:
    """Is this account's browser signed in to Reddit? Read straight from its saved Firefox cookie store, without opening a browser.
    True/False, or None when this computer has no copy of the account's browser data (or it can't be read).
    Only `reddit_session` counts: Reddit also sets token_v2/loid for logged-out visitors."""
    import sqlite3
    import time
    db = Path(data_dir) / "cookies.sqlite"
    if not db.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)  # immutable: readable even while the browser holds a lock
        try:
            row = con.execute(
                "SELECT 1 FROM moz_cookies WHERE (host = 'reddit.com' OR host LIKE '%.reddit.com') AND name = 'reddit_session' "
                "AND (CASE WHEN expiry > 100000000000 THEN expiry / 1000 ELSE expiry END) > ? LIMIT 1", (time.time(),)).fetchone()
        finally:
            con.close()
        return row is not None
    except sqlite3.Error:
        return None


def make_app() -> FastAPI:
    app = FastAPI()
    jobs = Jobs()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "bad host"}, 403)
        path = request.url.path
        if path.startswith("/api/") and request.headers.get("x-kestrel") != "1":
            return JSONResponse({"detail": "missing X-Kestrel header"}, 403)
        if path.startswith("/v1/"):
            k = request.headers.get("x-api-key") or request.headers.get("authorization", "").removeprefix("Bearer ")
            if not k or not secrets.compare_digest(k, api_key()):
                return JSONResponse({"detail": "bad API key (see `kestrel apikey`)"}, 401)
        try:
            return await call_next(request)
        except KestrelError as e:
            return JSONResponse({"detail": e.detail}, e.status)
        except BadInput as e:
            return JSONResponse({"detail": str(e)}, 400)

    def client() -> Client:
        c = Client(persist=True)
        if not c.token:
            raise HTTPException(401, "not signed in")
        return c

    def team(c: Client) -> int:
        cfg = load_config()
        ids = [t["id"] for t in c.me()["teams"]]
        if cfg.get("team") not in ids:
            if not ids:
                raise HTTPException(400, "no team")
            cfg["team"] = ids[0]
            save_config(cfg)
        return cfg["team"]

    def set_team(tid: int) -> None:
        cfg = load_config()
        cfg["team"] = tid
        save_config(cfg)

    def reddit_start(url: str | None) -> str:
        from .reddit_only import check_start_url
        try:
            return check_start_url(url)
        except ValueError as e:
            raise BadInput(str(e))

    def new_profile(c: Client, tid: int, body: NewProfile) -> dict:
        from . import extension
        from .engine import default_canvas, host_os, new_fingerprint
        extension.require()  # a profile can't be created before the Kestrel extension is installed
        body.start_url = reddit_start(body.start_url)
        os_name = body.os or host_os()
        proxy = parse_proxy(body.proxy or None)
        if body.client_id and not proxy:
            raise BadInput(NEEDS_PROXY)
        if proxy and body.proxy_name.strip():
            proxy["name"] = body.proxy_name.strip()[:60]  # kept inside the encrypted proxy; the launcher only passes server/user/password
        return c.create_profile(tid, name=body.name, os=os_name, proxy=proxy, client_id=body.client_id or None,
                                start_url=body.start_url, notes=body.notes, tags=body.tags,
                                canvas=body.canvas or default_canvas(os_name), fingerprint=new_fingerprint(os_name))

    def bulk(c: Client, tid: int, body: BulkIn) -> list:
        from . import extension
        from .engine import bulk_create
        extension.require()
        body.start_url = reddit_start(body.start_url)
        proxies = [parse_proxy(p) for p in body.proxies if p.strip()] or None
        from .engine import default_canvas, host_os
        os_name = body.os or host_os()
        return bulk_create(c, tid, body.count, name=body.name, os_name=os_name, proxies=proxies, tags=body.tags,
                           start_url=body.start_url, canvas=body.canvas or default_canvas(os_name))

    def patch(c: Client, pid: int, body: EditProfile) -> dict:
        if body.start_url is not None:
            body.start_url = reddit_start(body.start_url)
        f: dict[str, Any] = {k: v for k, v in dict(name=body.name, start_url=body.start_url, notes=body.notes,
                                                   canvas=body.canvas).items() if v is not None}
        if body.tags is not None:
            f["tags"] = list(dict.fromkeys(t.strip() for t in body.tags if t.strip()))
        label = body.proxy_name.strip()[:60] if body.proxy_name is not None else None
        if body.client_id is not None or (body.proxy is not None and not body.proxy.strip()):
            cur_p = c.profile(pid)
            in_client = body.client_id if body.client_id is not None else cur_p.get("client_id")
            has_proxy = bool(body.proxy.strip()) if body.proxy is not None else bool(cur_p.get("proxy"))
            if in_client and not has_proxy:  # a client's session never runs on this computer's own IP
                raise BadInput(NEEDS_PROXY if body.proxy is not None else
                               f"{cur_p['name']} has no proxy. Add one before moving it to a client.")
            if body.client_id is not None:
                if body.client_id:
                    f["client_id"] = body.client_id
                else:
                    f["clear_client"] = True
        if body.proxy is not None:
            if body.proxy.strip():
                f["proxy"] = parse_proxy(body.proxy)
                if label is None:  # a new address keeps the old label unless one is given
                    label = ((c.profile(pid).get("proxy") or {}).get("name") or "")
                if label:
                    f["proxy"]["name"] = label
            else:
                f["clear_proxy"] = True
        elif label is not None:  # renaming the proxy only: keep its address
            cur = dict(c.profile(pid).get("proxy") or {})
            if cur:
                if label:
                    cur["name"] = label
                else:
                    cur.pop("name", None)
                f["proxy"] = cur
        return c.patch_profile(pid, **f)

    reddit_users: dict[int, tuple[float, dict]] = {}  # team -> (when fetched, {profile id: Reddit username the agent registered})

    def registered_users(c: Client, tid: int) -> dict:
        import time
        hit = reddit_users.get(tid)
        if hit and time.time() - hit[0] < 30:  # the page polls every 3s; this changes rarely
            return hit[1]
        try:
            m = {a["profile_id"]: a["username"] for a in c.kestrel_accounts(tid) if a.get("profile_id")}
        except KestrelError:
            m = hit[1] if hit else {}
        reddit_users[tid] = (time.time(), m)
        return m

    def with_local(ps: list, users: Optional[dict] = None) -> list:
        from . import engine
        for p in ps:
            p["running_here"] = jobs.alive(f"run-{p['id']}")
            p["reddit"] = {"signed_in": reddit_signed_in(engine.PROFILES / str(p["id"]) / "data"), "user": (users or {}).get(p["id"])}
        return ps

    # ------------------------------------------------------------ UI
    @app.get("/", response_class=HTMLResponse)
    def index():
        page = WEB / "index.html"  # the new UI when it has been built; the classic page otherwise
        return (page if page.exists() else UI).read_text(encoding="utf-8")

    @app.get("/legacy", response_class=HTMLResponse)
    @app.get("/legacy/", response_class=HTMLResponse)
    def legacy():
        return UI.read_text(encoding="utf-8")

    @app.get("/api/state")
    def state():
        cfg = load_config()
        from .engine import host_os
        live = jobs.state()
        for k, v in live.items():  # a running profile has a control channel: show its Kestrel agent's status
            v["kestrel"] = None
            if k.startswith("run-") and v["alive"]:
                try:
                    v["kestrel"] = control.request(int(k[4:]), "GET", "/kestrel/status", timeout=1)
                except KestrelError:
                    pass  # still starting up, or already closing
        base = {"server": cfg.get("server"), "browser": browser_installed(), "jobs": live, "host_os": host_os()}
        if not cfg.get("token"):
            return {**base, "signed_in": False}
        c = Client(persist=True)
        try:
            me = c.me()
        except KestrelError as e:
            if e.status == 401:
                return {**base, "signed_in": False}
            raise
        out: dict[str, Any] = {**base, "signed_in": True, "server": c.server, "me": me, "device": c.device}
        if me["teams"]:
            tid = team(c)
            out.update(team=tid, role=next(t["role"] for t in me["teams"] if t["id"] == tid),
                       has_key=tid in c.keys or _try_key(c, tid))
            if out["has_key"]:
                out.update(profiles=with_local(c.profiles(tid), registered_users(c, tid)), clients=c.clients(tid), members=c.members(tid),
                           templates=c.templates(tid), runners=[{"id": r["id"], "name": r["name"], "url": r["url"]}
                                                                for r in c.runners(tid)])
        return out

    def probe_server(server: Optional[str], ca: Optional[str] = None) -> dict:
        """Is `server` (or the saved one) a reachable Kestrel server, and does it have accounts yet? Raises HTTPException with a
        sentence a person can act on: never a stack trace, never someone else's HTML page."""
        import re

        import httpx
        cfg = load_config()
        url = ((server or "").strip() or cfg.get("server") or "http://127.0.0.1:4500").rstrip("/")
        if not re.match(r"^https?://[^\s/:]+(:\d+)?(/\S*)?$", url):
            raise HTTPException(400, "That isn't a valid server address. It should look like https://kestrel.yourcompany.com.")
        verify: Any = ca or cfg.get("ca") or True
        unreachable = "Couldn't reach that server. Check the address and that the server is running."
        not_kestrel = "That address doesn't look like a Kestrel server. Check it with whoever runs your team's server."
        try:
            r = httpx.get(url + "/auth/status", timeout=8, verify=verify)
            if r.status_code == 404:  # an older Kestrel server without /auth/status
                h = httpx.get(url + "/health", timeout=8, verify=verify)
                if h.headers.get("content-type", "").startswith("application/json") and h.json().get("ok"):
                    return {"server": url, "accounts": None}
                raise HTTPException(502, not_kestrel)
        except httpx.HTTPError:
            raise HTTPException(502, unreachable)
        try:
            j = r.json()
        except ValueError:
            raise HTTPException(502, not_kestrel)
        if not isinstance(j, dict) or "accounts" not in j:
            raise HTTPException(502, not_kestrel)
        return {"server": url, "accounts": bool(j["accounts"])}

    @app.get("/api/auth/status")
    def auth_status(server: Optional[str] = None):
        """For the sign-in page: open on "create the first account" for a new server; explain a bad address in plain words."""
        try:
            return {"reachable": True, **probe_server(server)}
        except HTTPException as e:
            cfg = load_config()
            return {"reachable": False, "error": e.detail, "server": ((server or "").strip() or cfg.get("server") or "")}

    @app.post("/api/login")
    def login(body: LoginIn):
        ca = None
        if body.ca and body.ca.strip():
            from .client import HOME
            HOME.mkdir(parents=True, exist_ok=True)
            ca = str(HOME / "server-ca.pem")
            Path(ca).write_text(body.ca.strip() + "\n")
        probe_server(body.server, ca)  # a wrong address fails here, with a plain reason
        c = Client(server=body.server, token="", persist=True, ca=ca)
        out = c.register(body.email, body.password, body.name, body.invite or None) if body.signup \
            else c.login(body.email, body.password)
        cfg = load_config()
        cfg["team"] = out.get("team_id")
        save_config(cfg)
        return {"ok": True}

    @app.patch("/api/me")
    def set_my_name(body: dict):
        return client().set_name(str(body.get("name") or ""))

    @app.post("/api/logout")
    def logout():
        cfg = load_config()
        for k in ("token", "vault_key", "keys"):
            cfg.pop(k, None)
        save_config(cfg)
        return {"ok": True}

    @app.post("/api/teams")
    def new_team(body: dict):
        c = client()
        t = c.create_team(body["name"])
        set_team(t["id"])
        # One browser profile to start with, so first run is "sign in to Reddit", not a form. Only one: more is the user's choice.
        # Without the Kestrel extension no profile can be created yet, so the team starts empty and "Add an account" asks to install it first.
        from . import extension
        if not extension.gate_on() or extension.status()["installed"]:
            new_profile(c, t["id"], NewProfile(name="My Reddit account", start_url="https://www.reddit.com/login"))
        return t

    @app.post("/api/team/{tid}")
    def use_team(tid: int):
        set_team(tid)
        return {"ok": True}

    @app.post("/api/join")
    def join(body: dict):
        c = client()
        code = str(body.get("code") or "").strip()
        try:
            out = c.accept(code)
        except KestrelError as e:
            if e.status != 409:
                raise
            out = _adopt_key(c, code)  # already a member, but this device has no key: the code is used for its key part
        set_team(out["team_id"])
        return out

    def _adopt_key(c: Client, code: str) -> dict:
        from .client import _split_invite
        try:
            _, key = _split_invite(code)
        except Exception:
            key = None
        if not key:
            raise HTTPException(400, "That code has no key part. Paste the whole invite code.")
        tid = team(c)
        if _try_key(c, tid):
            return {"team_id": tid, "role": None}
        epoch = next(t["key_epoch"] for t in c.me()["teams"] if t["id"] == tid)
        from . import crypto
        ps = c.j("GET", f"/teams/{tid}/profiles")
        # Decrypting one of the team's accounts proves the key is this team's. A member who can see no accounts has nothing to
        # check against; a wrong key then only means their accounts still won't open, and a new code fixes it.
        if ps:
            fp = c.j("GET", f"/profiles/{ps[0]['id']}/launch").get("fingerprint")
            try:
                crypto.dec_text(key, fp, f"fp:{tid}")
            except Exception:
                raise HTTPException(400, "That code's key doesn't unlock this team's accounts. Ask for a new invite code.")
        c._store_key(tid, key, epoch)
        return {"team_id": tid, "role": None}

    @app.get("/api/extension")
    def ext_status():
        from . import extension
        return extension.status()

    @app.post("/api/extension/install")
    def ext_install():
        from . import extension
        return extension.install()

    @app.get("/v1/extension")
    def v1_ext_status():
        from . import extension
        return extension.status()

    @app.post("/v1/extension/install")
    def v1_ext_install():
        from . import extension
        return extension.install()

    # ------------------------------------------------------------ clients (an agency's customers; each has browser sessions)
    @app.post("/api/clients")
    def new_client(body: ClientIn):
        c = client()
        return c.create_client(team(c), body.name.strip(), body.notes)

    @app.patch("/api/clients/{cid}")
    def edit_client(cid: int, body: ClientEdit):
        return client().patch_client(cid, **{k: v for k, v in body.model_dump().items() if v is not None})

    @app.delete("/api/clients/{cid}")
    def remove_client(cid: int):
        return client().delete_client(cid)

    MAX_BULK = 100

    def client_bulk(c: Client, tid: int, cid: int, body: ClientBulkIn) -> dict:
        """Several browser sessions for one client from a list of proxies: one session per proxy, never two on one proxy.
        Every line is checked before anything is created, so a bad list creates nothing."""
        from . import extension
        from .engine import bulk_create, default_canvas, host_os
        extension.require()
        cl = next((x for x in c.clients(tid) if x["id"] == cid), None)
        if cl is None:
            raise HTTPException(404, "client not found")
        lines = [(i, l.strip()) for i, l in enumerate(body.proxies.splitlines(), 1) if l.strip() and not l.strip().startswith("#")]
        if not lines:
            raise BadInput("Paste at least one proxy, one per line.")
        if len(lines) > MAX_BULK:
            raise BadInput(f"That's {len(lines)} proxies; add at most {MAX_BULK} sessions at a time.")
        key = lambda p: (p["server"].split("://", 1)[1].lower(), p.get("username") or "")  # same exit, whatever the scheme
        taken = {key(p["proxy"]): p["name"] for p in c.profiles(tid) if isinstance(p.get("proxy"), dict) and p["proxy"].get("server", "").count("://")}
        problems, parsed, seen = [], [], {}
        for n, line in lines:
            try:
                px = parse_proxy_line(line)
            except BadInput as e:
                problems.append(f"Line {n}: {e}")
                continue
            k = key(px)
            if k in seen:
                problems.append(f"Line {n} repeats line {seen[k]}: each session needs its own proxy.")
            elif k in taken:
                problems.append(f"Line {n} is already the proxy of {taken[k]}: sessions on one proxy get linked by Reddit.")
            seen.setdefault(k, n)
            parsed.append(px)
        if problems:
            raise BadInput(" ".join(problems[:6]) + (f" (and {len(problems) - 6} more)" if len(problems) > 6 else ""))
        mine = [p for p in c.profiles(tid) if p.get("client_id") == cid]
        pattern = (body.name.strip() or f"{cl['name']} {{n}}")[:80]
        if "{n}" not in pattern:
            pattern += " {n}"
        label = body.proxy_name.strip()[:50]
        start = len(mine) + 1
        if label:
            for i, px in enumerate(parsed):
                px["name"] = f"{label} {start + i}"
        os_name = host_os()
        made = bulk_create(c, tid, len(parsed), name=pattern, os_name=os_name, proxies=parsed, start_n=start,
                           start_url="https://www.reddit.com/login", canvas=default_canvas(os_name), client_id=cid)
        return {"created": len(made), "sessions": [{"id": p["id"], "name": p["name"]} for p in made]}

    @app.post("/api/clients/{cid}/sessions")
    def bulk_sessions(cid: int, body: ClientBulkIn):
        c = client()
        return client_bulk(c, team(c), cid, body)

    @app.post("/v1/clients/{cid}/sessions")
    def v1_bulk_sessions(cid: int, body: ClientBulkIn):
        c = client()
        return client_bulk(c, team(c), cid, body)

    # ---- the to-do list (the team's recurring operations), for the VS Code panel and Claude
    def todos_now(c: Client, tid: int) -> list:
        return [dict(t, state=todo_state(t)) for t in c.todos(tid)]

    @app.get("/v1/todos")
    def v1_todos():
        c = client()
        return todos_now(c, team(c))

    @app.post("/v1/todos")
    def v1_add_todo(body: dict):
        c = client()
        title = str(body.get("title") or "").strip()
        if not title:
            raise BadInput("Give the to-do a name.")
        t = c.add_todo(team(c), title, str(body.get("how") or ""), str(body.get("every") or ""), body.get("client_id") or None)
        return dict(t, state=todo_state(t))

    @app.patch("/v1/todos/{xid}")
    def v1_edit_todo(xid: int, body: dict):
        keep = {k: body[k] for k in ("title", "how", "every", "client_id", "clear_client", "done", "note") if k in body}
        t = client().edit_todo(xid, **keep)
        return dict(t, state=todo_state(t))

    @app.delete("/v1/todos/{xid}")
    def v1_delete_todo(xid: int):
        return client().delete_todo(xid)

    def documents_total() -> int:
        try:
            from . import documents
            with documents.records().con() as con:
                return con.execute("SELECT COUNT(*) FROM documents WHERE status<>'deleted'").fetchone()[0]
        except Exception:
            return 0

    def recent_documents() -> list:
        try:
            from . import documents
            link_documents()
            return [{k: d[k] for k in ("id", "kind", "number", "client", "client_id", "date", "amount", "currency", "status")}
                    | {"missing": len(d["missing"]), "name": d["data"].get("name") or ""}
                    for d in documents.records().list()[:6]]
        except Exception:  # documents never break the Home view
            return []

    def linkedin_now() -> dict | None:
        try:
            from .linkedin import manage
            if not manage.cfg_path().exists():
                return None
            return manage.overview(72)
        except Exception as e:  # the LinkedIn agent never breaks the Home view
            return {"error": str(e)[:200]}

    # ---- the VS Code panel's Home: everything at a glance in one call
    @app.get("/v1/dashboard")
    def v1_dashboard():
        import time as _time
        from . import allowance
        from .shared import KINDS
        c = client()
        tid = team(c)
        ps = with_host(with_local(c.profiles(tid)))
        summary = c.kestrel_summary(tid, 1)
        act = c.kestrel_activity(tid, after=_time.time() - 86400, limit=40)
        doing = {w["profile_id"]: w["doing"] for w in act["working"]}
        today_by = {r["profile_id"]: r for r in summary.get("by_profile") or []}

        def session(p: dict) -> dict:
            t = today_by.get(p["id"]) or {}
            return {"id": p["id"], "name": p["name"], "open_here": bool(p.get("running_here")),
                    "in_use_by": (p.get("running") or {}).get("by") if p.get("running") and not p.get("running_here") else None,
                    "proxy": bool(p.get("proxy_host")), "proxy_name": (p.get("proxy") or {}).get("name") or None,
                    "doing": doing.get(p["id"]) or "", "today": {k: t.get(k, 0) for k in ("dms", "comments", "posts", "replies")},
                    "reddit": (p.get("reddit") or {}).get("signed_in")}

        clients = []
        for cl in c.clients(tid):
            mine = [session(p) for p in ps if p.get("client_id") == cl["id"]]
            clients.append({"id": cl["id"], "name": cl["name"], "notes": cl.get("notes") or "", "has_setup": bool(cl.get("setup_version")),
                            "sheet_url": cl.get("sheet_url") or "", "poc_name": cl.get("poc_name") or "", "poc_email": cl.get("poc_email") or "",
                            "sessions": mine, "open": sum(s["open_here"] for s in mine), "working": sum(bool(s["doing"]) for s in mine),
                            "today": {k: sum(s["today"][k] for s in mine) for k in ("dms", "comments", "posts", "replies")}})
        lim, used = summary.get("limits") or {}, summary.get("last_24h") or {}
        return {"clients": clients, "unfiled": [session(p) for p in ps if not p.get("client_id")],
                "today": {k: (summary.get("by_kind") or {}).get(k, 0) for k in ("dm", "comment", "post", "reply", "upvote", "lead")},
                "limits": {k: {"used": used.get(k, 0), "cap": lim.get(key)} for k, key in KINDS.items()},
                "stuck": summary.get("stuck_claims", 0), "open_now": sum(1 for p in ps if p.get("running_here")),
                "max_open": allowance.browsers(), "working": act["working"], "recent": act["events"][:15], "at": act["now"],
                "todos": todos_now(c, tid), "documents": recent_documents(), "documents_total": documents_total(),
                "linkedin": linkedin_now()}

    # ---- live team activity, for the VS Code panel and Claude's tools
    @app.get("/v1/activity")
    def v1_activity(after: float = 0, client_id: int = 0, limit: int = 200):
        c = client()
        return c.kestrel_activity(team(c), after=after, client_id=client_id, limit=limit)

    @app.post("/v1/seen")
    def v1_seen(body: dict):
        c = client()
        kind = str(body.get("kind") or "")
        if kind not in ("dm", "lead", "reply", "comment", "upvote", "post"):
            raise BadInput("kind must be dm, lead, reply, comment, upvote or post")
        targets = [str(t) for t in (body.get("targets") or [])][:500]
        return c.kestrel_seen(team(c), kind, targets) if targets else {"seen": {}}

    # ---- invoices and agreements (documents.py): PDFs in ~/.kestrel-app/documents/, recorded in documents.db
    def doc_out(d: dict) -> dict:
        from . import documents
        documents.records().ensure_file(d["id"])  # a lost PDF file comes back from the database
        pages = [str(p) for p in documents.preview(d["path"])] if Path(d["path"]).exists() else []
        return {"id": d["id"], "kind": d["kind"], "number": d["number"], "name": d["data"].get("name") or "", "client": d["client"], "client_id": d.get("client_id"), "date": d["date"], "amount": d["amount"],
                "currency": d["currency"], "status": d["status"], "pdf": d["path"], "file_name": Path(d["path"]).name,
                "preview": pages, "missing": d["missing"], "data": d["data"]}

    def doc_client(body: dict) -> dict:
        """Every document belongs to one of your Kestrel clients: by client_id, or by the client's name. Anyone else is refused."""
        c = client()
        cs = c.clients(team(c))
        want_id, want = body.get("client_id"), str(body.get("client") or "").strip()
        hit = [x for x in cs if want_id is not None and str(x["id"]) == str(want_id)] or \
            [x for x in cs if want and x["name"].strip().lower() == want.lower()]
        if not hit:
            names = ", ".join(x["name"] for x in cs) or "none yet"
            raise BadInput(f"{want or want_id or 'That'} isn't one of your clients yet, and every document belongs to a client. "
                           f"Add them first (Home, Clients, New client), then make it. Your clients: {names}.")
        return dict(body, client=hit[0]["name"], client_id=hit[0]["id"])

    def link_documents() -> None:
        try:
            from . import documents
            c = client()
            documents.records().link(c.clients(team(c)))
        except Exception:  # signed out or the server is down: try again next time
            pass

    def doc_call(fn, body: dict):
        body = doc_client(body)
        try:
            return doc_out(fn(**body))
        except (TypeError, ValueError) as e:
            raise BadInput(str(e))

    @app.get("/v1/billing")
    def v1_billing():
        from . import documents
        b = documents.billing()
        return {"details": b, "fields": documents.BILLING_FIELDS, "missing": [k for k in documents.BILLING_FIELDS if b.get(k) in (None, "")]}

    @app.put("/v1/billing")
    def v1_set_billing(body: dict):
        from . import documents
        try:
            documents.set_billing(body)
        except ValueError as e:
            raise BadInput(str(e))
        return v1_billing()

    @app.post("/v1/documents/invoice")
    def v1_invoice(body: dict):
        from . import documents
        return doc_call(documents.make_invoice, body)

    @app.post("/v1/documents/agreement")
    def v1_agreement(body: dict):
        from . import documents
        return doc_call(documents.make_agreement, body)

    @app.get("/v1/documents")
    def v1_documents(client: str = "", kind: str = "", limit: int = 50, client_id: int = 0):
        from . import documents
        link_documents()
        return [{k: d[k] for k in ("id", "kind", "number", "client", "client_id", "date", "amount", "currency", "status", "path", "missing")}
                | {"name": d["data"].get("name") or "", "file_name": Path(d["path"]).name}
                for d in documents.records().list(client, kind, client_id or None)[:max(1, min(limit, 500))]]

    @app.get("/v1/documents/trash")
    def v1_trash():
        from . import documents
        return [{k: d[k] for k in ("id", "kind", "number", "client", "date", "amount", "currency")} | {"file_name": Path(d["path"]).name,
                "was": d["data"].get("_status_before_delete") or "draft"} for d in documents.records().trash()]

    @app.delete("/v1/documents/trash")
    def v1_empty_trash():
        from . import documents
        return documents.records().empty_trash()

    @app.get("/v1/documents/{did}")
    def v1_document(did: int):
        from . import documents
        d = documents.records().get(did)
        if not d:
            raise HTTPException(404, "no such document")
        return doc_out(d)

    @app.delete("/v1/documents/{did}")
    def v1_delete_document(did: int, forever: int = 0):
        from . import documents
        try:
            return documents.records().delete(did, forever=bool(forever))
        except ValueError:
            raise HTTPException(404, "no such document")

    @app.post("/v1/documents/{did}/restore")
    def v1_restore_document(did: int):
        from . import documents
        try:
            return doc_out(documents.records().restore(did))
        except ValueError as e:
            raise HTTPException(404, str(e))

    @app.delete("/v1/documents/{did}/file")
    def v1_erase_document(did: int):
        from . import documents
        try:
            return documents.records().erase(did)
        except ValueError as e:
            raise HTTPException(404, str(e))

    @app.patch("/v1/documents/{did}")
    def v1_document_status(did: int, body: dict):
        from . import documents
        try:  # {"status": ...} marks it; {"name": ...} renames it (and its PDF file)
            d = documents.records().rename(did, str(body["name"])) if "name" in body else None
            if body.get("status") or d is None:
                d = documents.records().set_status(did, str(body.get("status") or ""))
            return doc_out(d)
        except ValueError as e:
            raise BadInput(str(e))

    # ---- backups (backup.py): every database, copied every few minutes and once a day, outside Kestrel's own folders
    @app.get("/v1/backups")
    def v1_backups():
        from . import backup
        return backup.status()

    @app.post("/v1/backups/now")
    def v1_backup_now():
        from . import backup
        backup.run(force_snapshot=True)
        return backup.status()

    @app.post("/v1/backups/reveal")
    def v1_backup_reveal():
        from . import backup
        backup.backup_dir().mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["open", str(backup.backup_dir())])
        return {"ok": True}

    # ---- who the chat is talking to: the signed-in person and their business (name and team only, nothing secret)
    @app.get("/v1/whoami")
    def v1_whoami():
        from . import documents
        c = client()
        me = c.me()
        tid = team(c)
        tname = next((t.get("name") for t in me.get("teams") or [] if t.get("id") == tid), "") or ""
        return {"name": me.get("name") or "", "team": tname, "business": documents.billing().get("name") or tname}

    # ---- the VS Code panel's chats, kept in ~/.kestrel-app/chats.db (see chats.py)
    @app.get("/v1/chats")
    def v1_chats(all: int = 0):
        from . import chats
        return chats.db().index(include_deleted=bool(all))

    @app.get("/v1/chats/{cid}")
    def v1_chat(cid: str):
        from . import chats
        c = chats.db().get(cid)
        if c is None:
            raise HTTPException(404, "no such chat")
        return c

    @app.put("/v1/chats/{cid}")
    def v1_save_chat(cid: str, body: dict):
        from . import chats
        try:
            return chats.db().save(cid, body.get("meta") or {}, list(body.get("events") or []), int(body.get("start") or 0))
        except ValueError as e:
            raise BadInput(str(e))

    @app.delete("/v1/chats/{cid}")
    def v1_delete_chat(cid: str):
        from . import chats
        return chats.db().delete(cid)

    @app.get("/v1/clients")
    def v1_clients():
        c = client()
        return c.clients(team(c))

    @app.post("/v1/clients")
    def v1_new_client(body: ClientIn):  # the VS Code panel's "/client new <name>"
        c = client()
        return c.create_client(team(c), body.name.strip(), body.notes)

    @app.patch("/v1/clients/{cid}")
    def v1_edit_client(cid: int, body: ClientEdit):  # Claude saving a client's tracker sheet link
        return client().patch_client(cid, **{k: v for k, v in body.model_dump().items() if v is not None})

    # ---- emails to a client's point of contact (mailer.py): always a draft first, sent only when the person says so
    def the_client(cid: int) -> dict:
        c = client()
        hit = [x for x in c.clients(team(c)) if x["id"] == cid]
        if not hit:
            raise HTTPException(404, "no such client")
        return hit[0]

    @app.get("/v1/email/status")
    def v1_email_status():
        from . import mailer
        return mailer.status()

    @app.post("/v1/email/password")
    def v1_email_password(body: dict):  # the panel's hidden password box; checked with Hostinger, then kept in the Keychain
        from . import mailer
        try:
            mailer.save_password(str(body.get("password") or ""))
        except ValueError as e:
            raise BadInput(str(e))
        return mailer.status()

    @app.get("/v1/emails")
    def v1_emails(client_id: int = 0):
        from . import mailer
        return mailer.history(client_id or None)

    @app.post("/v1/clients/{cid}/emails")
    def v1_email_draft(cid: int, body: dict):
        from . import mailer
        try:
            return mailer.draft(the_client(cid), str(body.get("kind") or ""))
        except ValueError as e:
            raise BadInput(str(e))

    @app.patch("/v1/emails/{eid}")
    def v1_email_edit(eid: int, body: dict):
        from . import mailer
        try:
            return mailer.edit(eid, body.get("subject"), body.get("body"))
        except ValueError as e:
            raise BadInput(str(e))

    @app.post("/v1/emails/{eid}/send")
    def v1_email_send(eid: int):
        from . import mailer
        try:
            return mailer.send(eid)
        except ValueError as e:
            raise BadInput(str(e))
        except RuntimeError as e:
            raise HTTPException(502, str(e))

    # ---- the LinkedIn agent (kestrel/linkedin): status, what it did, wins, the switch from dry run to live
    def li_call(fn, *a):
        try:
            return fn(*a)
        except (RuntimeError, ValueError) as e:
            raise BadInput(str(e))

    @app.get("/v1/linkedin")
    def v1_linkedin(hours: float = 72):
        from .linkedin import manage
        return manage.overview(hours)

    @app.get("/v1/linkedin/events")
    def v1_linkedin_events(hours: float = 24):
        from .linkedin import manage
        return manage.events(hours)

    @app.get("/v1/linkedin/compare")
    def v1_linkedin_compare(hours: float = 48):
        from .linkedin import manage
        return manage.compare(hours)

    @app.post("/v1/linkedin/{action}")
    def v1_linkedin_action(action: str, body: dict | None = None):
        from .linkedin import manage
        b = body or {}
        acts = {"start": manage.start, "stop": manage.stop, "live": manage.go_live, "dry": manage.go_dry, "check": manage.check,
                "login": lambda: manage.login([str(x) for x in b.get("accounts") or []] or None),
                "import": lambda: manage.import_from(str(b.get("folder") or "")),
                "do_not_contact": lambda: manage.do_not_contact(str(b.get("name") or ""), bool(b.get("remove"))),
                "win_done": lambda: manage.win_done(str(b.get("urn") or "")),
                "lists": manage.lists,
                "approve_list": lambda: manage.approve_list(str(b.get("file") or ""), str(b.get("for_name") or "")),
                "make_list": lambda: manage.make_list(str(b.get("name") or ""), str(b.get("account") or ""))}
        if action not in acts:
            raise HTTPException(404, "no such LinkedIn action")
        return {"result": li_call(acts[action])}

    @app.get("/v1/clients/{cid}/log")
    def v1_client_log(cid: int, days: float = 8):
        """Everything a client's sessions did (comments, posts, DMs) in the last `days`, oldest first, with the text opened and the
        Reddit username that did it: what Claude copies into the client's tracker sheet."""
        c = client()
        tid = team(c)
        mine = {p["id"]: p["name"] for p in c.profiles(tid) if p.get("client_id") == cid}
        users = {a["profile_id"]: a["username"] for a in c.kestrel_accounts(tid)}
        rows = []
        for kind in ("comment", "post", "dm"):
            for e in c.kestrel_events(tid, kind=kind, days=max(0.1, min(days, 90)), limit=1000):
                if e.get("profile_id") in mine:
                    rows.append({"id": e["id"], "kind": kind, "status": e["status"], "at": e["at"], "subreddit": e.get("subreddit") or "",
                                 "title": e.get("title") or "", "target": e["target"], "url": e.get("url") or "",
                                 "body": c.open_text(tid, e.get("body") or ""), "session": mine[e["profile_id"]],
                                 "account": users.get(e["profile_id"]), "error": e.get("error") or ""})
        return sorted(rows, key=lambda r: r["at"])

    @app.post("/api/profiles")
    def create(body: NewProfile):
        c = client()
        return new_profile(c, team(c), body)

    @app.post("/api/profiles/bulk")
    def create_bulk(body: BulkIn):
        c = client()
        return {"created": len(bulk(c, team(c), body))}

    @app.patch("/api/profiles/{pid}")
    def edit(pid: int, body: EditProfile):
        return patch(client(), pid, body)

    @app.delete("/api/profiles/{pid}")
    def delete(pid: int):
        return client().delete_profile(pid)

    OPEN_ON = {"reddit_login": "https://www.reddit.com/login"}  # pages a launch may open on instead of the start page

    @app.post("/api/profiles/{pid}/run")
    def run(pid: int, body: Optional[dict] = None):
        if not browser_installed():
            raise HTTPException(400, "the browser isn't installed yet: use Install browser")
        page = (body or {}).get("open")
        if page is not None and page not in OPEN_ON:
            raise HTTPException(400, "unknown page to open")
        jobs.start(f"run-{pid}", ["run", str(pid)] + (["--url", OPEN_ON[page]] if page else []))
        return {"ok": True}

    @app.post("/api/profiles/{pid}/stop")
    def stop(pid: int):
        jobs.stop(f"run-{pid}")
        return {"ok": True}

    @app.post("/api/profiles/{pid}/cloud")
    def cloud(pid: int, body: Optional[dict] = None):
        body = body or {}
        from .runner import start_cloud_session
        c = client()
        rs = c.runners(team(c))
        r = next((x for x in rs if x["id"] == body.get("runner_id")), rs[0] if rs else None)
        if not r:
            raise HTTPException(400, "no cloud runners in this team")
        return start_cloud_session(c, pid, r)

    @app.post("/api/profiles/{pid}/unlock")
    def unlock(pid: int):
        return client().unlock(pid, force=True)

    @app.get("/api/profiles/{pid}/shares")
    def shares(pid: int):
        return client().shares(pid)

    @app.post("/api/profiles/{pid}/shares")
    def share(pid: int, body: dict):
        return client().share(pid, int(body["user_id"]), body.get("level", "run"))

    @app.delete("/api/profiles/{pid}/shares/{uid}")
    def unshare(pid: int, uid: int):
        return client().unshare(pid, uid)

    @app.post("/api/proxy/test")
    def test_proxy(body: dict):
        """Try a proxy before saving it: the exit IP sites will see, and how fast it answers. Errors in plain words."""
        from . import engine
        proxy = parse_proxy(str(body.get("proxy") or "").strip() or None)
        if not proxy:
            raise HTTPException(400, "Enter the proxy's host and port.")
        r = engine.check_proxy(proxy, timeout=10, samples=2)
        if r.get("ok"):
            return {k: r[k] for k in ("ok", "ip", "ms", "stable") if k in r} | ({"warning": "The exit IP changes between connections, so sites would see different IPs."} if not r.get("stable", True) else {})
        err = r.get("error", "")
        if "407" in err or "auth" in err.lower():
            msg = "The proxy rejected the username or password."
        elif "timeout" in err.lower():
            msg = "The proxy didn't answer in time. Check the host and port, or try again."
        else:
            msg = "Couldn't connect through this proxy. Check the host, port, username and password."
        return {"ok": False, "error": msg}

    @app.get("/api/profiles/{pid}/proxy")
    def get_proxy(pid: int):
        p = client().profile(pid).get("proxy")
        return {"proxy": proxy_url(p), "name": (p or {}).get("name", "")}

    @app.post("/api/profiles/{pid}/cookies")
    def cookies_in(pid: int, body: dict):
        from .engine import import_cookies, parse_cookies
        if jobs.alive(f"run-{pid}"):
            raise HTTPException(409, "stop the profile first")
        return import_cookies(client(), pid, parse_cookies(body["text"]), log=lambda m: None)

    @app.get("/api/profiles/{pid}/cookies")
    def cookies_out(pid: int):
        from .engine import export_cookies
        if jobs.alive(f"run-{pid}"):
            raise HTTPException(409, "stop the profile first")
        return export_cookies(client(), pid, log=lambda m: None)

    @app.post("/api/profiles/{pid}/export")
    def export(pid: int, body: dict):
        from .engine import export_bundle
        c = client()
        blob = export_bundle(c, pid, body.get("passphrase") or None)
        name = c.profile(pid)["name"].replace('"', "")
        return Response(blob, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}.kestrelprofile"'})

    @app.post("/api/import")
    def import_(body: dict):
        from .engine import import_bundle
        c = client()
        return import_bundle(c, team(c), base64.b64decode(body["data"]), body.get("passphrase") or None,
                             body.get("name") or None)

    @app.post("/api/templates")
    def add_template(body: TemplateIn):
        parse_proxy(body.proxy or None)
        c = client()
        return c.add_template(team(c), body.name, body.model_dump(exclude={"name"}))

    @app.delete("/api/templates/{xid}")
    def del_template(xid: int):
        return client().delete_template(xid)

    @app.post("/api/runners")
    def add_runner(body: dict):
        c = client()
        return c.add_runner(team(c), body["name"], body["url"], body["key"])

    @app.delete("/api/runners/{rid}")
    def del_runner(rid: int):
        return client().delete_runner(rid)

    @app.post("/api/invite")
    def invite(body: dict):
        c = client()
        return c.invite(team(c), body.get("role", "member"))

    @app.post("/api/members/{uid}/role")
    def role(uid: int, body: dict):
        c = client()
        return c.set_role(team(c), uid, body["role"])

    @app.delete("/api/members/{uid}")
    def kick(uid: int):
        c = client()
        return c.remove_member(team(c), uid)

    # ------------------------------------------------------------ Kestrel (see kestrel/agent)
    def _session(pid: int, method: str, path: str, body: dict | None = None, timeout: float = 130) -> dict:
        try:
            return control.request(pid, method, path, body, timeout=timeout)
        except KestrelError as e:
            raise HTTPException(e.status, e.detail)

    # Everything Kestrel can do runs inside the profile's open browser session; these pass straight through to it.
    @app.get("/api/profiles/{pid}/kestrel/status")
    def kestrel_status(pid: int):
        return _session(pid, "GET", "/kestrel/status", timeout=10)

    @app.post("/api/profiles/{pid}/kestrel/op")
    def kestrel_op(pid: int, body: dict):
        return _session(pid, "POST", "/kestrel/op", {"op": body.get("op"), "args": body.get("args") or {}})

    @app.post("/api/profiles/{pid}/kestrel/job")
    def kestrel_job(pid: int, body: dict):
        return _session(pid, "POST", "/kestrel/job", {"kind": body.get("kind"), "args": body.get("args") or {}})

    @app.post("/api/profiles/{pid}/kestrel/stop")
    def kestrel_stop(pid: int):
        return _session(pid, "POST", "/kestrel/stop")

    @app.post("/api/profiles/{pid}/kestrel")  # kept for the small attach/stop controls on the profile row
    def kestrel(pid: int, body: dict):
        if body.get("action") == "stop":
            return _session(pid, "POST", "/kestrel/stop")
        return _session(pid, "POST", "/kestrel/start", {"mode": body.get("mode", "find")})

    @app.get("/api/kestrel/brain")
    def kestrel_brain(days: float = 14, limit: int = 40):
        """The team's shared memory: totals by kind, subreddit and account, plus the latest events."""
        c = client()
        tid = team(c)
        cfg = c.kestrel_config(tid)
        setup = cfg["setup"] or {}
        return {"summary": c.kestrel_summary(tid, days), "events": c.kestrel_events(tid, days=days, limit=limit),
                "accounts": c.kestrel_accounts(tid),
                "team_setup": {"version": cfg["version"], "product": (setup.get("product") or {}).get("name"),
                               "subreddits": len(setup.get("subreddits") or []), "limits": cfg["limits"],
                               "unreadable": cfg["unreadable"]}}

    # The AI (DeepSeek) key lives only on this machine (kestrel/agent/state.KEYFILE, never synced). It is never sent back
    # in full: the UI only learns whether one is set and its last four characters.
    @app.get("/api/kestrel/key")
    def kestrel_key():
        from .agent.state import load_key
        key, _ = load_key()
        return {"set": bool(key), "hint": f"…{key[-4:]}" if len(key) >= 8 else ("set" if key else "")}

    @app.post("/api/kestrel/key")
    def kestrel_key_set(body: dict):
        from .agent.state import save_key
        key = str(body.get("key") or "").strip()
        if not key:
            raise HTTPException(400, "Paste the key first.")
        if len(key) < 8 or any(ch.isspace() for ch in key):
            raise HTTPException(400, "That doesn't look like an API key.")
        save_key(key)
        return {"ok": True}

    @app.delete("/api/kestrel/key")
    def kestrel_key_clear():
        from .agent.state import save_key
        save_key("")
        return {"ok": True}

    @app.get("/api/rotate-key/preview")
    def rotate_preview():
        c = client()
        return c.rotation_preview(team(c))

    @app.post("/api/rotate-key")
    def rotate_key():
        from .client import rotate_team_key
        c = client()
        return rotate_team_key(c, team(c), log=lambda m: None)

    @app.get("/api/overview")
    def overview():
        c = client()
        return c.overview(team(c))

    @app.post("/api/backup")
    def backup(body: dict):
        from .engine import export_team
        c = client()
        blob = export_team(c, team(c), body["passphrase"], log=lambda m: None)
        return Response(blob, media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="kestrel-team-backup.kestrelbackup"'})

    @app.post("/api/restore")
    def restore(body: dict):
        from .engine import import_team
        c = client()
        return import_team(c, team(c), base64.b64decode(body["data"]), body["passphrase"], log=lambda m: None)

    # ------------------------------------------------------------ review: every draft message waiting, across accounts
    REVIEW_OPS = ("lead_approve", "lead_edit", "lead_skip")  # all the Review page may do to an account's data

    @app.get("/api/review")
    def review():
        """Drafts waiting for approval in every account this person can open. An open account is asked directly; a closed one is
        read from its saved data on this computer. Accounts with no data here yet are named so nothing is silently missing."""
        from . import engine
        from .agent.state import STATE_NAME, State
        c = client()
        drafts: list[dict] = []
        not_here: list[str] = []
        for p in c.profiles(team(c)):
            pid = p["id"]
            try:
                if control.is_live(pid):
                    rows = control.request(pid, "POST", "/kestrel/op", {"op": "leads_list", "args": {"status": "draft"}}, timeout=10)["leads"]
                else:
                    f = engine.PROFILES / str(pid) / "data" / STATE_NAME
                    if not f.exists():
                        not_here.append(p["name"])
                        continue
                    rows = [l for l in State(f).list_leads() if l["status"] == "draft"]
            except KestrelError:
                not_here.append(p["name"])
                continue
            drafts += [dict(profile_id=pid, account=p["name"], username=l["username"], subreddit=l.get("subreddit", ""), fit=l.get("fit", 0),
                            reason=l.get("reason", ""), message=l.get("message", ""), status=l["status"], created_at=l.get("created_at", 0))
                       for l in rows]
        drafts.sort(key=lambda d: (-d["fit"], -d["created_at"]))
        return {"drafts": drafts, "not_here": not_here}

    @app.post("/api/review/{pid}/op")
    def review_op(pid: int, body: dict):
        """Approve (optionally with an edit), edit or skip one draft. Works whether or not the account's browser is open."""
        from . import engine
        from .agent import ops
        from .agent.runner import with_state
        op, args = body.get("op"), body.get("args") or {}
        if op not in REVIEW_OPS:
            raise HTTPException(400, "That isn't something Review can do.")
        if control.is_live(pid):
            return _session(pid, "POST", "/kestrel/op", {"op": op, "args": args})
        return with_state(client(), pid, lambda st: ops.run_state_op(ops.Ctx(st), op, args), home=engine.PROFILES)

    @app.get("/api/audit")
    def audit(category: Optional[str] = None, profile_id: Optional[int] = None):
        c = client()
        return c.audit(team(c), 200, category=category, profile_id=profile_id)

    @app.get("/api/audit/counts")
    def audit_counts():
        c = client()
        return c.audit_counts(team(c))

    @app.post("/api/audit")
    def post_audit_route(body: dict):
        c = client()
        return c.post_audit(team(c), body["action"], profile_id=body.get("profile_id"), detail=body.get("detail", ""))

    @app.get("/api/logging")
    def get_logging():
        c = client()
        return c.logging_config(team(c))

    @app.put("/api/logging")
    def put_logging(body: dict):
        c = client()
        cfg = body.get("config", body)
        return c.set_logging_config(team(c), cfg)

    @app.get("/api/apikey")
    def get_api_key(request: Request):
        return {"key": api_key(), "base": f"http://{request.headers.get('host') or '127.0.0.1:4510'}/v1"}  # the port this app is on

    @app.post("/api/browser/install")
    def install_browser():
        jobs.start("fetch", ["fetch-browser"])
        return {"ok": True}

    # ------------------------------------------------------------ automation API (/v1)
    def with_host(ps: list) -> list:
        """`proxy_host` (host:port, never the credentials) for the API's callers: Claude's tools and the VS Code panel read it to tell
        whether an account is on a proxy without ever handling the proxy's password."""
        from urllib.parse import urlsplit
        for p in ps:
            server = (p.get("proxy") or {}).get("server") or ""
            u = urlsplit(server if "://" in server else f"http://{server}") if server else None
            p["proxy_host"] = (f"{u.hostname}:{u.port}" if u.port else u.hostname) if u and u.hostname else ""
        return ps

    @app.get("/v1/profiles")
    def v1_list():
        c = client()
        return with_host(with_local(c.profiles(team(c))))

    @app.post("/v1/profiles")
    def v1_create(body: NewProfile):
        c = client()
        return new_profile(c, team(c), body)

    @app.post("/v1/profiles/bulk")
    def v1_bulk(body: BulkIn):
        c = client()
        return bulk(c, team(c), body)

    @app.get("/v1/profiles/{pid}")
    def v1_get(pid: int):
        return with_host(with_local([client().profile(pid)]))[0]

    @app.patch("/v1/profiles/{pid}")
    def v1_patch(pid: int, body: EditProfile):
        return patch(client(), pid, body)

    @app.delete("/v1/profiles/{pid}")
    def v1_delete(pid: int):
        return client().delete_profile(pid)

    @app.post("/v1/profiles/{pid}/start")
    def v1_start(pid: int, body: Optional[dict] = None):
        args = ["run", str(pid)] + (["--headless"] if (body or {}).get("headless") else [])
        jobs.start(f"run-{pid}", args)
        return {"ok": True}

    @app.post("/v1/profiles/{pid}/stop")
    def v1_stop(pid: int):
        jobs.stop(f"run-{pid}")
        return {"ok": True}

    @app.get("/v1/profiles/{pid}/status")
    def v1_status(pid: int):
        p = client().profile(pid)
        k = f"run-{pid}"
        return {"running_here": jobs.alive(k), "running": p["running"], "version": p["version"],
                "log": list(jobs.logs.get(k, []))[-10:]}

    @app.post("/v1/profiles/{pid}/cookies")
    def v1_cookies_in(pid: int, body: dict):
        from .engine import import_cookies, parse_cookies
        text = body["cookies"] if isinstance(body["cookies"], str) else json.dumps(body["cookies"])
        return import_cookies(client(), pid, parse_cookies(text), log=lambda m: None)

    @app.get("/v1/profiles/{pid}/cookies")
    def v1_cookies_out(pid: int):
        return cookies_out(pid)

    @app.post("/v1/profiles/{pid}/cloud")
    def v1_cloud(pid: int, body: Optional[dict] = None):
        return cloud(pid, body or {})

    if (WEB / "_next").is_dir():
        from fastapi.staticfiles import StaticFiles
        app.mount("/_next", StaticFiles(directory=WEB / "_next"), name="next-assets")
    return app


def _try_key(c: Client, tid: int) -> bool:
    try:
        c.team_key(tid)
        return True
    except KestrelError:
        return False


def serve(port: int = 4510, native: bool = True, open_browser: bool = True) -> None:
    import uvicorn
    from . import backup
    backup.start_background()  # every database, copied now and every few minutes, plus a daily snapshot
    url = f"http://127.0.0.1:{port}"
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    server = uvicorn.Server(uvicorn.Config(make_app(), host="127.0.0.1", port=port, log_level="warning"))
    if native:
        try:
            import webview  # pywebview: native window on macOS/Windows/Linux
        except ImportError:
            native = False
    if not native:
        if open_browser:
            threading.Timer(1.0, lambda: webbrowser.open(url)).start()
        print(f"Kestrel desktop on {url}")
        server.run()
        return
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    import time
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    webview.create_window("Kestrel", url, width=1200, height=800, min_size=(900, 600))
    webview.start()
    server.should_exit = True
