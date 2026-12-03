"""Kestrel as an MCP server: Claude opens and closes Kestrel's Camoufox profiles and drives the Kestrel agent inside them.

Claude is the supervisor. It reads the agent's drafts, edits or rejects them, approves the good ones, then tells the agent
to send. The agent itself (cursor, typing, pacing, the daily cap and active hours in `governor.py`) still runs inside
the browser session, so Claude can ask for a send but cannot bypass the limits.

    claude mcp add kestrel -- kestrel mcp            # needs the desktop app/API running:  kestrel app --no-window

Two channels, both local, both already there:
  * profiles   the desktop app's /v1 REST API (X-API-Key)      -> start / stop / list
  * the agent  the live session's control channel (control.py) -> status, ops, jobs

Claude can also run a whole campaign: `fleet`, `review_queue` and `fleet_run` work across every live profile at once, `profile_create`
adds accounts (refused until the Kestrel extension is installed), and `agent_op` / `agent_job` reach every operation the agent has.
Everything stays on Reddit: Kestrel's browser refuses other sites (reddit_only.py), and URLs given to scans are checked here too.

`kestrel mcp --no-send` leaves out the tools that contact people (send_lead, post_comment, submit, and agent_run in dm/full mode).
The daily cap, active hours and pacing can't be changed from here unless the server was started with `--allow-governor`."""
from __future__ import annotations

import asyncio
import functools
import os
import time
from typing import Any

import httpx

from . import control, tracker
from .client import KestrelError
from .netguard import direct_client, require_loopback

MAX_LIVE_DEFAULT = 2  # browsers running at once (each is a full Camoufox); the plan allowance (KESTREL_MAX_LIVE_PROFILES) overrides
RUN_MODES = ("find", "dm", "full")
SENDING_MODES = ("dm", "full")
CONTACT_JOBS = ("send", "post", "submit", "reply", "reply_comment")  # jobs that reach other people on Reddit
# Settings that bound how hard an account is pushed. Raising them is how accounts get banned, so they need --allow-governor.
GOVERNOR_KEYS = ("daily_dm_cap", "comments_per_day", "active_start", "active_end", "min_gap_sec", "max_gap_sec", "warmup", "pace",
                 "max_upvotes_per_session", "posts_per_day", "session_minutes")


def _job_kinds() -> tuple[str, ...]:
    from .agent.ops import BROWSER_OPS
    return BROWSER_OPS


def _op_names() -> list[str]:
    from .agent.ops import STATE_OPS
    return sorted(STATE_OPS)


def _local_key() -> str:
    from .desktop import api_key
    return api_key()


def _need_reddit(url: str) -> None:
    from .reddit_only import is_reddit_url
    if not is_reddit_url(url):
        raise RuntimeError(f"Kestrel only opens Reddit; {url[:80]!r} isn't a reddit.com URL.")


class Backend:
    """Everything the tools do, as plain methods. No MCP types in here, so tests drive it directly."""

    def __init__(self, base: str | None = None, key: str | None = None, *, send: bool = True, allow_governor: bool = False, require_proxy: bool = False,
                 transport: httpx.BaseTransport | None = None, home=None, client: int | None = None):
        # Claude's side of the network boundary: local control plane, no proxy (see netguard.py)
        self.base = (base or require_loopback(os.environ.get("KESTREL_API_BASE") or "http://127.0.0.1:4510/v1", "KESTREL_API_BASE")).rstrip("/")
        self.key = key or os.environ.get("KESTREL_API_KEY") or _local_key()
        self.send = send
        self.allow_governor = allow_governor
        self.require_proxy = require_proxy
        self.client = client  # the one client this server works for (`kestrel mcp --client ID`); None = every client
        from . import allowance
        self.max_live = allowance.browsers()  # the plan: one browser = one profile
        self.home = home
        self._claude_writes_on: set[int] = set()
        self.http = direct_client(base_url=self.base, headers={"X-API-Key": self.key}, timeout=30.0, transport=transport)

    # ---- profiles (the desktop app's /v1 API) ----
    def _api(self, method: str, path: str, body: dict | None = None) -> Any:
        try:
            r = self.http.request(method, path, json=body)
        except httpx.ConnectError:
            raise RuntimeError("The Kestrel app isn't running. Start it with `kestrel app --no-window` (it serves the API on :4510).")
        if r.status_code == 401:
            raise RuntimeError("The Kestrel API key was rejected. It's the one printed by `kestrel apikey` (or set KESTREL_API_KEY).")
        if not r.is_success:
            detail = r.json().get("detail", r.text) if r.content else r.reason_phrase
            raise RuntimeError(f"Kestrel API {r.status_code}: {detail}")
        return r.json() if r.content else {}

    # ---- clients: the agency's customers. Each has its own browser sessions (profiles), each on its own proxy ----
    def _client_names(self) -> dict[int, str]:
        try:
            return {c["id"]: c["name"] for c in self._api("GET", "/clients")}
        except RuntimeError as e:
            if "404" in str(e):  # an app from before clients: nobody has one
                return {}
            raise

    def profiles(self) -> list[dict]:
        keep = ("id", "name", "os", "running", "tags", "notes", "proxy_host", "start_url", "client_id")
        rows = [p for p in self._api("GET", "/profiles") if self.client is None or p.get("client_id") == self.client]
        names = self._client_names() if any(p.get("client_id") for p in rows) else {}
        return [{k: p[k] for k in keep if k in p} | {"client": names.get(p.get("client_id")), "live": control.is_live(p["id"], self.home)}
                for p in rows]

    def clients(self) -> list[dict]:
        """Every client (or only this server's one) with its notes and its browser sessions."""
        ps = self._api("GET", "/profiles")
        out = []
        for c in self._api("GET", "/clients"):
            if self.client is not None and c["id"] != self.client:
                continue
            mine = [p for p in ps if p.get("client_id") == c["id"]]
            out.append({"id": c["id"], "name": c["name"], "notes": c.get("notes") or "", "has_shared_setup": bool(c.get("setup_version")),
                        "sheet_url": c.get("sheet_url") or None,
                        "sessions": [{"id": p["id"], "name": p["name"], "proxy_host": p.get("proxy_host") or None, "running": bool(p.get("running")),
                                      "live": control.is_live(p["id"], self.home)} for p in mine]})
        if self.client is None:
            loose = [p for p in ps if not p.get("client_id")]
            if loose:
                out.append({"id": None, "name": "(no client)", "notes": "Sessions not filed under a client. Don't use them for client work.",
                            "sessions": [{"id": p["id"], "name": p["name"], "proxy_host": p.get("proxy_host") or None} for p in loose]})
        return out

    def resolve_client(self, client: int | str) -> dict:
        """A client by id or by name (case-insensitive, or a unique prefix)."""
        cs = self._api("GET", "/clients")
        if isinstance(client, int) or str(client).strip().isdigit():
            hit = [c for c in cs if c["id"] == int(client)]
        else:
            q = str(client).strip().lower()
            hit = [c for c in cs if c["name"].lower() == q] or [c for c in cs if c["name"].lower().startswith(q)]
        if len(hit) != 1:
            names = ", ".join(c["name"] for c in cs) or "none yet"
            raise RuntimeError(f"{'No' if not hit else 'More than one'} client matches {client!r}. Clients: {names}.")
        return hit[0]

    def _the_client(self, client: int | str | None) -> dict:
        """The client a call is about: the named one, or this server's own (`--client`). A scoped server refuses any other."""
        if client in (None, ""):
            if self.client is None:
                raise RuntimeError("Say which client (name or id). clients() lists them.")
            return self.resolve_client(self.client)
        c = self.resolve_client(client)
        if self.client is not None and c["id"] != self.client:
            raise RuntimeError(f"This chat works only for one client, not {c['name']}.")
        return c

    # ---- each client's Google Sheet tracker (see tracker.py): Claude writes the sheet; Kestrel keeps the link and the log
    def tracker_log(self, client: int | str | None = None, days: float = 8) -> dict:
        c = self._the_client(client)
        rows = self._api("GET", f"/clients/{c['id']}/log?days={max(0.1, min(float(days), 90))}")
        return {"client": c["name"], "sheet_url": c.get("sheet_url") or None, "rows": rows,
                "note": (f"{len(rows)} comment(s), post(s) and DM(s) from {c['name']}'s sessions in the last {days:g} days, oldest first. "
                         "Copy the 'done' ones into the tracker as its to-do says; 'account' is the Reddit username for the Account column.")}

    def tracker_open(self, client: int | str | None = None) -> dict:
        c = self._the_client(client)
        if not c.get("sheet_url"):
            raise RuntimeError(f"{c['name']} has no tracker sheet yet. Its 'Make {c['name']}'s tracker sheet' to-do makes one.")
        return {"client": c["name"], "sheet_url": c["sheet_url"],
                "note": f"Opened {c['name']}'s live tracker in a Kestrel tab next to this chat. Its data can change; its format is locked."}

    def client_sheet(self, client: int | str | None, url: str) -> dict:
        c = self._the_client(client)
        url = str(url or "").strip()
        if url and not url.startswith(tracker.SHEET_PREFIX):
            raise RuntimeError(f"That isn't a Google Sheet link. It should start with {tracker.SHEET_PREFIX}")
        r = self._api("PATCH", f"/clients/{c['id']}", {"sheet_url": url})
        return {"client": r["name"], "sheet_url": r.get("sheet_url") or None}

    # ---- invoices and agreements (documents.py): Claude collects the details, Kestrel makes the PDF; the panel opens a preview
    def _doc(self, d: dict, made: bool = False) -> dict:
        out = {k: d.get(k) for k in ("id", "kind", "number", "client", "date", "amount", "currency", "status", "pdf", "file_name", "preview", "missing")}
        miss = d.get("missing") or []
        out["note"] = ((f"Made {d['file_name']} and opened its preview for the person. " if made else f"Opened {d['file_name']} for the person. ")
                       + (f"It has gaps printed as [missing: ...]: {', '.join(miss)}. Ask the person for them; our own details go in with "
                          "billing_details(updates), then make it again." if miss else "Nothing is missing."))
        return out

    def client_add(self, name: str, notes: str = "") -> dict:
        name = str(name or "").strip()
        if not name:
            raise RuntimeError("A client needs a name.")
        if self.client is not None:
            raise RuntimeError("This chat works for one client only; add new clients from an all-clients chat.")
        c = self._api("POST", "/clients", {"name": name, "notes": notes})
        return {"id": c["id"], "name": c["name"], "note": f"Added {c['name']} as a client. Their tracker sheet is on the to-do list; "
                "invoices, agreements and the tracker all belong to them now."}

    def billing_details(self, updates: dict | None = None) -> dict:
        r = self._api("PUT", "/billing", updates) if updates else self._api("GET", "/billing")
        return {"details": r["details"], "missing": r["missing"], "fields": r["fields"],
                "note": "Our side of every invoice and agreement. Fill the missing ones before sending anything to a client."}

    def invoice_create(self, **details) -> dict:
        return self._doc(self._api("POST", "/documents/invoice", {k: v for k, v in details.items() if v not in (None, "")}), made=True)

    def agreement_create(self, **details) -> dict:
        return self._doc(self._api("POST", "/documents/agreement", {k: v for k, v in details.items() if v not in (None, "")}), made=True)

    def documents(self, client: str | None = None, kind: str | None = None) -> dict:
        import urllib.parse
        q = urllib.parse.urlencode({k: v for k, v in (("client", client or ""), ("kind", kind or "")) if v})
        rows = self._api("GET", "/documents" + (f"?{q}" if q else ""))
        return {"documents": rows, "note": f"{len(rows)} document(s), newest first. document_open(id) shows one to the person."}

    def document_open(self, id: int) -> dict:
        return self._doc(self._api("GET", f"/documents/{int(id)}"))

    def document_delete(self, id: int, forever: bool = False) -> dict:
        r = self._api("DELETE", f"/documents/{int(id)}" + ("?forever=1" if forever else ""))
        where = "erased for good" if forever else "in Kestrel's documents trash (restorable from Home → Documents → Trash)"
        return {**r, "note": f"Deleted {r['kind']} {r['number']} for {r['client']}. The PDF is {where}; its number won't be reused."}

    # ---- the LinkedIn agent (Lakshya's opagent, in kestrel/linkedin) ----
    def linkedin_status(self) -> dict:
        o = self._api("GET", "/linkedin")
        mode = "DRY RUN (reads the inboxes, sends nothing)" if o["dry_run"] else "LIVE (sends on LinkedIn)"
        seen = {a: t for a, t in (o.get("other_agent_last_seen") or {}).items() if t}
        return {**{k: o[k] for k in ("running", "dry_run", "accounts", "targets", "last_cycle", "per_account", "doing", "wins", "compare", "sent")},
                "flags": o["flags"][:15], "other_agent_last_seen": seen,
                "note": f"{'Running' if o['running'] else 'Stopped'}, {mode}. " + (
                    "Another agent (Lakshya's own) has been seen sending on: " + ", ".join(seen) + ". Kestrel can't go live until it has been quiet "
                    f"for {o['quiet_hours']}h. " if seen else "") + "Show wins (people who said yes) and flags (replies that need a person) first."}

    def linkedin_activity(self, hours: float = 24) -> list:
        return self._api("GET", f"/linkedin/events?hours={float(hours)}")[-200:]

    def linkedin_compare(self, hours: float = 48) -> dict:
        r = self._api("GET", f"/linkedin/compare?hours={float(hours)}")
        return {**r, "note": "both = Kestrel's dry run would have sent the same thing his agent sent; his_only = his agent sent it and Kestrel "
                             "wouldn't have; ours_only = Kestrel would have sent it and his didn't (Claude-written replies never match: his aren't "
                             "templated, so read those by hand)."}

    def linkedin_action(self, action: str, body: dict | None = None) -> Any:
        return self._api("POST", f"/linkedin/{action}", body or {})["result"]

    def linkedin_go_live(self) -> dict:
        if not self.send:
            raise RuntimeError("This server was started with --no-send, so it can't turn LinkedIn sending on.")
        return {"result": self.linkedin_action("live")}

    def document_rename(self, id: int, name: str) -> dict:
        d = self._api("PATCH", f"/documents/{int(id)}", {"name": name})
        return {"id": d["id"], "name": d["name"], "file_name": d["file_name"], "pdf": d["pdf"],
                "note": f"Renamed to {d['file_name']}. The number printed inside it is unchanged."}

    def document_status(self, id: int, status: str) -> dict:
        out = self._doc(self._api("PATCH", f"/documents/{int(id)}", {"status": status}))
        if out["kind"] == "invoice" and out["status"] == "paid":
            out["note"] += (f" {out['client']} has paid: ask the person \"Send {out['client']} the tracker email?\" and, only if they say "
                            "yes, email_draft(client, 'tracker'), show it, and email_send once they say send.")
        return out

    # ---- emails to a client's point of contact (mailer.py), from aman@trypigeon.in through Hostinger
    def client_contact(self, client: int | str | None = None, poc_name: str | None = None, poc_email: str | None = None) -> dict:
        c = self._the_client(client)
        upd = {k: str(v).strip() for k, v in (("poc_name", poc_name), ("poc_email", poc_email)) if v is not None}
        if upd:
            c = self._api("PATCH", f"/clients/{c['id']}", upd)
        return {"client": c["name"], "poc_name": c.get("poc_name") or "", "poc_email": c.get("poc_email") or "",
                "note": "Saved." if upd else "Their point of contact, who our emails go to."}

    def _email(self, e: dict, note: str) -> dict:
        return {k: e.get(k) for k in ("id", "client", "kind", "to_email", "to_name", "subject", "body", "documents", "status", "error")} | {"note": note}

    def email_draft(self, client: int | str | None, kind: str) -> dict:
        c = self._the_client(client)
        e = self._api("POST", f"/clients/{c['id']}/emails", {"kind": kind})
        files = f" with {len(e['documents'])} PDF(s) attached (the agreement and invoice)" if e["documents"] else ""
        return self._email(e, f"Draft {e['id']}{files}. Show the person the whole email (to, subject, body) word for word and ask "
                              "whether to send it (they reply \"send\"). Kestrel refuses email_send unless their latest message asks to send; email_edit if "
                              "they want changes.")

    def email_edit(self, id: int, subject: str | None = None, body: str | None = None) -> dict:
        e = self._api("PATCH", f"/emails/{int(id)}", {k: v for k, v in (("subject", subject), ("body", body)) if v is not None})
        return self._email(e, "Changed. Show the person the new version and ask again before sending.")

    def email_send(self, id: int) -> dict:
        if not self.send:
            raise RuntimeError("This server was started with --no-send, so it can't send emails.")
        e = self._api("POST", f"/emails/{int(id)}/send")
        return self._email(e, f"Sent to {e['to_email']} from aman@trypigeon.in." + (" Its documents are marked sent." if e["documents"] else ""))

    def emails(self, client: int | str | None = None) -> dict:
        cid = self._the_client(client)["id"] if client not in (None, "") or self.client is not None else 0
        rows = self._api("GET", "/emails" + (f"?client_id={cid}" if cid else ""))
        return {"emails": [{k: r[k] for k in ("id", "client", "kind", "to_email", "subject", "status", "sent", "error")} for r in rows],
                "note": f"{len(rows)} email(s), newest first."}

    def client_run(self, client: int | str | None = None, mode: str = "find", minutes: float | None = None, headless: bool = False) -> dict:
        """Start the agent on every session of one client: open the browsers that aren't open (as many as the running-browser limit
        allows), then run `mode` on each open one. Never touches another client's sessions. Returns what happened to each session."""
        if mode not in RUN_MODES:
            raise RuntimeError(f"mode must be one of {', '.join(RUN_MODES)}")
        if mode in SENDING_MODES and not self.send:
            raise RuntimeError("This server was started with --no-send, so only mode 'find' is allowed.")
        c = self._the_client(client)
        rows = [p for p in self._api("GET", "/profiles") if p.get("client_id") == c["id"]]
        if not rows:
            raise RuntimeError(f"{c['name']} has no browser sessions yet. Add them in the Kestrel app (one per proxy), then try again.")
        out: dict[str, list] = {"running": [], "started": [], "waiting": [], "skipped": []}
        live, closed = [], []
        for p in rows:
            who = {"id": p["id"], "name": p["name"]}
            if not p.get("proxy_host"):
                out["skipped"].append({**who, "why": "no proxy: a client's session never runs on this computer's own IP"})
            elif control.is_live(p["id"], self.home):
                live.append(p)
            elif p.get("running_here"):
                out["skipped"].append({**who, "why": "its browser is opening on this computer: call client_run again in a moment"})
            elif p.get("running"):
                by = (p["running"] or {}).get("by") if isinstance(p.get("running"), dict) else None
                out["skipped"].append({**who, "why": f"open on another computer{f' by {by}' if by else ''}"})
            else:
                closed.append(p)
        free = max(0, self.max_live - len(self._live()))
        to_open, out["waiting"] = closed[:free], [{"id": p["id"], "name": p["name"], "why": f"the running-browser limit ({self.max_live}) is reached"}
                                                   for p in closed[free:]]
        if to_open:
            started = self.profiles_start([p["id"] for p in to_open], headless=headless)
            for r in started["profiles"]:
                name = next(p["name"] for p in to_open if p["id"] == r["id"])
                if r.get("ready"):
                    live.append({"id": r["id"], "name": name})
                    out["started"].append({"id": r["id"], "name": name})
                else:
                    out["skipped"].append({"id": r["id"], "name": name, "why": r.get("error") or "still starting: call client_run again in a minute"})
        for p in live:
            try:
                r = self.run(p["id"], mode, minutes)
                out["running"].append({"id": p["id"], "name": p["name"], **({"job": r.get("job")} if isinstance(r, dict) and r.get("job") else {})})
            except RuntimeError as e:
                out["skipped"].append({"id": p["id"], "name": p["name"], "why": str(e)})
        n = len(out["running"])
        note = f"The agent is running '{mode}' on {n} of {c['name']}'s {len(rows)} session{'s' if len(rows) != 1 else ''}."
        if out["waiting"]:
            note += (f" {len(out['waiting'])} wait for a free browser slot: when these finish (fleet_wait), close them with client_stop "
                     f"(close_browsers=true) and call client_run again for the rest.")
        return {"client": c["name"], "mode": mode, **out, "note": note}

    def client_stop(self, client: int | str | None = None, close_browsers: bool = False) -> dict:
        """Stop the agent on every open session of one client; with close_browsers, also close and save their browsers (frees slots)."""
        c = self._the_client(client)
        rows = [p for p in self._api("GET", "/profiles") if p.get("client_id") == c["id"] and control.is_live(p["id"], self.home)]
        done = []
        for p in rows:
            r: dict = {"id": p["id"], "name": p["name"]}
            try:
                self.stop(p["id"])
                r["agent"] = "stopped"
            except RuntimeError as e:
                r["agent"] = str(e)
            if close_browsers:
                try:
                    self.profile_stop(p["id"])
                    r["browser"] = "closing and saving"
                except RuntimeError as e:
                    r["browser"] = str(e)
            done.append(r)
        return {"client": c["name"], "sessions": done, "note": f"{len(done)} open session(s) of {c['name']}." if done else f"None of {c['name']}'s sessions is open here."}

    # ---- live: what every session is doing, and what the team has already handled ----
    def activity(self, client: int | str | None = None, minutes: float = 60) -> dict:
        """Who is working on what right now, and what the team did in the last `minutes` (newest first). Limited to one client when
        given (or when this server is locked to one)."""
        import urllib.parse
        cid = self._the_client(client)["id"] if client not in (None, "") or self.client is not None else 0
        after = time.time() - max(1.0, min(float(minutes), 7 * 1440)) * 60
        r = self._api("GET", "/activity?" + urllib.parse.urlencode({"after": after, "client_id": cid, "limit": 150}))
        slim = lambda e: {k: e.get(k) for k in ("kind", "target", "subreddit", "title", "status", "profile", "profile_id", "client", "updated")}
        working = [{k: w.get(k) for k in ("profile", "profile_id", "client", "doing", "updated")} for w in r["working"]]
        events = [slim(e) for e in r["events"]]
        return {"working_now": working, "recent": events,
                "note": (f"{len(working)} session(s) working now; {len(events)} action(s) in the last {int(minutes)} min. "
                         "status 'claimed' means an account is doing it right now: don't start the same thing elsewhere.")}

    def already_handled(self, kind: str, targets: list[str]) -> dict:
        """Which of these people (kind dm/lead/reply: usernames) or threads (comment/upvote: links) the team has already handled or is
        handling right now, by any account for any client. Check before queueing or writing, not just before sending."""
        if kind not in ("dm", "lead", "reply", "comment", "upvote", "post"):
            raise RuntimeError("kind must be dm, lead, reply, comment, upvote or post")
        targets = [str(t).strip() for t in targets if str(t).strip()][:500]
        if not targets:
            return {"handled": {}, "free": []}
        seen = self._api("POST", "/seen", {"kind": kind, "targets": targets}).get("seen") or {}
        handled = {t: {k: e.get(k) for k in ("kind", "status", "profile", "subreddit", "title", "at")} for t, e in seen.items()}
        return {"handled": handled, "free": [t for t in targets if t not in seen],
                "note": "Only work on the 'free' ones. 'claimed' = another account is on it right now; 'done' = already done."}

    # ---- the to-do list: the team's recurring operations, checked every day ----
    def todos(self) -> dict:
        """Every to-do with where it stands today. Only 'due' items are for you to do; 'needs_how' ones nobody has explained yet."""
        items = self._api("GET", "/todos")
        if self.client is not None:  # a chat for one client: its own items and the team-wide ones
            items = [t for t in items if t.get("client_id") in (None, self.client)]
        slim = [{k: t.get(k) for k in ("id", "title", "how", "every", "client", "state", "done_at", "done_note", "done_by")} for t in items]
        due = [t for t in slim if t["state"] == "due"]
        return {"due": due, "all": slim,
                "note": (f"{len(due)} due today. Do only the due ones, exactly as their 'how' says, then todo_done(id, note) with what you did. "
                         "Items marked needs_how have no instructions yet: don't guess how to do them; tell the person they're waiting.")}

    def todo_done(self, xid: int, note: str) -> dict:
        items = {t["id"]: t for t in self._api("GET", "/todos")}
        t = items.get(int(xid))
        if t is None:
            raise RuntimeError(f"No to-do {xid}.")
        if t.get("state") == "needs_how":
            raise RuntimeError(f"'{t['title']}' has no how-to yet, so it can't be done: ask the person how they want it done.")
        if not str(note).strip():
            raise RuntimeError("Say what you did in the note (one or two lines), so the team can see it.")
        r = self._api("PATCH", f"/todos/{int(xid)}", {"done": True, "note": str(note).strip()[:2000]})
        return {"id": r["id"], "title": r["title"], "state": r["state"]}

    def check_scope(self, pids: list[int]) -> None:
        """A server started for one client never touches another client's sessions (nor ones outside any client)."""
        if self.client is None or not pids:
            return
        by_id = {p["id"]: p for p in self._api("GET", "/profiles")}
        names = self._client_names()
        mine = names.get(self.client, f"client {self.client}")
        for pid in pids:
            p = by_id.get(pid)
            if p is None:
                raise RuntimeError(f"No profile {pid}.")
            if p.get("client_id") != self.client:
                other = names.get(p.get("client_id")) if p.get("client_id") else None
                raise RuntimeError(f"Profile {pid} ({p['name']}) belongs to {other or 'no client'}, not {mine}. This chat works only for {mine}: "
                                   f"use one of {mine}'s sessions (clients() lists them).")

    def profile_start(self, pid: int, headless: bool = False, _live_count: int | None = None, wait: float = 0.0) -> dict:
        live = _live_count if _live_count is not None else len([p for p in self._live() if p["id"] != pid])
        if live >= self.max_live:
            raise RuntimeError(f"{live} profiles are already running (limit {self.max_live}: each is a full browser). Stop one with profile_stop, "
                               "or raise KESTREL_MAX_LIVE_PROFILES if this machine can take more.")
        self._api("POST", f"/profiles/{pid}/start", {"headless": headless})
        if wait <= 0:
            return {"ok": True, "note": "Starting. Poll agent_status(id) until it answers; Camoufox takes a few seconds to launch. Then call proxy_check(id) and ask the person about the proxy if it isn't connected."}
        # Wait here until the agent answers, so callers never poll a browser that is still booting
        # (each early poll would otherwise come back as a "not running" error).
        end = time.monotonic() + min(wait, 120.0)
        last = ""
        while True:
            try:
                st = self.status(pid)
                return {"ok": True, "running": True, "status": st,
                        "note": "Running with the agent attached. Next: proxy_check(id), and ask the person about the proxy if it isn't connected."}
            except RuntimeError as e:
                last = str(e)
            if time.monotonic() >= end:
                return {"ok": True, "running": False,
                        "note": f"Still launching after {int(wait)}s ({last}). Call agent_wait(id) to keep waiting."}
            time.sleep(2.0)

    def shared_limits(self) -> dict:
        """What's left of the team's shared DM / comment / post pool (all accounts together, last 24h)."""
        from . import shared
        try:
            return shared.usage(shared.brain())
        except Exception as e:
            raise RuntimeError(f"Couldn't read the team's limits: {e}")

    def proxy_check(self, pid: int) -> dict:
        """Is this profile's browser on a proxy? Says so plainly and what to ask the person. Never returns the address or credentials."""
        prof = next((p for p in self._api("GET", "/profiles") if p["id"] == pid), None)
        if prof is None:
            raise RuntimeError(f"No profile {pid}.")
        configured = bool(prof.get("proxy_host"))
        out: dict = {"id": pid, "name": prof.get("name"), "proxy_configured": configured, "proxy_host": prof.get("proxy_host") or None}
        live_on: bool | None = None
        if control.is_live(pid, self.home):
            net = self.status(pid).get("network") or {}
            live_on = net.get("proxied")
            out["running_on_proxy"] = live_on
            out["proxy_name"] = net.get("proxy_name") or None
        if configured and live_on is not False:
            out["verdict"] = "connected"
            out["ask_person"] = (f"Profile {pid} ({prof.get('name')}) is on a proxy ({prof.get('proxy_host')}). Keep it, or change it? "
                                 "If they want to change it, call proxy_open_app.")
        else:
            out["verdict"] = "not connected"
            out["ask_person"] = (f"Profile {pid} ({prof.get('name')}) is NOT on a proxy: Reddit sees the person's own IP. "
                                 "Ask: continue without one, or add a proxy now? If they want one, call proxy_open_app and wait for them to say it's saved, then call proxy_check again. "
                                 "A running profile needs a restart (profile_stop, profile_start) to pick up a new proxy.")
        out["note"] = "Ask the person and wait for their answer. Don't start campaign work on an unproxied account until they've chosen."
        return out

    def proxy_open_app(self, pid: int | None = None) -> dict:
        """Open the Kestrel app (Accounts page) in the person's browser so they can add or change a proxy themselves. Claude never handles the proxy's credentials."""
        import webbrowser
        url = self.base.rsplit("/v1", 1)[0] + "/#accounts"
        try:
            opened = webbrowser.open(url)
        except Exception:
            opened = False
        who = f" Profile {pid}: open its menu, choose Edit, and fill in Proxy (use Test to check it)." if pid is not None else ""
        return {"opened": bool(opened), "url": url,
                "note": f"Kestrel is at {url}.{who} Ask the person to tell you when it's saved, then call proxy_check again."
                        + ("" if opened else " Couldn't open a browser from here: give the person the URL.")}

    def profile_stop(self, pid: int) -> dict:
        self._api("POST", f"/profiles/{pid}/stop")
        return {"ok": True, "note": "Closing and syncing the profile."}

    # ---- the agent inside a running session (control channel) ----
    def _ctl(self, pid: int, method: str, path: str, body: dict | None = None, timeout: float = 130.0) -> dict:
        try:
            return control.request(pid, method, path, body, home=self.home, timeout=timeout)
        except KestrelError as e:
            raise RuntimeError(str(e))

    def status(self, pid: int) -> dict:
        return self._ctl(pid, "GET", "/kestrel/status", timeout=15.0)

    def wait(self, pid: int, seconds: float = 45.0) -> dict:
        """Block until the agent is idle (or `seconds` pass, max 120), then return its status. `last` holds the result."""
        end = time.monotonic() + min(max(seconds, 1.0), 120.0)
        st = self.status(pid)
        while st.get("state") != "idle" and time.monotonic() < end:
            time.sleep(2.0)
            st = self.status(pid)
        return st

    def op(self, pid: int, name: str, **args) -> dict:
        return self._ctl(pid, "POST", "/kestrel/op", {"op": name, "args": {k: v for k, v in args.items() if v is not None}})

    def _claude_writes(self, pid: int) -> None:
        """Finding is the agent's job, writing is Claude's. Every session driven from here is switched to writer=claude once, so the
        agent never writes a DM, comment or post of its own (it still reads Reddit, grades fit and queues leads)."""
        if pid not in self._claude_writes_on:
            self.op(pid, "settings_set", pairs={"writer": "claude"})
            self._claude_writes_on.add(pid)

    def _proxied(self, pid: int) -> bool | None:
        return (self.status(pid).get("network") or {}).get("proxied")

    def job(self, pid: int, kind: str, **args) -> dict:
        if self.require_proxy and self._proxied(pid) is not True:
            raise RuntimeError(f"Profile {pid} isn't confirmed to be on a proxy, and this server was started with --require-proxy. "
                               "Give the profile a proxy (profile_create proxy=...), or restart without the flag if the person accepts their own IP.")
        self._claude_writes(pid)
        out = self._ctl(pid, "POST", "/kestrel/job", {"kind": kind, "args": {k: v for k, v in args.items() if v is not None}}, timeout=20.0)
        return out | {"note": "Started. Use agent_wait(id) or agent_status(id); the result appears in `last`."}

    def run(self, pid: int, mode: str = "find", minutes: float | None = None) -> dict:
        if mode not in RUN_MODES:
            raise RuntimeError(f"mode must be one of {', '.join(RUN_MODES)}")
        if mode in SENDING_MODES and not self.send:
            raise RuntimeError("This server was started with --no-send, so only mode 'find' is allowed.")
        return self.job(pid, "run", mode=mode, minutes=minutes)

    def stop(self, pid: int) -> dict:
        return self._ctl(pid, "POST", "/kestrel/stop", {}, timeout=15.0)

    # ---- everything the agent can do ----
    def ops(self) -> list[str]:
        return _op_names()

    def agent_op(self, pid: int, name: str, args: dict | None = None) -> dict:
        """Any state operation (settings, product, subreddits, templates, leads, team memory...). Guarded where it matters."""
        args = dict(args or {})
        if name not in _op_names():
            raise RuntimeError(f"unknown op {name!r}; choices: {', '.join(_op_names())}")
        if name == "settings_set" and not self.allow_governor:
            hit = [k for k in (args.get("pairs") or {}) if k in GOVERNOR_KEYS]
            if hit or args.get("restart_warmup"):
                raise RuntimeError(f"{', '.join(hit) or 'warm-up'} limit how hard the account is pushed, so this server won't change "
                                   "it. Start it with --allow-governor if you really mean to.")
        return self.op(pid, name, **args)

    def agent_job(self, pid: int, kind: str, args: dict | None = None) -> dict:
        """Any browser job: run, setup, discover, send, post, replies, scan, submit, doctor."""
        args = dict(args or {})
        if kind not in _job_kinds():
            raise RuntimeError(f"unknown job {kind!r}; choices: {', '.join(_job_kinds())}")
        if kind in CONTACT_JOBS:
            self._need_send()
        if kind == "run":
            return self.run(pid, args.get("mode", "find"), args.get("minutes"))
        if kind == "reply":
            return self.reply(pid, args.get("username", ""), args.get("text", ""))
        if kind == "reply_comment":
            return self.reply_engagement(pid, args.get("id", ""), args.get("text", ""))
        if kind == "scan" and args.get("url"):
            _need_reddit(args["url"])
        return self.job(pid, kind, **args)

    # ---- campaigns: many accounts at once ----
    def profile_create(self, name: str, proxy: str = "", proxy_name: str = "", tags: list[str] | None = None, notes: str = "",
                       client: int | str | None = None) -> dict:
        """A new Reddit account profile, for `client` when given (then a proxy is required). Refused (412) until the Kestrel extension is
        installed: see extension_install."""
        cid = self.resolve_client(client)["id"] if client not in (None, "") else self.client
        if self.client is not None and cid != self.client:
            raise RuntimeError("This chat works only for one client; new sessions go to that client.")
        if cid is not None and not proxy.strip():
            raise RuntimeError("A client's browser session needs its own proxy. Ask the person for one (or to add it in the app with "
                               "proxy_open_app); never create a client session without one.")
        body = {"name": name, "proxy": proxy, "proxy_name": proxy_name, "tags": tags or [], "notes": notes,
                "start_url": "https://www.reddit.com/login", "client_id": cid}
        return self._api("POST", "/profiles", body)

    def extension_status(self) -> dict:
        return self._api("GET", "/extension")

    def extension_install(self) -> dict:
        return self._api("POST", "/extension/install")

    def _live(self) -> list[dict]:
        return [p for p in self.profiles() if p["live"]]

    def fleet(self) -> list[dict]:
        """One line per live profile: what it is doing, today's DMs against its cap, lead counts, any error, and `proxied` (is its browser on a proxy: false means that account is on the person's own IP). One call for the whole campaign."""
        out = []
        for p in self._live():
            try:
                st = self.status(p["id"])
                out.append({"id": p["id"], "name": p["name"], "state": st.get("state"), "job": st.get("job"), "last": st.get("last"),
                            "dms_today": (st.get("daily") or {}).get("count"), "cap": st.get("cap"), "leads": st.get("leads"),
                            "error": st.get("error"), "proxied": (st.get("network") or {}).get("proxied"),
                            "proxy_name": (st.get("network") or {}).get("proxy_name") or None,
                            "proxy_id": (st.get("network") or {}).get("proxy_id") or None})
            except RuntimeError as e:
                out.append({"id": p["id"], "name": p["name"], "error": str(e)})
        for row, why in self._fleet_warnings(out).items():
            next(r for r in out if r["id"] == row)["warning"] = why
        return out

    @staticmethod
    def _fleet_warnings(rows: list[dict]) -> dict[int, str]:
        """Per profile id: why this account is at risk. Accounts on one IP get linked by Reddit; an unproxied one is on the person's own IP."""
        out: dict[int, str] = {}
        by_proxy: dict[str, list[int]] = {}
        for r in rows:
            if r.get("proxied") is False:
                out[r["id"]] = "not on a proxy: this account uses the person's own IP"
            elif r.get("proxy_id"):
                by_proxy.setdefault(r["proxy_id"], []).append(r["id"])
        for ids in by_proxy.values():
            if len(ids) > 1:
                for i in ids:
                    out[i] = f"shares one proxy with profile(s) {', '.join(str(x) for x in ids if x != i)}: Reddit links accounts on the same IP. Give each its own."
        return out

    # ---- many profiles at once ----
    def profiles_start(self, ids: list[int], headless: bool = False, stagger: float = 6.0, wait: float = 45.0) -> dict:
        """Start several profiles one after another (staggered, so they don't all appear at once), then wait until each answers. A profile that
        fails to start doesn't stop the others."""
        ids = list(dict.fromkeys(int(i) for i in ids))
        if not ids:
            raise RuntimeError("Give at least one profile id.")
        base = len(self._live())
        started: list[dict] = []
        n_started = 0
        for i, pid in enumerate(ids):
            if i:
                time.sleep(min(max(stagger, 0.0), 20.0))
            try:
                self.profile_start(pid, headless, _live_count=base + n_started)
                started.append({"id": pid, "started": True})
                n_started += 1
            except RuntimeError as e:
                started.append({"id": pid, "started": False, "error": str(e)})
        pending = {r["id"] for r in started if r["started"]}
        end = time.monotonic() + min(max(wait, 0.0), 120.0)
        while pending and time.monotonic() < end:
            for pid in list(pending):
                try:
                    self.status(pid)
                    pending.discard(pid)
                except RuntimeError:
                    pass  # not up yet
            if pending:
                time.sleep(2.0)
        for r in started:
            r["ready"] = bool(r["started"]) and r["id"] not in pending
        rows = self.fleet() if any(r["ready"] for r in started) else []
        return {"profiles": started, "warnings": [f"profile {i}: {w}" for i, w in self._fleet_warnings(rows).items()]}

    def profiles_stop(self, ids: list[int]) -> list[dict]:
        out = []
        for pid in dict.fromkeys(int(i) for i in ids):
            try:
                out.append({"id": pid, **self.profile_stop(pid)})
            except RuntimeError as e:
                out.append({"id": pid, "error": str(e)})
        return out

    def fleet_dispatch(self, tasks: list[dict]) -> list[dict]:
        """Different jobs on different profiles in one call, e.g. find on one, replies on another, dm on a third. Each task is {id, kind, args}
        and goes through exactly the checks agent_job does; one failing doesn't stop the rest."""
        out = []
        for t in tasks:
            try:
                pid, kind = int(t["id"]), str(t["kind"])
            except (KeyError, TypeError, ValueError):
                out.append({"error": f"each task needs an id and a kind, got {t!r}"})
                continue
            try:
                out.append({"id": pid, "kind": kind, **self.agent_job(pid, kind, t.get("args"))})
            except RuntimeError as e:
                out.append({"id": pid, "kind": kind, "error": str(e)})
        return out

    def fleet_wait(self, ids: list[int] | None = None, seconds: float = 60.0) -> dict:
        """Wait (up to `seconds`, max 120) until the given profiles, or all running ones, are idle. Returns each one's state."""
        end = time.monotonic() + min(max(seconds, 1.0), 120.0)
        want = {int(i) for i in ids} if ids else None
        while True:
            rows = [r for r in self.fleet() if want is None or r["id"] in want]
            busy = [r["id"] for r in rows if r.get("state") not in ("idle", None)]
            if not busy or time.monotonic() >= end:
                return {"profiles": rows, "still_running": busy}
            time.sleep(3.0)

    def review_queue(self, limit: int = 40) -> dict:
        """Everything waiting on Claude across the live profiles: draft DMs, pending comments, people who wrote back and wait for an answer, and unanswered replies to our comments/posts, tagged with the profile."""
        drafts, comments, answers, engaged = [], [], [], []
        for p in self._live():
            try:
                answers += [{"profile": p["id"], "account": p["name"], **l} for l in self.leads(p["id"], "replied")]
                engaged += [{"profile": p["id"], "account": p["name"], **e} for e in self.engagements(p["id"], "new")]
                drafts += [{"profile": p["id"], "account": p["name"], **l} for l in self.leads(p["id"], "draft")]
                comments += [{"profile": p["id"], "account": p["name"], **o} for o in self.opportunities(p["id"]) if o["status"] == "pending"]
            except RuntimeError:
                continue
        drafts.sort(key=lambda l: -(l.get("fit") or 0))
        return {"draft_dms": drafts[:limit], "pending_comments": comments[:limit], "people_waiting_for_an_answer": answers[:limit],
                "unanswered_engagement": engaged[:limit],
                "totals": {"draft_dms": len(drafts), "pending_comments": len(comments), "people_waiting_for_an_answer": len(answers),
                           "unanswered_engagement": len(engaged)}}

    def fleet_run(self, ids: list[int], mode: str = "find", minutes: float | None = None) -> list[dict]:
        """Start the same job on several profiles. A busy or missing one doesn't stop the rest: each gets its own result."""
        out = []
        for pid in ids:
            try:
                out.append({"id": pid, **self.run(pid, mode, minutes)})
            except RuntimeError as e:
                out.append({"id": pid, "error": str(e)})
        return out

    # ---- supervision: the review queue ----
    def leads(self, pid: int, status: str | None = None) -> list[dict]:
        keep = ("username", "subreddit", "fit", "status", "reason", "intent", "post_title", "post_url", "snippet", "message", "error",
                "created_at", "sent_at", "reply_text", "replied_at", "thread", "conversation", "problem", "specifics")
        return [{k: l.get(k) for k in keep} for l in self.op(pid, "leads_list", status=status)["leads"]]

    def opportunities(self, pid: int) -> list[dict]:
        return self.op(pid, "opps_list")["opportunities"]

    def _need_send(self) -> None:
        if not self.send:
            raise RuntimeError("This server was started with --no-send.")

    # ---- finding is Claude's job too: it queues what it found, the same way it queues what it writes ----
    def leads_add(self, pid: int, leads: list[dict]) -> dict:
        """Queue people Claude found (in its own browsing, searches or Claude-in-browser). Each lead must carry the evidence: the thread and
        their own words. Anyone already a lead, already contacted, a teammate's lead, or one of our own accounts is skipped."""
        if not leads:
            raise RuntimeError("Give at least one lead.")
        if len(leads) > 100:
            raise RuntimeError("At most 100 leads per call: split the list.")
        clean = []
        for l in leads:
            if not isinstance(l, dict) or not (l.get("username") or "").strip():
                raise RuntimeError(f"each lead needs a username, got {l!r}")
            if not (l.get("snippet") or l.get("reason")):
                raise RuntimeError(f"u/{l['username']}: say why they're a lead (snippet = their own words, reason = why they fit). A bare username isn't evidence.")
            if l.get("post_url"):
                _need_reddit(l["post_url"])
            clean.append({**l, "source": l.get("source") or "claude"})
        return self.op(pid, "leads_add", leads=clean)

    # ---- engagement in any form, and the whole conversation ----
    def engagements(self, pid: int, status: str | None = None) -> list[dict]:
        """Replies to our comments and posts, and mentions, each with the post and the chain of comments it sits in."""
        return self.op(pid, "engagements_list", status=status)["engagements"]

    def read_conversation(self, pid: int, username: str) -> dict:
        """Read the whole direct conversation with someone (private messages and chat, oldest first). Start-then-poll like any job;
        the result is on the lead as `conversation`."""
        return self.job(pid, "read_chat", username=username)

    def reply_engagement(self, pid: int, eid: str, text: str) -> dict:
        """Answer, in public and under their comment, someone who replied to us or mentioned us."""
        self._need_send()
        if not (text or "").strip():
            raise RuntimeError("The reply is empty.")
        e = next((x for x in self.engagements(pid) if x["id"] == eid), None)
        if not e:
            raise RuntimeError(f"No engagement {eid}. List them with engagements.")
        if e["status"] != "new":
            raise RuntimeError(f"That one is already {e['status']}.")
        return self.job(pid, "reply_comment", id=eid, text=text)

    # ---- Claude writes: comments, posts, replies ----
    def opportunity_add(self, pid: int, url: str, draft: str, subreddit: str = "", title: str = "") -> dict:
        _need_reddit(url)
        return self.op(pid, "opp_add", url=url, draft=draft, subreddit=subreddit or None, title=title or None)

    def idea_add(self, pid: int, subreddit: str, title: str, body: str = "", angle: str = "") -> dict:
        return self.op(pid, "idea_add", subreddit=subreddit, title=title, body=body, angle=angle or None)

    def submit_post(self, pid: int, idea_id: str) -> dict:
        self._need_send()
        return self.job(pid, "submit", id=idea_id)

    def reply(self, pid: int, username: str, text: str) -> dict:
        """Answer someone who replied to our DM. Only people who wrote first can be answered: this can't start a cold conversation."""
        self._need_send()
        if not (text or "").strip():
            raise RuntimeError("The reply is empty.")
        lead = next((l for l in self.leads(pid) if l["username"].lower() == username.lower()), None)
        if not lead:
            raise RuntimeError(f"No lead u/{username}.")
        if lead["status"] != "replied":
            raise RuntimeError(f"u/{username} is '{lead['status']}'. You can only answer people who replied (run agent_job replies, then read leads status='replied').")
        return self.job(pid, "reply", username=lead["username"], text=text)

    def send_lead(self, pid: int, username: str) -> dict:
        self._need_send()
        lead = next((l for l in self.leads(pid) if l["username"].lower() == username.lower()), None)
        if not lead:
            raise RuntimeError(f"No lead u/{username}.")
        if lead["status"] != "ready":
            raise RuntimeError(f"u/{username} is '{lead['status']}'. Only approved (ready) leads can be sent: review it, then lead_approve.")
        return self.job(pid, "send", username=lead["username"])

    def post_comment(self, pid: int, opp_id: str) -> dict:
        self._need_send()
        opp = next((o for o in self.opportunities(pid) if o["id"] == opp_id), None)
        if not opp:
            raise RuntimeError(f"No comment opportunity {opp_id}.")
        if opp["status"] != "pending":
            raise RuntimeError(f"That comment is already {opp['status']}.")
        return self.job(pid, "post", id=opp_id)


INSTRUCTIONS = (
    "Kestrel runs Reddit outreach inside its own Camoufox browser profiles, and only on Reddit. WHO DOES WHAT: YOU do the thinking, all of it. "
    "You find the people (research communities, read threads, grade fit), you write every DM, comment, post and reply, and you read what "
    "people write back. Kestrel is your hands: it holds the accounts, sends within each account's limits and the team's shared limits, "
    "reads the inbox, and remembers who was already contacted so nobody is messaged twice. Call playbooks() first and follow the one "
    "that matches the request. "
    "To find: read Reddit with whatever you have (browse_reddit_feed / read_reddit_thread, the agent_job scan job on a profile, or your own "
    "web tools or browser), judge fit yourself, then queue people with leads_add (their own words and why they fit) and comment targets "
    "with opportunity_add. Never queue someone you haven't read. "
    "Before writing, read the context: agent_op product_show (what we sell), then for a lead its post_title, snippet, reason and thread "
    "(leads), for a comment the thread (opportunities, or read_reddit_thread). Write like a person: refer to THEIR words, one clear "
    "thing, honest about who we are, short, no link in a first DM, no template feel. Then lead_edit -> lead_approve -> send_lead. "
    "To read replies: agent_job replies, then leads(status='replied'); answer with reply_dm. "
    "The browser refuses every site but Reddit. Daily cap, active hours and pacing are enforced inside the browser session and "
    "cannot be changed from here. If a call says the agent is busy, wait; one job at a time per session. "
    "post_reddit_comment and send_reddit_dm act directly in a standalone profile; they obey the same limits, but prefer "
    "send_lead / post_comment. "
    "CLIENTS: Kestrel runs outreach for the clients of the person you're talking to (their agency; speak to them as \"you\", their business as \"we\"/\"our\", never \"the agency\"). Each client has its own browser sessions (profiles), each on its own proxy, "
    "and its own product (set up on one of its sessions, then shared to the client's other sessions with agent_op team_publish). Call "
    "clients() first. TO-DO: todos() is the team's list of recurring operations: check it each day, do only the 'due' items exactly as their how-to says, tick each off with todo_done(id, note), and never guess how to do one marked needs_how. DOCUMENTS: every invoice and agreement belongs to one of the clients in clients(): pass their exact name. If the person names someone who isn't a client yet, ask whether to add them (client_add) first; never make a document for a non-client. Pigeon doesn't charge GST or any tax right now: never add it, never ask about it. invoice_create and agreement_create make PDF invoices and agreements and open a preview for the person; collect the details first (ask, don't guess), and if `missing` comes back, ask for those and make it again. Our own details live in billing_details. documents() lists what's been made, document_open(id) shows one, document_status marks it sent/paid/signed. EMAILS: two emails go to a client's point of contact (client_contact saves their name and email), from aman@trypigeon.in: 'welcome' (agreement and invoice attached) once both are made, and 'tracker' (the live tracker and Calendly link) after the invoice is paid. email_draft writes one; show it word for word and send it with email_send only after the person says so, every time. When an invoice is marked paid, ask whether to send that client the tracker email. TRACKERS: every client has a Google Sheet tracker (sheet_url in clients()) that logs our Reddit work for them; tracker_log(client) gives the rows to add and client_sheet(client, url) saves a new sheet's link. When the person asks to see, open or preview a client's tracker, call tracker_open(client): it opens the live sheet for them in a Kestrel tab. Never say there's no preview. Read and change a tracker's DATA (rows below the header, the Overview's input cells) with your Google Sheets tools if you have them (e.g. Composio), then tracker_open so they see it. A tracker's FORMAT is locked: never change its columns, headers, tabs, formatting or the Overview's formulas; that needs Aman's approval. LINKEDIN: the LinkedIn agent works Lakshya's and Thea's LinkedIn accounts (openers, follow-ups, replies, call links, demo lists). linkedin_status first. It runs in dry run until the person says to go live; only one agent may send on an account, so Kestrel refuses to go live while Lakshya's own agent is still sending (linkedin_compare shows the two side by side). A 'win' is someone who said yes: offer to add them as a client (client_add, client_contact) and make their invoice and agreement; prices are decided per deal, so ask the person for the price, never assume one. Then linkedin_win_done. Flags are replies only a person should answer: show them. DEMO LISTS: when someone on LinkedIn wants the free list, Kestrel builds it by itself (linkedin_lists shows them; a person approves each with linkedin_approve_list before it goes out). For a lead list for any other product, follow Aman's reddit-leads skill: `kestrel leads skill` prints where its SKILL.md is; read it and do every Reddit read with `kestrel leads` commands. Nothing in it posts or sends. LIVE: activity() shows what every session is doing right now and what the team just did; already_handled(kind, targets) says which people or threads any account already handled or is handling: check it before queueing, writing or commenting, and only work on the free ones. client_run starts the agent on all of a client's sessions at once; client_stop stops them. When the person names a client, work ONLY on that client's sessions and its product: never use one client's "
    "account, product or wording for another. When they ask for something across all clients, go client by client, keep each "
    "client's work on its own sessions, and report per client. Sessions under '(no client)' are not for client work.")


def _server_class():
    try:
        from mcp.server.mcpserver import MCPServer as Server  # mcp 2.x
    except ImportError:
        from mcp.server.fastmcp import FastMCP as Server  # mcp 1.x
    return Server


def _tool_error():
    try:
        from mcp.server.mcpserver.exceptions import ToolError  # mcp 2.x
    except ImportError:
        from mcp.server.fastmcp.exceptions import ToolError  # mcp 1.x
    return ToolError


def build_server(backend: Backend):
    """A server with only the orchestrator tools (the tests use this; `kestrel mcp` uses mcp_server.server, which has these too)."""
    srv = _server_class()("kestrel", instructions=INSTRUCTIONS)
    register(srv, backend)
    return srv


def register(srv, backend: Backend) -> None:
    """Add the orchestrator tools to `srv`. Tool functions are thin: Backend does the work, in a thread so a slow call never stalls the stdio loop."""
    def scoped(k: dict) -> list[int]:
        """The profile ids a call is about: `id`, `ids`, or each task's `id` (fleet_dispatch)."""
        out = [k["id"]] if isinstance(k.get("id"), int) else []
        out += [int(i) for i in (k.get("ids") or []) if str(i).isdigit()]
        out += [int(t["id"]) for t in (k.get("tasks") or []) if isinstance(t, dict) and str(t.get("id", "")).isdigit()]
        return out

    def tool(fn):
        @functools.wraps(fn)  # keeps the real signature, which is what the SDK turns into the tool's input schema
        async def wrapped(*a, **k):
            try:
                if backend.client is not None:
                    await asyncio.to_thread(backend.check_scope, scoped(k))
                return await asyncio.to_thread(fn, *a, **k)
            except RuntimeError as e:
                # The SDK hides the text of ordinary exceptions from the client; a ToolError's text reaches Claude. Every message
                # Backend raises ("the app isn't running", "approve it first", "only Reddit"...) is written for Claude to read.
                raise _tool_error()(str(e)) from e
        return srv.tool()(wrapped)

    b = backend

    @tool
    def playbooks() -> list[dict]:
        """START HERE. Every kind of job you can be asked to do with Kestrel (onboard an account, set up the product, find leads, write DMs, comment, handle replies, publish a post, run a multi-account campaign, report, handle incidents...), each with a one-line 'when'. Then call playbook(name)."""
        from .playbooks import catalog
        return catalog()

    @tool
    def playbook(name: str) -> dict:
        """One playbook: the exact tool calls to make, in order, with example arguments (<id> = profile id), what to check, when to stop, and the rules that apply to all of them. Follow it, adapting the arguments."""
        from .playbooks import get
        try:
            return get(name)
        except KeyError as e:
            raise RuntimeError(str(e.args[0]))

    @tool
    def client_run(client: str | None = None, mode: str = "find", minutes: float | None = None) -> dict:
        """Start the agent on ALL of one client's browser sessions at once: opens the ones that aren't open (up to the running-browser
        limit) and runs `mode` (find, dm, full...) on each. `client` is a name or id (omit it in a chat locked to one client). Returns,
        per session, running / started / waiting for a slot / skipped and why. Check its product first (agent_op product_show)."""
        return b.client_run(client, mode, minutes)

    @tool
    def client_stop(client: str | None = None, close_browsers: bool = False) -> dict:
        """Stop the agent on every open session of one client. close_browsers=true also closes and saves them, freeing browser slots."""
        return b.client_stop(client, close_browsers)

    @tool
    def activity(client: str | None = None, minutes: float = 60) -> dict:
        """LIVE: every session working right now (what it's doing) and what the team did in the last `minutes`, across all accounts.
        Call it before starting work and between batches, so you never start what another session is already doing."""
        return b.activity(client, minutes)

    @tool
    def already_handled(kind: str, targets: list[str]) -> dict:
        """Before you queue, write to, or comment on anything: which of these the team already handled or is handling right now.
        kind: dm/lead/reply (targets = usernames) or comment/upvote (targets = thread links) or post (titles). Work only on 'free'."""
        return b.already_handled(kind, targets)

    @tool
    def todos() -> dict:
        """The team's to-do list: the recurring operations (daily, weekly, once). Check it at the start of each day. Returns what's due
        today and every item with its state: due, done, unscheduled, or needs_how (no instructions yet: never guess those)."""
        return b.todos()

    @tool
    def todo_done(id: int, note: str) -> dict:
        """Tick a to-do off once you've done it, with a short note saying what you did. Refused for items that have no how-to yet."""
        return b.todo_done(id, note)

    @tool
    def profiles() -> list[dict]:
        """List Kestrel browser profiles (id, name, os, running, client, live = a session is attached on this machine)."""
        return b.profiles()

    @tool
    def clients() -> list[dict]:
        """Your person's clients (the ones their agency works for), each with its notes and its browser sessions (profile ids). Work for a client happens ONLY on its own
        sessions. Call this first whenever the person names a client, or asks for something across all clients."""
        return b.clients()

    @tool
    def profile_start(id: int) -> dict:
        """Open a profile's browser in a normal window on this computer, with the Kestrel agent attached, and wait (up to 60s) until it is running. Returns the agent's status, so there is no need to poll agent_status afterwards."""
        return b.profile_start(id, wait=60.0)

    @tool
    def tracker_log(client: str | None = None, days: float = 8) -> dict:
        """A client's activity for its Google Sheet tracker: every comment, post and DM its sessions made in the last `days`, with the
        text, links, subreddit and the Reddit username. Use it for the 'tracker' to-dos."""
        return b.tracker_log(client, days)

    @tool
    def client_add(name: str, notes: str = "") -> dict:
        """Add a new client (only when the person asks for it, or agrees when you ask). Everything for a client hangs off this:
        their browsers, tracker sheet, invoices and agreements. Use the name they go by (e.g. the person or the brand)."""
        return b.client_add(name, notes)

    @tool
    def billing_details(updates: dict | None = None) -> dict:
        """Our details printed on every invoice (contact phone, email, address; beneficiary, bank, account number, IFSC,
        SWIFT/BIC, UPI; payment days, first invoice number). No arguments: read them and see
        what's missing. updates: {field: value} to save the ones the person gives you."""
        return b.billing_details(updates)

    @tool
    def invoice_create(client: str, items: list[dict], client_company: str = "", client_phone: str = "", client_address: str = "",
                       client_email: str = "", date: str = "", due_date: str = "", due_days: int | None = None,
                       processing_fee: float = 0, number: str = "", notes: str = "",
                       currency: str = "", replace: bool = False) -> dict:
        """Make Pigeon's invoice (PDF, Pigeon's own layout) for one of your clients (client: their name exactly as in clients())
        and open its preview for the person. items: [{"description",
        "quantity" (default 1), "rate"}], e.g. [{"description": "Pigeon 6 Week Pilot", "quantity": 1, "rate": 3000}].
        Billed to: client_company (the legal name, as they write it), client_phone, client_address. date / due_date:
        YYYY-MM-DD (default today, and due after our payment days). Pigeon doesn't charge GST or any tax: never add it, never
        ask about it; the amount is the full amount.
        Numbers run in order by themselves. currency: e.g. "USD" for this invoice (default ours, INR). To fix a draft, pass its
        number with replace=True: it's remade under the same number. Ask for what you don't know; anything still missing comes
        back in `missing`."""
        return b.invoice_create(client=client, items=items, client_company=client_company, client_phone=client_phone,
                                client_address=client_address, client_email=client_email, date=date,
                                due_date=due_date, due_days=due_days, processing_fee=processing_fee, number=number,
                                notes=notes, currency=currency, replace=replace)

    @tool
    def agreement_create(client: str, start_date: str, n_dms: int, n_comments: int, n_posts: int, fee: str, n_weeks: int = 4,
                         client_company: str = "", number: str = "", replace: bool = False) -> dict:
        """Make Pigeon's Reddit marketing services agreement for one of your clients (client: their name exactly as in clients();
        add them first if they aren't one) (PDF, Pigeon's own wording and layout) and open its
        preview for the person. Its 7 fields: the client's name on the title (client_company if it differs from client),
        start_date (YYYY-MM-DD), n_weeks (4 or 6 only), n_dms, n_comments, n_posts (numbers over the whole engagement) and
        fee (e.g. "INR 40,000", "USD 100", or a plain amount in INR). All are needed: ask for any you don't have; it won't be made
        half-filled. To fix a draft, pass its number with replace=True: it's remade under the same number."""
        return b.agreement_create(client=client, start_date=start_date, n_weeks=n_weeks, n_dms=n_dms, n_comments=n_comments,
                                  n_posts=n_posts, fee=fee, client_company=client_company, number=number, replace=replace)

    @tool
    def documents(client: str | None = None, kind: str | None = None) -> dict:
        """Invoices and agreements made so far (newest first), optionally for one client or one kind ("invoice"/"agreement")."""
        return b.documents(client, kind)

    @tool
    def document_open(id: int) -> dict:
        """Show the person a document: opens its preview in a Kestrel tab, with buttons to open the PDF or show it in Finder."""
        return b.document_open(id)

    @tool
    def document_delete(id: int, forever: bool = False) -> dict:
        """Delete an invoice or agreement the person asked you to delete (say which one first if there's any doubt). Its PDF goes to
        Kestrel's documents trash; forever=True erases the file instead (only when they ask for that). An invoice's number is
        never reused."""
        return b.document_delete(id, forever)

    @tool
    def document_status(id: int, status: str) -> dict:
        """Mark a document: invoices draft / sent / paid / cancelled; agreements draft / sent / signed / cancelled."""
        return b.document_status(id, status)

    @tool
    def linkedin_status() -> dict:
        """The LinkedIn agent (Lakshya's and Thea's accounts): running or not, dry run or live, sign-ins, people who said yes (wins),
        replies that need a person (flags), what it sent or would have sent, and whether Lakshya's own agent is still sending."""
        return b.linkedin_status()

    @tool
    def linkedin_activity(hours: float = 24) -> list:
        """Everything the LinkedIn agent did (or, in dry run, would have done) in the last `hours`: replies read, messages, flags, wins."""
        return b.linkedin_activity(hours)

    @tool
    def linkedin_compare(hours: float = 48) -> dict:
        """Dry run vs Lakshya's live agent on the same people: what both sent, only his, only Kestrel's. Use it before going live."""
        return b.linkedin_compare(hours)

    @tool
    def linkedin_start() -> dict:
        """Start the LinkedIn agent in the background (it stays on, restarts by itself). It keeps its mode: dry run unless gone live."""
        return {"result": b.linkedin_action("start")}

    @tool
    def linkedin_stop() -> dict:
        """Stop the LinkedIn agent."""
        return {"result": b.linkedin_action("stop")}

    @tool
    def linkedin_login(accounts: list[str] | None = None) -> dict:
        """Open each LinkedIn account's own Chrome window (or just the named ones) so the person can sign in. They sign in themselves."""
        return {"result": b.linkedin_action("login", {"accounts": accounts or []})}

    @tool
    def linkedin_check() -> dict:
        """Which LinkedIn account each Chrome window is signed in as."""
        return {"result": b.linkedin_action("check")}

    @tool
    def linkedin_go_live() -> dict:
        """Turn dry run off: the agent starts SENDING on LinkedIn. Only when the person's latest message asks to go live. Kestrel refuses
        while Lakshya's own agent has sent anything in the last 48h, or before a signed-in dry run; say why and what to do."""
        return b.linkedin_go_live()

    @tool
    def linkedin_dry_run() -> dict:
        """Back to dry run: the agent keeps reading and deciding but sends nothing."""
        return {"result": b.linkedin_action("dry")}

    @tool
    def linkedin_do_not_contact(name: str, remove: bool = False) -> dict:
        """Add a person (full name) to the LinkedIn do-not-contact list, or take them off it with remove=true."""
        return {"do_not_contact": b.linkedin_action("do_not_contact", {"name": name, "remove": remove})}

    @tool
    def linkedin_import(folder: str) -> dict:
        """Bring Lakshya's data from a folder on this Mac: targets.json, config.json (lists only) and pigeon.db. Stays in dry run."""
        return {"result": b.linkedin_action("import", {"folder": folder})}

    @tool
    def linkedin_lists() -> dict:
        """Demo lists: who is waiting for one, which are being built, which are ready for a look (review), approved, and sent.
        Each is a Reddit lead list made with Aman's reddit-leads skill, then turned into the list they get by Lakshya's process."""
        return b.linkedin_action("lists")

    @tool
    def linkedin_approve_list(file: str, for_name: str | None = None) -> dict:
        """Approve a finished demo list (a file name from linkedin_lists' review): it goes out on LinkedIn to whoever asked, with
        Lakshya's list message, on the next check (only once Kestrel is live). for_name: the person's full name when it isn't clear."""
        return {"result": b.linkedin_action("approve_list", {"file": file, "for_name": for_name or ""})}

    @tool
    def linkedin_make_list(name: str, account: str | None = None) -> dict:
        """Make a demo list for someone already talking to us on LinkedIn (their full name; account: Lakshya or Thea). Kestrel reads
        their thread, finds the brand's site, runs the reddit-leads skill, then Lakshya's process. Takes up to an hour."""
        return {"result": b.linkedin_action("make_list", {"name": name, "account": account or ""})}

    @tool
    def linkedin_win_done(urn: str) -> dict:
        """Take a yes off the wins list once it's dealt with (client added, documents made). `urn` is from linkedin_status wins."""
        return {"wins_left": b.linkedin_action("win_done", {"urn": urn})}

    @tool
    def document_rename(id: int, name: str) -> dict:
        """Rename a document: its PDF file gets the new name (".pdf" added), and that's the name shown in Kestrel and used when it
        is downloaded or emailed. The number printed inside it doesn't change."""
        return b.document_rename(id, name)

    @tool
    def client_contact(client: str | None = None, poc_name: str | None = None, poc_email: str | None = None) -> dict:
        """A client's point of contact, who our emails go to. Just client: read it. With poc_name / poc_email: save them."""
        return b.client_contact(client, poc_name, poc_email)

    @tool
    def email_draft(client: str | None, kind: str) -> dict:
        """Write one of the two client emails as a draft, from aman@trypigeon.in to the client's point of contact. kind "welcome":
        the agreement and invoice attached, hoping to get started. kind "tracker": after they've paid, the live tracker link
        (updated every 24 hours) and the Calendly link for the onboarding call. Nothing is sent: show the draft, then email_send."""
        return b.email_draft(client, kind)

    @tool
    def email_edit(id: int, subject: str | None = None, body: str | None = None) -> dict:
        """Change an unsent draft's subject or body (the person's wording, exactly)."""
        return b.email_edit(id, subject, body)

    @tool
    def email_send(id: int) -> dict:
        """Send a draft exactly as the person saw it. Only after they have read it and said to send it, every time."""
        return b.email_send(id)

    @tool
    def emails(client: str | None = None) -> dict:
        """Emails written and sent to clients, newest first, optionally for one client."""
        return b.emails(client)

    @tool
    def tracker_open(client: str | None = None) -> dict:
        """Show the person a client's Google Sheet tracker: opens it in a Kestrel tab in VS Code, read-only. Use it whenever they ask
        to see, open or preview a client's tracker or sheet, and after you change one. It updates live as the sheet changes."""
        return b.tracker_open(client)

    @tool
    def client_sheet(client: str | None, url: str) -> dict:
        """Save (or with url="" clear) the link to a client's Google Sheet tracker, after you've made it from the template."""
        return b.client_sheet(client, url)

    @tool
    def shared_limits() -> dict:
        """The team's SHARED pool of DMs, comments and posts: used, cap and left per kind over the last 24 hours, across every account together. Check it before planning a batch: when `left` is 0 the server refuses that kind from any account. cap=None means no limit is set."""
        return b.shared_limits()

    @tool
    def proxy_check(id: int) -> dict:
        """Is this profile's browser on a proxy? Returns connected / not connected and a question for the person: keep the proxy, or add/change one. ALWAYS call this before starting work on a profile, and ask the person if it isn't on a proxy."""
        return b.proxy_check(id)

    @tool
    def proxy_open_app(id: int | None = None) -> dict:
        """Open the Kestrel app in the person's browser so they can add or change the profile's proxy themselves (credentials never pass through you). Call it only when they say they want to; then wait for them to confirm and call proxy_check again."""
        return b.proxy_open_app(id)

    @tool
    def profile_stop(id: int) -> dict:
        """Close the profile's browser and sync it."""
        return b.profile_stop(id)

    @tool
    def agent_status(id: int) -> dict:
        """The agent's state (idle/running/stopping), current job, last result or error, today's DM count vs the cap, lead counts, recent log."""
        return b.status(id)

    @tool
    def agent_wait(id: int, seconds: float = 45) -> dict:
        """Wait up to `seconds` (max 120) for the agent to become idle, then return its status. If still running, call again."""
        return b.wait(id, seconds)

    @tool
    def agent_setup(id: int, url: str, extra: str = "") -> dict:
        """One-time: read the product's website, build the ICP, and pick subreddits. Runs as a job."""
        return b.job(id, "setup", url=url, extra=extra or None)

    @tool
    def agent_run(id: int, mode: str = "find", minutes: float | None = None) -> dict:
        """Start the agent. mode: 'find' (browse, score, draft; contacts nobody), 'dm' (send approved DMs), 'full' (both)."""
        return b.run(id, mode, minutes)

    @tool
    def agent_job(id: int, kind: str, args: dict | None = None) -> dict:
        """Start any browser job. kind: run {mode, minutes}, setup {url, extra, no_discover}, discover, scan {url (reddit.com only), no_score},
        replies, doctor, send {username}, post {id}, submit {id, force} (a new post from the ideas list). One job at a time per session."""
        return b.agent_job(id, kind, args)

    @tool
    def agent_ops() -> list[str]:
        """Names of every state operation `agent_op` accepts (settings, product, subreddits, templates, leads, ideas, team memory...)."""
        return b.ops()

    @tool
    def agent_op(id: int, op: str, args: dict | None = None) -> dict:
        """Run any state operation on a session, e.g. product_set {fields}, subs_edit, template_set, template_spin, leads_import,
        ideas_generate, team_publish, settings_set {pairs}. Limits (daily cap, active hours, pacing) are refused unless the server has --allow-governor."""
        return b.agent_op(id, op, args)

    @tool
    def profile_create(name: str, proxy: str = "", proxy_name: str = "", tags: list[str] | None = None, notes: str = "",
                       client: str | None = None) -> dict:
        """Add a Reddit account profile (its own fingerprint and proxy). `client` (name or id) files it under that client, and then a proxy
        is required: every client session runs on its own. Refused until the Kestrel extension is installed: call extension_install first."""
        return b.profile_create(name, proxy, proxy_name, tags, notes, client)

    @tool
    def extension_status() -> dict:
        """Is the Kestrel extension installed (every profile loads it, and profiles can't be created without it)?"""
        return b.extension_status()

    @tool
    def extension_install() -> dict:
        """Install the Kestrel extension so profiles can be created. Safe to repeat; it also updates it."""
        return b.extension_install()

    @tool
    def fleet() -> list[dict]:
        """The whole campaign at a glance: for every running profile, its state, job, DMs today vs cap, lead counts, errors, whether it is on a proxy, and a `warning` if it shares a proxy with another account or has none."""
        return b.fleet()

    @tool
    def review_queue(limit: int = 40) -> dict:
        """Everything waiting on you across all running profiles: draft DMs (best fit first) and pending comments."""
        return b.review_queue(limit)

    @tool
    def profiles_start(ids: list[int], stagger_seconds: float = 6.0, wait_seconds: float = 45.0) -> dict:
        """Start several profiles at once, one after another (staggered), and wait until each answers. Each should have its OWN proxy: the result warns about accounts that share one or have none. Limited to KESTREL_MAX_LIVE_PROFILES running at a time."""
        return b.profiles_start(ids, stagger=stagger_seconds, wait=wait_seconds)

    @tool
    def profiles_stop(ids: list[int]) -> list[dict]:
        """Stop several profiles (closes and syncs each)."""
        return b.profiles_stop(ids)

    @tool
    def fleet_dispatch(tasks: list[dict]) -> list[dict]:
        """Different jobs on different profiles in one call. tasks = [{"id": 7, "kind": "run", "args": {"mode": "find"}}, {"id": 8, "kind": "replies"}, ...]. Each goes through the same checks as agent_job; one failing doesn't stop the others."""
        return b.fleet_dispatch(tasks)

    @tool
    def fleet_wait(ids: list[int] | None = None, seconds: float = 60) -> dict:
        """Wait until the given profiles (default: all running) are idle, up to `seconds` (max 120), then return each one's state and which are still running. Call again if some still are."""
        return b.fleet_wait(ids, seconds)

    @tool
    def fleet_run(ids: list[int], mode: str = "find", minutes: float | None = None) -> list[dict]:
        """Start the same run on several running profiles. Each gets its own result, so one busy account doesn't stop the others."""
        return b.fleet_run(ids, mode, minutes)

    @tool
    def agent_stop(id: int) -> dict:
        """Stop whatever the agent is doing, mid-action."""
        return b.stop(id)

    @tool
    def leads(id: int, status: str | None = None) -> list[dict]:
        """The lead queue. status: queued, draft (written, awaiting your review), ready (approved), sent, replied, skipped, failed."""
        return b.leads(id, status)

    @tool
    def lead_edit(id: int, username: str, message: str) -> dict:
        """Rewrite a lead's DM before it is approved."""
        return b.op(id, "lead_edit", username=username, message=message)

    @tool
    def lead_approve(id: int, username: str, message: str | None = None) -> dict:
        """Approve one lead's DM for sending (optionally replacing the text). Only approved leads can be sent."""
        return b.op(id, "lead_approve", username=username, message=message)

    @tool
    def lead_skip(id: int, username: str) -> dict:
        """Reject a lead; it will never be messaged."""
        return b.op(id, "lead_skip", username=username)

    @tool
    def leads_add(id: int, leads: list[dict]) -> dict:
        """Queue people YOU found (up to 100 per call). Each: {username, post_url (reddit.com thread), post_title, subreddit, snippet (their own words), reason (why they fit), fit (0-100, your grade), problem, specifics: [concrete things they wrote]}. They arrive 'queued' with no message: write it with lead_edit. Already-known, already-contacted and our own accounts are skipped and counted."""
        return b.leads_add(id, leads)

    @tool
    def engagements(id: int, status: str | None = None) -> list[dict]:
        """People who engaged with us in public: replies to our comments or posts, and mentions. status: new, answered, skipped. Each has `text` (what they said), `context.post`, `context.chain` (the comments leading to theirs, with mine=true for ours, oldest first) and `context.replies`."""
        return b.engagements(id, status)

    @tool
    def engagement_skip(id: int, engagement_id: str) -> dict:
        """Decide not to answer an engagement (spam, hostile, nothing to add)."""
        return b.op(id, "engagement_skip", id=engagement_id)

    @tool
    def dm_engager(id: int, engagement_id: str, message: str) -> dict:
        """Take it private: write a DM to someone who engaged with us in public (replied to our comment/post, or mentioned us). It becomes a draft lead: lead_approve it, then send_lead. It counts against the daily DM cap like any DM. Write it knowing what they said and the chain around it (engagements)."""
        return b.op(id, "engagement_to_lead", id=engagement_id, message=message)

    @tool
    def read_conversation(id: int, username: str) -> dict:
        """Read the WHOLE direct conversation with a person (private messages and the chat page, oldest first, who said what). Starts a job: agent_wait, then leads(status=...) shows it as `conversation` (pm, chat, transcript). Do this before answering anyone."""
        return b.read_conversation(id, username)

    @tool
    def opportunity_add(id: int, url: str, draft: str, subreddit: str = "", title: str = "") -> dict:
        """Queue a comment YOU wrote for a Reddit thread you picked (reddit.com/.../comments/... only). Post it with post_comment."""
        return b.opportunity_add(id, url, draft, subreddit, title)

    @tool
    def idea_add(id: int, subreddit: str, title: str, body: str = "", angle: str = "") -> dict:
        """Save a post YOU wrote (subreddit, title, body). Publish it with submit_post."""
        return b.idea_add(id, subreddit, title, body, angle)

    @tool
    def opportunities(id: int) -> list[dict]:
        """Comment drafts on posts worth replying to (id, subreddit, title, draft, status)."""
        return b.opportunities(id)

    @tool
    def opportunity_edit(id: int, opp_id: str, draft: str) -> dict:
        """Rewrite a pending comment draft."""
        return b.op(id, "opp_edit", id=opp_id, draft=draft)

    @tool
    def opportunity_skip(id: int, opp_id: str) -> dict:
        """Reject a comment draft."""
        return b.op(id, "opp_skip", id=opp_id)

    if b.send:
        @tool
        def send_lead(id: int, username: str) -> dict:
            """DM one approved lead now, through the agent (human-like cursor and typing, subject to the daily cap)."""
            return b.send_lead(id, username)

        @tool
        def reply_dm(id: int, username: str, text: str) -> dict:
            """Answer a person who replied to our DM, with text YOU wrote. Only people with status 'replied' can be answered. Read their message first: leads(status='replied') shows reply_text and the whole thread."""
            return b.reply(id, username, text)

        @tool
        def reply_engagement(id: int, engagement_id: str, text: str) -> dict:
            """Answer, in public and under their own comment, someone who replied to our comment/post or mentioned us, with text YOU wrote. Read the engagement first: it carries the post and the whole comment chain."""
            return b.reply_engagement(id, engagement_id, text)

        @tool
        def submit_post(id: int, idea_id: str) -> dict:
            """Publish a post you saved with idea_add (counts against posts_per_day; refused in subreddits whose rules ban promotion)."""
            return b.submit_post(id, idea_id)

        @tool
        def post_comment(id: int, opp_id: str) -> dict:
            """Post one pending comment draft now, through the agent."""
            return b.post_comment(id, opp_id)
