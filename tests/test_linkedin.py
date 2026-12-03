"""Lakshya's opagent tests (github.com/lakshyamody/opagent tests/test_all.py), moved with the agent into kestrel/linkedin."""
import json
import time
from pathlib import Path

import pytest

from kestrel.linkedin import rules, templates as T

EXAMPLE = Path(__file__).resolve().parent.parent / "kestrel" / "linkedin" / "config.example.json"
H = 3600 * 1000
NOW = 1_764_700_000_000  # ~ Dec 2 2025 ms, only relative times matter
START = NOW - 30 * 24 * H


def m(mine, hours_ago, text="x"):
    return {"mine": mine, "at": NOW - hours_ago * H, "text": text, "recalled": False}


def test_fu_first_step_after_44h():
    t = [m(1, 50, "opener")]
    assert rules.fu_step_due(t, NOW, START) == 1
    assert rules.fu_step_due([m(1, 30, "opener")], NOW, START) is None


def test_fu_progression_and_stop_after_5():
    t = [m(1, 300, "opener"), m(1, 250), m(1, 200)]
    assert rules.fu_step_due(t, NOW, START) == 3
    t5 = [m(1, 600, "o")] + [m(1, 500 - i * 50) for i in range(5)]
    assert rules.fu_step_due(t5, NOW, START) is None


def test_fu_stops_when_they_reply():
    t = [m(1, 300, "opener"), m(0, 200, "no thanks")]
    assert rules.fu_step_due(t, NOW, START) is None


def test_connection_note_still_cold_but_real_message_is_not():
    assert rules.fu_step_due([m(0, 400, "thanks for connecting!"), m(1, 300, "opener")], NOW, START) == 1
    assert rules.fu_step_due([m(0, 400, "Hi, we sell candles, want to work together on something?"), m(1, 300, "opener")], NOW, START) is None


def test_fu_ignores_openers_before_sequence_start():
    assert rules.fu_step_due([m(1, 50 * 24, "opener")], NOW, START) is None


def test_recalled_messages_ignored():
    t = [m(1, 100, "opener"), {"mine": True, "at": NOW - 1 * H, "text": "", "recalled": True}]
    assert rules.fu_step_due(t, NOW, START) == 1


def test_waiting_on_us():
    t = [m(1, 10, "hi"), m(0, 5, "a"), m(0, 4, "b")]
    assert [x["text"] for x in rules.waiting_on_us(t)] == ["a", "b"]
    assert rules.waiting_on_us(t + [m(1, 1, "ok")]) == []


def test_dnc():
    assert rules.is_dnc("Jane Doe", "", ["jane doe"])
    assert rules.is_dnc("John Roe", "", ["john"])
    assert rules.is_dnc("Kayla Alexander", "Pediatric SLP | Speech therapy")
    assert rules.is_dnc("Anna Lee", "Speech-Language Pathologist")
    assert not rules.is_dnc("Gaurav Jain", "Founder")
    assert rules.is_dnc("Some One", "", ["some one"])


def test_call_detection():
    assert rules.looks_like_call("can we hop on a call this week?")
    assert rules.looks_like_call("Happy to connect over a call")
    assert rules.looks_like_call("let's set up a quick meeting")
    assert not rules.looks_like_call("what does it cost?")
    assert rules.mentions_time("thursday 8pm works")


def test_plain_yes():
    for s in ["Yes", "sure!", "Please share", "would love to see them", "go ahead 👍"]:
        assert rules.looks_like_plain_yes(s), s
    for s in ["sure, how does it work?", "hi", "yes but what's the price"]:
        assert not rules.looks_like_plain_yes(s), s


def test_reminder_text_and_day_before():
    from datetime import datetime, timezone
    assert rules.reminder_text("Smita") == "Hey Smita, just a quick reminder about our call tomorrow.\n\nLooking forward to speaking with you."
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)  # 3:30pm IST Dec 2
    assert rules.is_tomorrow("2026-12-03T08:30:00Z", "Asia/Kolkata", now)
    assert not rules.is_tomorrow("2026-12-02T14:30:00Z", "Asia/Kolkata", now)
    assert not rules.is_tomorrow("2026-12-04T08:30:00Z", "Asia/Kolkata", now)
    # 7pm Dec 2 in New York is still "today" there even though it's Dec 3 in UTC
    assert not rules.is_tomorrow("2026-12-03T00:00:00Z", "America/New_York", now)


def test_templates_brand_and_you():
    t = T.fu_text(1, "Neha", "Naya")
    assert "Naya's category" in t and t.startswith("Hey Neha, just following up!")
    t = T.fu_text(1, "Neha", "")
    assert "your category" in t and "examples for you!" in t
    assert "{" not in T.fu_text(4, "A", "B") and "{" not in T.fill(T.LIST, "A", "Gud Gum")
    assert T.bold("Would 10?") == "𝗪𝗼𝘂𝗹𝗱 𝟭𝟬?"
    cb = T.fill(T.CALLBOOK, "Smita", "CelebCrush", my=T.my("Lakshya"), link=T.CALENDLY)
    assert cb == ("Sounds good. Here's Aman's calendar: https://calendly.com/aman-trypigeon/30min\n\n"
                  "He's my cofounder and will walk you through how we'd approach this for CelebCrush. Feel free to pick whatever time works for you.")
    assert "Aman, our cofounder, will join" in T.CALLBOOK_PROPOSED.format(time="tomorrow 4pm", my=T.my("Thea"), link=T.CALENDLY)
    assert T.fill(T.QUAL1, "Raj", "").startswith("Hey Raj, happy to put this together.") and "about you." in T.fill(T.QUAL1, "Raj", "")
    assert "I'm a 19-year-old founder building Pigeon" in T.opener("Lakshya", "A", "B", "c")


def test_markers():
    t = [m(1, 5, "sure X! Aman, my cofounder will take the call\n\ngrab any slot ... https://calendly.com/aman-trypigeon/30min")]
    assert rules.sent_marker(t, T.MARK_CALLBOOK)
    assert not rules.sent_marker(t, T.MARK_CALLBOOK, NOW)
    old = [m(1, 5, "Hey X! As promised, here's the list of Reddit conversations we found for Y.")]
    assert rules.sent_marker(old, T.MARK_LIST) and rules.sent_marker([m(1, 5, T.fill(T.LIST, "X", "Y"))], T.MARK_LIST)
    q = [m(1, 9, "opener"), m(0, 8, "sure!"), m(1, 7, T.fill(T.QUAL1, "X", "Y"))]
    assert rules.last_ours_has(q, T.MARK_QUAL1) and not rules.last_ours_has(q, T.MARK_QUAL2)


# ---------------------------------------------------------------- the agent with a fake LinkedIn account
class FakeAcc:
    def __init__(self, name, threads):
        self.name, self.threads, self.sent = name, threads, []
        self.me = {"name": name}

    def check_identity(self):
        return True

    def convs(self, since, max_pages=3):
        return [c for c in self.threads.values() if c["at"] >= since]

    def msgs(self, urn):
        return self.threads[urn]["msgs"]

    def send(self, urn, text, file=None):
        self.sent.append((urn, text, file))
        self.threads[urn]["msgs"].append({"mine": True, "at": int(time.time() * 1000), "text": text, "recalled": False})
        return {"ok": True, "status": 201}


@pytest.fixture
def agent(tmp_path, monkeypatch):
    import kestrel.linkedin.agent as A
    monkeypatch.setattr(A, "HOME", tmp_path)
    monkeypatch.setattr(A, "notify", lambda *a, **k: None)
    monkeypatch.setattr(A.brain, "available", lambda *a: False)
    monkeypatch.setattr(A, "calendly_from", lambda cfg: None)
    cfg = json.loads(EXAMPLE.read_text())
    cfg["dry_run"] = False  # these tests check what would really go out; FakeAcc never touches LinkedIn
    ag = A.Agent(cfg)
    ag.say = lambda *a, **k: ag.__dict__.setdefault("said", []).append(a)
    return ag


def thread(urn, first, last, msgs, headline="Founder"):
    nowms = int(time.time() * 1000)
    for x in msgs:
        x["at"] = nowms - x.pop("ago_h") * H
        x.setdefault("recalled", False)
    return {"urn": urn, "at": max(x["at"] for x in msgs), "first": first, "last": last, "headline": headline, "msgs": msgs}


def test_call_request_gets_link_once(agent):
    th = {"u1": thread("u1", "Smita", "Rao", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.2, "text": "can we hop on a call tomorrow?"}])}
    acc = FakeAcc("Lakshya", th)
    agent.store.set("last_send:Lakshya", 0)
    agent.check_inbox(acc)
    assert len(acc.sent) == 1
    assert acc.sent[0][1].startswith("Yep, that works.\n\nAman, my cofounder, will join the call. Could you book it here")
    # they write again asking for a call: link isn't sent twice
    th["u1"]["msgs"].append({"mine": False, "at": int(time.time() * 1000), "text": "let's do a call", "recalled": False})
    th["u1"]["at"] = int(time.time() * 1000)
    agent.check_inbox(acc)
    assert len(acc.sent) == 1


def test_dnc_gets_nothing(agent):
    agent.cfg["do_not_contact"] = ["Jane Doe"]
    th = {"u2": thread("u2", "Jane", "Doe", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.1, "text": "can we set up a call?"}])}
    acc = FakeAcc("Lakshya", th)
    agent.check_inbox(acc)
    assert acc.sent == []


def test_followup_queue_and_send(agent, monkeypatch):
    agent.cfg["sequence_start"] = "2020-01-01"
    monkeypatch.setattr(agent, "in_hours", lambda: True)
    monkeypatch.setattr("kestrel.linkedin.agent.time.sleep", lambda s: None)
    agent.targets = [{"name": "Neha Shah", "company": "Naya N Coco"}]
    th = {"u3": thread("u3", "Neha", "Shah", [{"mine": True, "ago_h": 100, "text": "opener"}, {"mine": True, "ago_h": 50, "text": "fu1"}]),
          "u10": thread("u10", "Saas", "Founder", [{"mine": True, "ago_h": 100, "text": "opener"}]),
          "u4": thread("u4", "Ravi", "K", [{"mine": True, "ago_h": 100, "text": "opener"}, {"mine": False, "ago_h": 90, "text": "not now"}])}
    acc = FakeAcc("Thea", th)
    agent.scan_followups(acc)
    q = agent.store.get("fuq:Thea")
    assert [x["urn"] for x in q] == ["u3"] and q[0]["step"] == 2
    agent.store.set("last_send:Thea", 0)
    agent.send_one_followup(acc)
    assert len(acc.sent) == 1 and "Naya N Coco could engage" in acc.sent[0][1]


# ---------------------------------------------------------------- openers, auto replies, lists
def test_opener_template_variants():
    t = T.opener("Thea", "Neha", "", "making coconut snacks.")
    assert "Came across what you're building and really liked how you're making coconut snacks. Curious" in t
    assert "I'm on the team building Pigeon, an AI agent" in t and "customers for you, along" in t
    assert T.opener("Lakshya", "A", "B", "x").count("I'm a 19-year-old founder building Pigeon") == 1


def test_list_request_queues_list_and_auto_reply(agent, monkeypatch):
    import kestrel.linkedin.agent as A
    agent.has_claude = True
    monkeypatch.setattr(A.brain, "triage", lambda *a, **k: {"list_request": True, "plain_yes": False, "call_request": False, "summary": "wants list"})
    monkeypatch.setattr(A.brain, "run", lambda *a, **k: '{"action":"reply","text":"sure, putting it together now. will send it over shortly","reason":""}')
    th = {"u5": thread("u5", "Neha", "Shah", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.1, "text": "sure but how does it work?"}])}
    acc = FakeAcc("Lakshya", th)
    agent.check_inbox(acc)
    assert acc.sent and acc.sent[0][1].startswith("Hey Neha, happy to put this together.\n\nBefore I start")
    q = agent.store.get("jobs")
    assert len(q) == 1 and q[0]["type"] == "list" and q[0]["urn"] == "u5"


def test_mixed_question_gets_answered_by_flow_reply(agent, monkeypatch):
    import kestrel.linkedin.agent as A
    agent.has_claude = True
    monkeypatch.setattr(A.brain, "triage", lambda *a, **k: {"list_request": True, "needs_lakshya": True, "summary": "list + how"})
    monkeypatch.setattr(A.brain, "run", lambda *a, **k: '{"action":"reply","text":"Pigeon helps D2C brands find and reach potential customers on Reddit.","reason":""}')
    th = {"u9": thread("u9", "Neha", "Shah", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.1, "text": "sure but how does it work?"}])}
    acc = FakeAcc("Lakshya", th)
    agent.check_inbox(acc)
    assert len(acc.sent) == 1 and acc.sent[0][1].startswith("Pigeon helps D2C brands")
    assert agent.store.get("jobs")[0]["type"] == "list"


def test_qualifying_questions_step_through(agent, monkeypatch):
    import kestrel.linkedin.agent as A
    agent.has_claude = True
    monkeypatch.setattr(A.brain, "triage", lambda *a, **k: {"summary": "answered"})
    monkeypatch.setattr(A.brain, "run", lambda *a, **k: '{"action":"none","text":"","reason":""}')
    q1 = T.fill(T.QUAL1, "Neha", "Naya")
    th = {"u10": thread("u10", "Neha", "Shah", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 3, "text": "yes"},
                                                  {"mine": True, "ago_h": 2.9, "text": q1}, {"mine": False, "ago_h": 0.1, "text": "not yet"}])}
    acc = FakeAcc("Lakshya", th)
    agent.check_inbox(acc)
    assert len(acc.sent) == 1 and acc.sent[0][1] == T.QUAL2


def test_flag_goes_to_lakshya(agent, monkeypatch):
    import kestrel.linkedin.agent as A
    agent.has_claude = True
    monkeypatch.setattr(A.brain, "triage", lambda *a, **k: {"summary": "wants a discount", "needs_lakshya": True})
    monkeypatch.setattr(A.brain, "run", lambda *a, **k: '{"action":"flag","text":"","reason":"discount ask"}')
    th = {"u6": thread("u6", "Ravi", "K", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 0.1, "text": "can u do $20?"}])}
    acc = FakeAcc("Thea", th)
    agent.check_inbox(acc)
    assert acc.sent == []
    assert any("NEEDS YOU" in str(x) for x in agent.said)


def test_list_result_sends_template_with_file(agent, tmp_path):
    agent.cfg["lists_send"] = True  # only when someone turns list sending on (it's off: Kestrel makes lists, a person sends them)
    th = {"u7": thread("u7", "Aasim", "Khan", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 2, "text": "yes please"}])}
    acc = FakeAcc("Lakshya", th)
    agent.accounts["Lakshya"] = acc
    f = tmp_path / "Fuse Demo List.xlsx"
    f.write_bytes(b"x")
    agent.on_list({"acct": "Lakshya", "urn": "u7", "name": "Aasim Khan", "first": "Aasim"},
                  {"path": str(f), "brand": "Fuse", "count": 12, "verdict": "", "users": ["a", "b"]})
    assert acc.sent[0][1].startswith("Hey Aasim, I've put together the list for Fuse.")
    assert acc.sent[0][2] == str(f)
    # never twice
    agent.on_list({"acct": "Lakshya", "urn": "u7", "name": "Aasim Khan", "first": "Aasim"}, {"path": str(f), "brand": "Fuse"})
    assert len(acc.sent) == 1


def test_build_xlsx(tmp_path):
    from openpyxl import load_workbook
    from kestrel.linkedin.lists import build_xlsx
    posts = {"p1": {"id": "p1", "user": "bob", "url": "https://www.reddit.com/r/x/comments/p1/", "created": 1796000000}}
    path = build_xlsx("Gud Gum", [{"id": "p1", "segment": "Gum chewers", "situation": "asked for sugar free gum (12 comments)",
                                   "why": "Why Gud Gum: plastic free gum", "comment": "try a natural chicle one", "dm": "hey saw ur post. find one yet?"}], posts, tmp_path)
    ws = load_workbook(path).active
    assert [c.value for c in ws[1]][:4] == ["#", "Segment", "Reddit user", "Link"]
    assert ws["C2"].value == "u/bob" and ws["D2"].hyperlink.target.startswith("https://www.reddit.com")
    assert ws.freeze_panes == "A2"


def _skip_gather_with_kestrel_batch():
    import time as _t
    from kestrel.linkedin.lists import gather

    class K:
        def search_many(self, qs):
            assert len(qs) == 2
            now = _t.time()
            return [{"id": "a", "created": now}, {"id": "a", "created": now}, {"id": "old", "created": now - 400 * 86400}, {"id": "b", "created": now}]
    assert [p["id"] for p in gather(K(), [{"q": "x"}, {"q": "y"}])] == ["a", "b"]


def test_raw_list_goes_to_whoever_asked(agent, tmp_path, monkeypatch):
    import kestrel.linkedin.jobs as J
    agent.cfg["lists_send"] = True  # only when list sending is turned on
    monkeypatch.setattr(J, "HOME", tmp_path)
    for d in ("inbox", "review", "approved", "sent"):
        (tmp_path / "demolists" / d).mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    (work / "Gud Gum Demo List.xlsx").write_bytes(b"x")
    th = {"u8": thread("u8", "Mayank", "Jain", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 2, "text": "yes send it"}])}
    acc = FakeAcc("Lakshya", th)
    agent.accounts["Lakshya"] = acc
    agent.store.set("waiting_lists", [{"acct": "Lakshya", "urn": "u8", "name": "Mayank Jain", "first": "Mayank", "brand": "Gud Gum"}])
    J.demolist_done(agent, {"work": str(work), "out_name": "Gud Gum Demo List.xlsx", "brand": "gudgum", "raw_stem": "gudgumdemolist"}, {"ok": True})
    assert acc.sent and acc.sent[0][1].startswith("Hey Mayank, I've put together the list for Gud Gum.")
    assert acc.sent[0][2].endswith("sent/Gud Gum Demo List.xlsx")
    assert agent.store.get("waiting_lists") == []


def test_make_list_claude(tmp_path, monkeypatch):
    import json as _j
    from kestrel.linkedin import worker

    def fake_run(prompt, cmd, cwd=None, tools="", timeout=0):
        assert "demolists_process.md" in prompt and "WebSearch" in tools and "Gud Gum Demo List.xlsx" in prompt
        (Path(cwd) / "Gud Gum Demo List.xlsx").write_bytes(b"x")
        (Path(cwd) / "verdict.md").write_text("kept 12 of 40")
        (Path(cwd) / "result.json").write_text(_j.dumps({"brand": "Gud Gum", "count": 12, "users": ["a"]}))
        return ""
    monkeypatch.setattr(worker.brain, "run", fake_run)
    res = worker.make_list({"name": "Mayank Jain", "brand": "Gud Gum", "out_dir": str(tmp_path / "lists" / "sent"), "thread": "THEM: yes"}, {"list_source": "claude"})
    assert res["brand"] == "Gud Gum" and res["count"] == 12 and res["path"].endswith("lists/sent/Gud Gum Demo List.xlsx")


def test_control_file(agent, tmp_path):
    import kestrel.linkedin.agent as A
    th = {"u9": thread("u9", "Miras", "Turkpen", [{"mine": True, "ago_h": 30, "text": "opener"}, {"mine": False, "ago_h": 20, "text": "sure send"}])}
    acc = FakeAcc("Lakshya", th)
    agent.accounts["Lakshya"] = acc
    agent.store.set("jobs", [{"id": "1", "type": "list", "name": "Sweta Patel", "acct": "Lakshya", "urn": "x", "due": 0}])
    (A.HOME / "control.json").write_text('{"remove_lists": ["Sweta Patel"], "add_lists": [{"name": "Miras Turkpen", "acct": "Lakshya"}]}')
    agent.control()
    q = agent.store.get("jobs")
    assert [j["name"] for j in q] == ["Miras Turkpen"] and not (A.HOME / "control.json").exists()
    # Sweta can't come back through the backlog
    agent.queue_list("Lakshya", {"urn": "x", "first": "Sweta", "last": "Patel"}, [])
    assert [j["name"] for j in agent.store.get("jobs")] == ["Miras Turkpen"]


def test_make_list_kestrel(tmp_path, monkeypatch):
    import subprocess as sp
    from kestrel.linkedin import worker
    calls = []

    class R:
        def __init__(self, out=""):
            self.returncode, self.stdout, self.stderr = 0, out, ""

    def fake_sub(args, **kw):
        calls.append(args[1:3] if args[0] == "kestrel" else args)
        return R('"username","subreddit"\n"bob","snacks"\n' if "leads" in args else "")
    monkeypatch.setattr(sp, "run", fake_sub)

    def fake_run(prompt, cmd, cwd=None, tools="", timeout=0):
        assert "kestrel_leads.csv" in prompt and (Path(cwd) / "kestrel_leads.csv").read_text().startswith('"username"')
        (Path(cwd) / "Oh! G Snack Demo List.xlsx").write_bytes(b"x")
        (Path(cwd) / "result.json").write_text('{"brand": "Oh! G Snack", "count": 11, "users": ["bob"]}')
        return ""
    monkeypatch.setattr(worker.brain, "run", fake_run)
    res = worker.make_list({"name": "Rohan Gandhi", "brand": "Oh! G Snack", "website": "https://ohgsnack.com", "out_dir": str(tmp_path / "sent"), "thread": ""},
                           {"list_source": "kestrel", "kestrel": {"cmd": "kestrel", "demo_profile_id": 7}})
    assert res["count"] == 11 and [c[0] for c in calls] == ["agent"] * 5
