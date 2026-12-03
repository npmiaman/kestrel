"""What changed when the LinkedIn agent moved into Kestrel: dry run by default, a yes goes to Kestrel, no email, local data."""
import json
import sqlite3
import time
from pathlib import Path

import pytest

import kestrel.linkedin.agent as A
from kestrel.linkedin import manage, services

PKG = Path(A.__file__).parent
EXAMPLE = PKG / "config.example.json"
H = 3600 * 1000


class FakeAcc:
    def __init__(self, name, threads):
        self.name, self.threads, self.sent, self.page = name, threads, [], None
        self.me = {"name": name}

    def check_identity(self):
        return True

    def convs(self, since, max_pages=3):
        return [c for c in self.threads.values() if c["at"] >= since]

    def msgs(self, urn):
        return self.threads[urn]["msgs"]

    def send(self, urn, text, file=None):
        self.sent.append((urn, text, file))
        return {"ok": True, "status": 201}


def thread(urn, first, last, msgs):
    now = int(time.time() * 1000)
    for x in msgs:
        x["at"] = now - x.pop("ago_h") * H
        x.setdefault("recalled", False)
    return {"urn": urn, "at": max(x["at"] for x in msgs), "first": first, "last": last, "headline": "Founder", "msgs": msgs}


def make_agent(tmp_path, monkeypatch, dry=None):
    monkeypatch.setattr(A, "HOME", tmp_path)
    monkeypatch.setattr(A, "notify", lambda *a, **k: None)
    monkeypatch.setattr(A.brain, "available", lambda *a: False)
    monkeypatch.setattr(A, "calendly_from", lambda cfg: None)
    monkeypatch.setattr("kestrel.linkedin.agent.time.sleep", lambda s: None)
    cfg = json.loads(EXAMPLE.read_text())
    if dry is not None:
        cfg["dry_run"] = dry
    ag = A.Agent(cfg)
    ag.said = []
    ag.say = lambda *a, **k: ag.said.append(a)
    return ag


def test_the_example_config_starts_in_dry_run_and_has_no_email_or_billing():
    cfg = json.loads(EXAMPLE.read_text())
    assert cfg["dry_run"] is True
    assert not {"gmail", "billing"} & set(cfg)
    assert "won_docs" not in cfg["jobs"] and "kestrel" not in cfg["jobs"]


def test_dry_run_is_the_default_and_sends_nothing(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch)
    assert ag.dry and ag.store.db.execute("pragma database_list").fetchone()[2].endswith("linkedin-dry.db")
    th = {"u1": thread("u1", "Smita", "Rao", [{"mine": True, "ago_h": 30, "text": "opener"},
                                             {"mine": False, "ago_h": 0.2, "text": "can we hop on a call tomorrow?"}])}
    acc = FakeAcc("Lakshya", th)
    ag.check_inbox(acc)
    assert acc.sent == []
    assert [e["kind"] for e in ag.store.events_since(0) if e["kind"].startswith("dry_")]  # it logged what it would have sent


def test_a_yes_is_handed_to_kestrel_not_invoiced(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    ag.targets = [{"name": "Neha Shah", "company": "Naya N Coco"}]
    th = {"u3": thread("u3", "Neha", "Shah", [{"mine": True, "ago_h": 30, "text": "opener"},
                                             {"mine": False, "ago_h": 1, "text": "Let's start with Starter. neha@nayancoco.com"}])}
    acc = FakeAcc("Lakshya", th)
    out = ag.won(acc, th["u3"], th["u3"]["msgs"], "Neha Shah")
    assert out.startswith("WON: handed to Kestrel")
    w = ag.store.get("wins")
    assert len(w) == 1 and w[0]["brand"] == "Naya N Coco" and w[0]["email"] == "neha@nayancoco.com" and w[0]["account"] == "Lakshya"
    assert acc.sent == []  # no LinkedIn message, no documents
    assert not (tmp_path / "won").exists()
    assert ag.won(acc, th["u3"], th["u3"]["msgs"], "Neha Shah") == "won (already handed to Kestrel)"
    assert len(ag.store.get("wins")) == 1


def test_a_dry_run_yes_never_reaches_the_real_wins_queue(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=True)
    th = {"u4": thread("u4", "Ravi", "K", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 1, "text": "deal"}])}
    ag.won(FakeAcc("Thea", th), th["u4"], th["u4"]["msgs"], "Ravi K")
    assert ag.store.get("wins") is None


def test_a_call_reminder_with_no_linkedin_thread_is_flagged_not_emailed(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    ag.accounts = {"Lakshya": FakeAcc("Lakshya", {}), "Thea": FakeAcc("Thea", {})}
    ag.remind({"uuid": "e1", "name": "Priya Nair", "email": "priya@x.com", "start": "2026-12-04T10:00:00Z", "tz": "Asia/Kolkata"})
    assert ag.store.done("reminder", "e1")
    title, text = ag.said[-1][:2]
    assert title == "reminder not sent" and "priya@x.com" in text and "Send the reminder yourself" in text


def test_nothing_in_the_linkedin_agent_can_send_email():
    src = "\n".join(p.read_text() for p in PKG.glob("*.py"))
    for word in ("smtplib", "send_email", "SMTP", "app_password"):
        assert word not in src, word


def test_calendly_token_comes_from_the_keychain_when_config_has_none(monkeypatch):
    monkeypatch.setattr(services, "calendly_token", lambda: "")
    assert services.calendly_from({"calendly": {"token": "", "user_uri": ""}}) is None
    monkeypatch.setattr(services, "calendly_token", lambda: "tok")
    c = services.calendly_from({"calendly": {"user_uri": "https://api.calendly.com/users/ME"}})
    assert c.token == "tok" and c.user.endswith("/ME")


def test_import_from_lakshyas_mac(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for mod in (A, manage):
        monkeypatch.setattr(mod, "HOME", home)
    src = tmp_path / "from-lakshya"
    src.mkdir()
    (src / "targets.json").write_text(json.dumps([{"name": "Neha Shah", "company": "Naya N Coco"}]))
    (src / "config.json").write_text(json.dumps({
        "dry_run": False, "do_not_contact": ["Jane Doe"], "lists_already_sent": ["Mayank Jain"],
        "gmail": {"app_password": "secret"}, "billing": {"entity": "x"}, "calendly": {"token": "his"},
        "jobs": {"openers": False, "won_docs": True}, "kestrel": {"demo_profile_id": 3}}))
    db = sqlite3.connect(src / "pigeon.db")
    db.executescript("create table done (kind text, key text, at real, info text, primary key(kind,key));"
                     "create table kv (k text primary key, v text); create table events (at real, account text, kind text, name text, text text, extra text);"
                     "insert into done values ('fu','Lakshya:u1:1',0,'{}');")
    db.commit()
    db.close()
    lines = manage.import_from(str(src))
    cfg = manage.load()
    assert cfg["dry_run"] is True  # stays dry until Aman says go live
    assert cfg["do_not_contact"] == ["Jane Doe"] and cfg["lists_already_sent"] == ["Mayank Jain"] and cfg["jobs"]["openers"] is False
    assert "gmail" not in cfg and "billing" not in cfg and "won_docs" not in cfg["jobs"] and cfg["calendly"]["token"] == ""
    assert cfg["kestrel"]["demo_profile_id"] is None and any("NOT copied" in x for x in lines)
    assert json.loads((home / "targets.json").read_text())[0]["company"] == "Naya N Coco"
    for name in ("linkedin.db", "linkedin-dry.db"):
        assert sqlite3.connect(home / name).execute("select count(*) from done").fetchone()[0] == 1


def test_launchd_job_runs_this_venv_with_the_kestrel_config(monkeypatch, tmp_path):
    monkeypatch.setattr(manage, "HOME", tmp_path)
    p = manage.plist()
    assert "<string>kestrel.linkedin</string>" in p and f"<string>{tmp_path / 'config.json'}</string>" in p
    assert manage.LABEL == "com.amanpandit.kestrel.linkedin"


def test_backups_include_the_linkedin_agent():
    from kestrel import backup
    assert backup.sources()["linkedin"].name == "linkedin.db"
    assert "linkedin-targets.json" in backup.extras()


def test_prompts_ship_with_the_package():
    for name in ("triage.md", "reply.md", "chatflow.md", "opener.md", "demolists_process.md", "list_kestrel.md"):
        assert (PKG / "prompts" / name).exists(), name


def test_prices_are_never_quoted_by_the_agent():
    from kestrel.linkedin import rules
    for t in ("Our plans start at ₹15,000/month.", "It's $50 a month", "Rs 15000", "15k per month", "USD 100", "2 lakh", "100 per month"):
        assert rules.quotes_price(t), t
    for t in ("We'll publish 10 posts and around 100 comments every month.", "I'd love to send you 10 real Reddit threads",
              "a quick 20-minute call", "https://calendly.com/aman-trypigeon/30min", "In 2026 we started"):
        assert not rules.quotes_price(t), t
    prompts = "\n".join((PKG / "prompts" / n).read_text() for n in ("chatflow.md", "reply.md", "triage.md"))
    for word in ("₹", "15,000", "$50", "$100"):
        assert word not in prompts, word


def test_a_drafted_reply_with_a_price_is_flagged_not_sent(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    ag.has_claude = True
    monkeypatch.setattr(A.brain, "run", lambda *a, **k: '{"action":"reply","text":"Our plans start at ₹15,000/month.","reason":""}')
    th = {"u5": thread("u5", "Asha", "M", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 1, "text": "what does it cost?"}])}
    acc = FakeAcc("Lakshya", th)
    out = ag.auto_reply(acc, th["u5"], th["u5"]["msgs"], "what does it cost?", "Asha M")
    assert out.startswith("NEEDS YOU") and acc.sent == []
    ev = [e for e in ag.store.events_since(0) if e["kind"] == "flag"]
    assert ev and "15,000" in ev[0]["draft"]


# ---------------------------------------------------------------- only one agent sends on an account
from kestrel.linkedin import baton, templates as T  # noqa: E402


def fu2(brand="Naya N Coco"):
    return T.fu_text(2, "Neha", brand)


def test_templates_are_recognised_by_kind():
    assert baton.kind_of(T.fu_text(1, "A", "B")) == "FU1" and baton.kind_of(fu2()) == "FU2"
    assert baton.kind_of(T.fu_text(5, "A", "B")) == "FU5"
    assert baton.kind_of(T.opener("Thea", "A", "B", "x")) == "opener"
    assert baton.kind_of(T.fill(T.QUAL1, "A", "B")) == "qual1" and baton.kind_of(T.QUAL2) == "qual2"
    assert baton.kind_of("hey, thanks for connecting! how's the launch going?") is None  # a person typing


def test_dry_run_logs_the_other_agents_sends_and_compares(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch)  # dry
    ag.store.set("since:Thea", int(time.time() * 1000) - 3 * H)
    th = {"u1": thread("u1", "Neha", "Shah", [{"mine": True, "ago_h": 100, "text": "opener"}, {"mine": True, "ago_h": 1, "text": fu2()}]),
          "u2": thread("u2", "Ravi", "K", [{"mine": True, "ago_h": 1, "text": "hand typed by Lakshya"}])}
    ag.check_inbox(FakeAcc("Thea", th))
    ev = [e for e in ag.store.events_since(0) if e["kind"] == "other_agent"]
    assert [(e["name"], e["sent"]) for e in ev] == [("Neha Shah", "FU2")]
    ag.check_inbox(FakeAcc("Thea", th))  # seen once only
    assert len([e for e in ag.store.events_since(0) if e["kind"] == "other_agent"]) == 1
    ag.store.event("Thea", "dry_FU2", "Neha Shah", fu2())
    ag.store.event("Lakshya", "dry_qual1", "Asha M", "q")
    r = baton.compare(ag.store.events_since(0))
    assert [x["name"] for x in r["both"]] == ["Neha Shah"] and r["his_only"] == [] and [x["name"] for x in r["ours_only"]] == ["Asha M"]


def test_live_kestrel_stops_sending_on_an_account_the_moment_another_agent_sends(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    ag.store.set("live_since", time.time() - 3600)
    ag.store.set("since:Thea", int(time.time() * 1000) - 3 * H)
    th = {"u1": thread("u1", "Neha", "Shah", [{"mine": True, "ago_h": 100, "text": "opener"}, {"mine": True, "ago_h": 0.1, "text": fu2()}]),
          "u2": thread("u2", "Smita", "Rao", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.05, "text": "can we hop on a call tomorrow?"}])}
    acc = FakeAcc("Thea", th)
    ag.check_inbox(acc)
    assert ag.held("Thea") and not ag.held("Lakshya")
    assert acc.sent == []  # the call link was due, but Thea's account is held
    assert any(t.startswith("Thea: another agent is sending") for t, *_ in ag.said)
    assert [e for e in ag.store.events_since(0) if e["kind"] == "held"]


def test_kestrels_own_sends_are_not_mistaken_for_another_agent(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    ag.store.set("live_since", time.time() - 3600)
    th = {"u1": thread("u1", "Neha", "Shah", [{"mine": True, "ago_h": 100, "text": "opener"}])}
    acc = FakeAcc("Thea", th)
    assert ag._send(acc, "u1", fu2(), "FU2", "Neha Shah")
    th["u1"]["msgs"].append({"mine": True, "at": int(time.time() * 1000), "text": fu2(), "recalled": False})
    assert baton.watch(ag.store, "Thea", "Neha Shah", "u1", th["u1"]["msgs"], 0) == []
    assert not ag.held("Thea")


def test_going_live_is_refused_while_another_agent_is_sending(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for mod in (A, manage):
        monkeypatch.setattr(mod, "HOME", home)
    monkeypatch.setattr(manage, "running", lambda: False)
    manage.setup()
    from kestrel.linkedin.store import Store
    dry = Store(str(home / "linkedin-dry.db"))
    (home / "status.json").write_text(json.dumps({"at": "now", "accounts": {"Lakshya": {"login": True}, "Thea": {"login": True}}}))
    dry.set("other_seen:Thea", time.time() - 5 * 3600)
    with pytest.raises(RuntimeError, match="another agent is still sending.*Thea: last templated message from it 5h ago"):
        manage.go_live()
    assert manage.load()["dry_run"] is True
    dry.set("other_seen:Thea", time.time() - 49 * 3600)  # quiet for longer than the window
    assert manage.go_live().startswith("LIVE")
    assert manage.load()["dry_run"] is False
    assert Store(str(home / "linkedin.db")).get("live_since") > time.time() - 60
    assert manage.go_dry() == "dry run: nothing gets sent" and manage.load()["dry_run"] is True


def test_going_live_needs_a_signed_in_dry_run(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for mod in (A, manage):
        monkeypatch.setattr(mod, "HOME", home)
    monkeypatch.setattr(manage, "running", lambda: False)
    manage.setup()
    with pytest.raises(RuntimeError, match="run the dry run first"):
        manage.go_live()
    (home / "status.json").write_text(json.dumps({"at": "now", "accounts": {"Lakshya": {"login": True}, "Thea": {"login": False}}}))
    with pytest.raises(RuntimeError, match="Thea not signed in"):
        manage.go_live()
