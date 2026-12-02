"""Client emails: the two emails read as Aman wrote them, only go once asked, carry the PDFs, and go from aman@trypigeon.in.

Run:  uv run pytest tests/test_mailer.py
"""
import email
from pathlib import Path

import pytest

from kestrel import documents as d
from kestrel import mailer
from tests.test_clients import app  # noqa: F401  (a signed-in Kestrel app, as a fixture)
from tests.test_documents import AGREEMENT, US, home  # noqa: F401

CLIENT = {"id": 7, "name": "Indic Roots", "poc_name": "Ishit Sharma", "poc_email": "ishit@indicroots.in",
          "sheet_url": "https://docs.google.com/spreadsheets/d/abc/edit"}


def made(home):
    d.set_billing(US)
    a = d.make_agreement("Indic Roots", client_id=7, **dict(AGREEMENT, fee="USD 100"))
    i = d.make_invoice("Indic Roots", [{"description": "Pigeon 6 Week Pilot", "rate": 100}], currency="USD", date="2026-12-02", client_id=7)
    return a, i


def test_the_welcome_email_reads_as_written(home):
    a, i = made(home)
    e = mailer.compose("welcome", CLIENT, d.records().list(client_id=7))
    assert e["to"] == "ishit@indicroots.in" and e["subject"] == "Pigeon × Indic Roots: your agreement and invoice"
    assert e["body"].startswith("Hey Ishit,\n\nGreat to have Indic Roots on board!")
    assert "• Agreement: your 6-week engagement, starting 15 Dec 2026" in e["body"]
    assert f"• Invoice {i['number']}: USD 100, due 9 Dec 2026" in e["body"]
    assert "If you have any questions, let me know.\n\nAman\nPigeon · trypigeon.in" in e["body"]
    assert "GST" not in e["body"] and "tax" not in e["body"].lower()
    assert e["documents"] == [a["id"], i["id"]]


def test_the_tracker_email_has_the_link_and_calendly(home):
    e = mailer.compose("tracker", CLIENT, [])
    assert e["subject"] == "Indic Roots × Pigeon: your live tracker" and e["documents"] == []
    assert CLIENT["sheet_url"] in e["body"] and "every 24 hours" in e["body"] and mailer.CALENDLY in e["body"]


def test_it_says_what_is_missing(home):
    with pytest.raises(ValueError, match="point of contact's email.*an agreement.*an invoice"):
        mailer.compose("welcome", dict(CLIENT, poc_email=""), [])
    with pytest.raises(ValueError, match="tracker sheet"):
        mailer.compose("tracker", dict(CLIENT, sheet_url=""), [])
    with pytest.raises(ValueError, match="real email"):
        mailer.compose("tracker", dict(CLIENT, poc_email="not-an-email"), [])


def test_cancelled_and_older_documents_are_skipped(home):
    a, i = made(home)
    d.records().set_status(i["id"], "cancelled")
    with pytest.raises(ValueError, match="an invoice"):
        mailer.compose("welcome", CLIENT, d.records().list(client_id=7))


def test_a_draft_is_sent_only_when_asked_and_marks_the_documents(home):
    a, i = made(home)
    e = mailer.draft(CLIENT, "welcome")
    assert e["status"] == "draft" and mailer.history(7)[0]["id"] == e["id"]
    assert d.records().get(a["id"])["status"] == "draft"  # writing it sends nothing
    e = mailer.edit(e["id"], body=e["body"].replace("Great to have", "So good to have"))
    got = {}

    def deliver(em, files):
        got["e"], got["files"] = em, files
        return "gmail-123"

    out = mailer.send(e["id"], deliver=deliver)
    assert out["status"] == "sent" and out["message_id"] == "gmail-123"
    assert got["e"]["body"].startswith("Hey Ishit,\n\nSo good to have")  # exactly what was shown, edits included
    assert [Path(f).suffix for f in got["files"]] == [".pdf", ".pdf"]
    assert d.records().get(a["id"])["status"] == "sent" and d.records().get(i["id"])["status"] == "sent"
    with pytest.raises(ValueError, match="already went"):
        mailer.send(e["id"], deliver=deliver)
    with pytest.raises(ValueError):
        mailer.edit(e["id"], body="x")


def test_a_failed_send_stays_a_draft_with_the_reason(home):
    made(home)
    e = mailer.draft(CLIENT, "welcome")

    def boom(em, files):
        raise RuntimeError("Gmail said 403")
    with pytest.raises(RuntimeError, match="Not sent: Gmail said 403"):
        mailer.send(e["id"], deliver=boom)
    after = mailer.get(e["id"])
    assert after["status"] == "draft" and "403" in after["error"]


def test_the_message_is_plain_text_with_the_pdfs(home):
    a, i = made(home)
    e = mailer.draft(CLIENT, "welcome")
    raw = mailer.mime(e, [Path(d.records().get(a["id"])["path"]), Path(d.records().get(i["id"])["path"])])
    m = email.message_from_bytes(raw)
    assert "aman@trypigeon.in" in m["From"] and "ishit@indicroots.in" in m["To"] and "agreement and invoice" in m["Subject"]
    parts = [p for p in m.walk() if p.get_content_disposition() == "attachment"]
    assert [p.get_content_type() for p in parts] == ["application/pdf"] * 2
    assert parts[0].get_filename().endswith("Agreement.pdf")


class FakeSMTP:
    """Hostinger's SMTP server, faked: one password works; sent mail is kept."""
    sent, logins = [], []

    def __init__(self, host, port, timeout=None, context=None):
        assert (host, port) == (mailer.SMTP_HOST, mailer.SMTP_PORT)

    def login(self, user, pw):
        import smtplib
        FakeSMTP.logins.append(user)
        if pw != "right":
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def sendmail(self, frm, to, raw):
        FakeSMTP.sent.append((frm, to, raw))

    def quit(self):
        pass

    close = quit


class FakeIMAP:
    appended = []

    def __init__(self, host, port, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, pw):
        pass

    def list(self):
        return "OK", [b'(\\HasNoChildren) "." "INBOX"', b'(\\HasNoChildren \\Sent) "." "INBOX.Sent"']

    def append(self, box, flags, when, raw):
        FakeIMAP.appended.append((box, raw))


@pytest.fixture
def hostinger(monkeypatch):
    import imaplib
    import smtplib
    FakeSMTP.sent, FakeSMTP.logins, FakeIMAP.appended = [], [], []
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeIMAP)
    saved = {}
    monkeypatch.setattr(mailer, "password", lambda: saved.get("pw", ""))
    real_run = mailer.subprocess.run

    def keychain(cmd, **kw):  # the Keychain, faked: add-generic-password keeps it here
        if cmd[:2] == ["security", "add-generic-password"]:
            saved["pw"] = cmd[cmd.index("-w") + 1]
            return None
        return real_run(cmd, **kw)
    monkeypatch.setattr(mailer.subprocess, "run", keychain)
    return saved


def test_sending_needs_the_mailbox_password_and_checks_it_first(home, hostinger):
    assert mailer.status()["problem"].startswith("Kestrel doesn't have the mailbox password")
    with pytest.raises(ValueError, match="didn't accept the password"):
        mailer.save_password("wrong")
    assert "pw" not in hostinger  # a wrong password is never kept
    mailer.save_password("right")
    assert hostinger["pw"] == "right" and mailer.status()["connected"] is True


def test_it_sends_as_aman_through_hostinger_and_files_a_copy_in_sent(home, hostinger):
    made(home)
    hostinger["pw"] = "right"
    e = mailer.draft(CLIENT, "welcome")
    out = mailer.send(e["id"])
    assert out["status"] == "sent" and out["message_id"].endswith("@trypigeon.in>")
    (frm, to, raw), = FakeSMTP.sent
    assert frm == "aman@trypigeon.in" and to == ["ishit@indicroots.in"] and FakeSMTP.logins[-1] == "aman@trypigeon.in"
    assert [p.get_content_type() for p in email.message_from_bytes(raw).walk() if p.get_content_disposition() == "attachment"] == ["application/pdf"] * 2
    assert FakeIMAP.appended == [('"INBOX.Sent"', raw)]


def test_no_password_means_nothing_is_sent(home, hostinger):
    made(home)
    e = mailer.draft(CLIENT, "welcome")
    with pytest.raises(RuntimeError, match="mailbox password"):
        mailer.send(e["id"])
    assert FakeSMTP.sent == [] and mailer.get(e["id"])["status"] == "draft"


def test_the_app_keeps_the_contact_and_drafts_emails(app):
    from kestrel.desktop import api_key
    h = {"X-API-Key": api_key()}
    cid = app.post("/api/clients", json={"name": "Indic Roots"}).json()["id"]
    assert app.patch(f"/v1/clients/{cid}", json={"poc_email": "nope"}, headers=h).status_code == 400
    r = app.patch(f"/v1/clients/{cid}", json={"poc_name": "Ishit Sharma", "poc_email": "ishit@indicroots.in"}, headers=h)
    assert r.status_code == 200 and r.json()["poc_email"] == "ishit@indicroots.in"
    dash = app.get("/v1/dashboard", headers=h).json()
    assert dash["clients"][0]["poc_name"] == "Ishit Sharma"
    r = app.post(f"/v1/clients/{cid}/emails", json={"kind": "welcome"}, headers=h)
    assert r.status_code == 400 and "an agreement" in r.json()["detail"]
    app.put("/v1/billing", json=US, headers=h)
    app.post("/v1/documents/agreement", json={"client_id": cid, **AGREEMENT}, headers=h)
    app.post("/v1/documents/invoice", json={"client_id": cid, "items": [{"description": "Pilot", "rate": 100}]}, headers=h)
    e = app.post(f"/v1/clients/{cid}/emails", json={"kind": "welcome"}, headers=h).json()
    assert e["status"] == "draft" and len(e["documents"]) == 2 and e["to_email"] == "ishit@indicroots.in"
    assert app.get(f"/v1/emails?client_id={cid}", headers=h).json()[0]["id"] == e["id"]
