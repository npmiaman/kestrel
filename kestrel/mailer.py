"""Emails to a client's point of contact (POC), sent from aman@trypigeon.in through Hostinger, where trypigeon.in's mail lives.

Two emails, in order (Aman, 2 Dec 2026):
- "welcome": the agreement and invoice attached, hoping to get started, any questions let me know.
- "tracker": after they've paid, the live tracker link, updated every 24 hours, and the Calendly link for the onboarding call.

Nothing goes out on its own. A send is always two steps: draft() writes the email from the client's details and stores it as a
draft, the person reads it, and only then send(draft_id) sends that exact draft. Every draft and send is kept in documents.db
(table emails), so it is in the backups with everything else.

Sending: Hostinger's mail server (SMTP, smtp.hostinger.com:465) signed in as aman@trypigeon.in, and a copy saved to the
mailbox's Sent folder (IMAP) so it shows up there like any email Aman sends. The mailbox password is in the macOS Keychain
(service "kestrel-mail"), saved by the panel's password prompt or `kestrel email password`, checked with Hostinger first.
Not Composio's Gmail: aman@trypigeon.in is a Google account without a Gmail mailbox, so Gmail refuses to send from it (2 Dec 2026).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import documents

FROM = "aman@trypigeon.in"
CALENDLY = "https://calendly.com/aman-trypigeon/30min"
KEYCHAIN = "kestrel-mail"
SMTP_HOST, SMTP_PORT = "smtp.hostinger.com", 465
IMAP_HOST, IMAP_PORT = "imap.hostinger.com", 993
KINDS = ("welcome", "tracker")
EMAIL_RE = r"[^@\s]+@[^@\s]+\.[^@\s]+"

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails(id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, client TEXT NOT NULL, kind TEXT NOT NULL,
  to_email TEXT NOT NULL, to_name TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL, body TEXT NOT NULL,
  documents TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'draft', error TEXT NOT NULL DEFAULT '',
  message_id TEXT NOT NULL DEFAULT '', created REAL NOT NULL, sent REAL NOT NULL DEFAULT 0);
"""


def _con():
    db = documents.records()
    with db.con() as c:
        c.executescript(SCHEMA)
    return db.con()


# ---- writing the emails -----------------------------------------------------------------------------------------------
def _date(s) -> str:
    d = documents.day(s)
    return f"{d.day} {d:%b %Y}"


def _first(name: str) -> str:
    return (str(name or "").strip().split() or [""])[0]


def _latest(docs: list[dict], kind: str) -> dict | None:
    live = [d for d in docs if d["kind"] == kind and d["status"] not in ("deleted", "cancelled")]
    return max(live, key=lambda d: d["id"]) if live else None


def compose(kind: str, client: dict, docs: list[dict]) -> dict:
    """The email for one client: {to, to_name, subject, body, documents: [ids to attach]}. client is the Kestrel client (name,
    poc_name, poc_email, sheet_url); docs are its documents. Raises ValueError saying what's missing."""
    if kind not in KINDS:
        raise ValueError(f"the email is one of: {', '.join(KINDS)}")
    name, poc, to = client["name"], str(client.get("poc_name") or "").strip(), str(client.get("poc_email") or "").strip()
    gaps = [w for w, v in (("their point of contact's name", poc), ("their point of contact's email", to)) if not v]
    if to and not re.fullmatch(EMAIL_RE, to):
        gaps.append(f"a real email address (it's {to!r})")
    hi = f"Hey {_first(poc)},"
    if kind == "welcome":
        agr, inv = _latest(docs, "agreement"), _latest(docs, "invoice")
        gaps += [f"an {k} for {name}" for k, d in (("agreement", agr), ("invoice", inv)) if not d]
        if gaps:
            raise ValueError(f"Can't write {name}'s email yet. It needs " + ", ".join(gaps) + ".")
        a, i = agr["data"], inv["data"]
        total = i.get("total", inv.get("amount"))
        subject = f"Pigeon × {name}: your agreement and invoice"
        body = (f"{hi}\n\nGreat to have {name} on board! Attached are your agreement and invoice for the Reddit pilot:\n\n"
                f"• Agreement: your {a.get('n_weeks')}-week engagement, starting {_date(a.get('start_date') or agr['date'])}\n"
                f"• Invoice {inv['number']}: {documents.money(total, inv['currency'])}, due {_date(i.get('due') or inv['date'])}\n\n"
                "We're hoping to get started soon. Once the invoice is paid, we'll set up the onboarding call and get going.\n\n"
                "If you have any questions, let me know.\n\nAman\nPigeon · trypigeon.in")
        attach = [agr["id"], inv["id"]]
    else:
        link = str(client.get("sheet_url") or "").strip()
        if not link:
            gaps.append("a tracker sheet")
        if gaps:
            raise ValueError(f"Can't write {name}'s email yet. It needs " + ", ".join(gaps) + ".")
        subject = f"{name} × Pigeon: your live tracker"
        body = (f"{hi}\n\nThanks for the payment, we're all set! Here's your live tracker:\n\n{link}\n\n"
                f"From today we'll update it every 24 hours, so you can see every comment, post and DM we make for {name}, "
                "with links, as it happens.\n\n"
                "Next up is the onboarding call, where we'll agree your target subreddits and audience. "
                f"Grab a time that works for you here: {CALENDLY}\n\nTalk soon,\nAman\nPigeon · trypigeon.in")
        attach = []
    return {"kind": kind, "to": to, "to_name": poc, "subject": subject, "body": body, "documents": attach}


def _row(r) -> dict:
    d = dict(r)
    d["documents"] = json.loads(d["documents"])
    return d


def draft(client: dict, kind: str) -> dict:
    """Write the email and keep it as a draft (an older unsent draft of the same email for this client is replaced)."""
    e = compose(kind, client, documents.records().list(client_id=client["id"]))
    with _con() as c:
        c.execute("DELETE FROM emails WHERE client_id=? AND kind=? AND status='draft'", (client["id"], kind))
        cur = c.execute("INSERT INTO emails(client_id, client, kind, to_email, to_name, subject, body, documents, created) VALUES(?,?,?,?,?,?,?,?,?)",
                        (client["id"], client["name"], kind, e["to"], e["to_name"], e["subject"], e["body"], json.dumps(e["documents"]), time.time()))
        return get(cur.lastrowid, c)


def get(eid: int, c=None) -> dict | None:
    if c is None:
        with _con() as c:
            return get(eid, c)
    r = c.execute("SELECT * FROM emails WHERE id=?", (eid,)).fetchone()
    return _row(r) if r else None


def history(client_id: int | None = None) -> list[dict]:
    with _con() as c:
        q = "SELECT * FROM emails" + (" WHERE client_id=?" if client_id else "") + " ORDER BY id DESC LIMIT 200"
        return [_row(r) for r in c.execute(q, (client_id,) if client_id else ())]


def edit(eid: int, subject: str | None = None, body: str | None = None) -> dict:
    """Change a draft's words before it goes."""
    e = get(eid)
    if not e or e["status"] != "draft":
        raise ValueError("only an unsent draft can be changed")
    with _con() as c:
        c.execute("UPDATE emails SET subject=?, body=? WHERE id=?", (subject if subject is not None else e["subject"], body if body is not None else e["body"], eid))
    return get(eid)


# ---- Hostinger ---------------------------------------------------------------------------------------------------------
def password() -> str:
    pw = os.environ.get("KESTREL_MAIL_PASSWORD", "")
    if pw:
        return pw
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", FROM, "-w"], capture_output=True, text=True, timeout=10)
        return r.stdout.rstrip("\n") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _smtp(pw: str):
    import smtplib
    import ssl
    s = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30, context=ssl.create_default_context())
    try:
        s.login(FROM, pw)
    except Exception:
        s.close()
        raise
    return s


def _why(x: Exception) -> str:
    import smtplib
    if isinstance(x, smtplib.SMTPAuthenticationError):
        return f"Hostinger didn't accept the password for {FROM}"
    return f"couldn't reach Hostinger's mail server ({x})"


def save_password(pw: str) -> None:
    """Check the password with Hostinger, then keep it in the Keychain. A wrong one is never saved."""
    if not pw:
        raise ValueError("empty password")
    try:
        _smtp(pw).quit()
    except Exception as x:
        raise ValueError(_why(x))
    subprocess.run(["security", "add-generic-password", "-U", "-s", KEYCHAIN, "-a", FROM, "-w", pw], check=True, capture_output=True, timeout=10)


def status() -> dict:
    """Can Kestrel send? Signs in to Hostinger to find out. Never says the password."""
    out = {"from": FROM, "has_password": False, "connected": False, "problem": ""}
    pw = password()
    if not pw:
        out["problem"] = f"Kestrel doesn't have the mailbox password for {FROM} yet"
        return out
    out["has_password"] = True
    try:
        _smtp(pw).quit()
        out["connected"] = True
    except Exception as x:
        out["problem"] = _why(x)
    return out


def _save_to_sent(pw: str, raw: bytes) -> None:
    """Put a copy in the mailbox's Sent folder (the one flagged \\Sent, else INBOX.Sent or Sent)."""
    import imaplib
    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=30) as m:
        m.login(FROM, pw)
        names, flagged = [], None
        for line in m.list()[1] or []:
            hit = re.match(r'\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)', line.decode(errors="replace") if isinstance(line, bytes) else str(line))
            if hit:
                name = hit["name"].strip().strip('"')
                names.append(name)
                if "\\sent" in hit["flags"].lower():
                    flagged = name
        box = flagged or next((n for n in ("INBOX.Sent", "Sent", "Sent Items", "INBOX.Sent Items") if n in names), None)
        if box:
            m.append(f'"{box}"', "\\Seen", imaplib.Time2Internaldate(time.time()), raw)


def mime(e: dict, files: list[Path]) -> bytes:
    """The whole email as Gmail wants it: plain text, from Aman at Pigeon, the PDFs attached."""
    from email.message import EmailMessage
    from email.utils import formataddr, make_msgid
    m = EmailMessage()
    m["From"] = formataddr(("Aman from Pigeon", FROM))
    m["To"] = formataddr((e.get("to_name") or "", e["to_email"])) if e.get("to_name") else e["to_email"]
    m["Subject"] = e["subject"]
    m["Message-ID"] = make_msgid(domain="trypigeon.in")
    m.set_content(e["body"])
    for f in files:
        m.add_attachment(Path(f).read_bytes(), maintype="application", subtype="pdf", filename=Path(f).name)
    return m.as_bytes()


def _deliver(e: dict, files: list[Path]) -> str:
    """Send through Hostinger as aman@trypigeon.in and keep a copy in Sent; returns the email's Message-ID."""
    import email as _email
    pw = password()
    if not pw:
        raise RuntimeError(f"Kestrel doesn't have the mailbox password for {FROM} yet. Press Email on the client's card to add it, "
                           "or run `kestrel email password`.")
    raw = mime(e, files)
    try:
        s = _smtp(pw)
    except Exception as x:
        raise RuntimeError(_why(x))
    try:
        s.sendmail(FROM, [e["to_email"]], raw)
    finally:
        try:
            s.quit()
        except Exception:
            pass
    try:
        _save_to_sent(pw, raw)
    except Exception:
        pass  # it went out; only the copy in Sent is missing
    return str(_email.message_from_bytes(raw)["Message-ID"] or "")


def send(eid: int, deliver=None) -> dict:
    """Send a draft exactly as it was shown. The welcome email's documents are marked sent afterwards."""
    e = get(eid)
    if not e:
        raise ValueError(f"no email {eid}")
    if e["status"] == "sent":
        raise ValueError(f"that email already went to {e['to_email']}")
    recs = documents.records()
    files = []
    for did in e["documents"]:
        recs.ensure_file(did)
        d = recs.get(did)
        if not d or d["status"] == "deleted" or not Path(d["path"]).exists():
            raise ValueError(f"document {did} is gone; write the email again")
        files.append(Path(d["path"]))
    try:
        mid = (deliver or _deliver)(e, files)
    except Exception as x:
        with _con() as c:
            c.execute("UPDATE emails SET error=? WHERE id=?", (str(x)[:500], eid))
        raise RuntimeError(f"Not sent: {x}")
    with _con() as c:
        c.execute("UPDATE emails SET status='sent', sent=?, message_id=?, error='' WHERE id=?", (time.time(), mid, eid))
    for did in e["documents"]:
        d = recs.get(did)
        if d and d["status"] == "draft":
            recs.set_status(did, "sent")
    return get(eid)


def sent_at(e: dict) -> str:
    return dt.datetime.fromtimestamp(e["sent"]).strftime("%d %b %Y, %H:%M") if e.get("sent") else ""
