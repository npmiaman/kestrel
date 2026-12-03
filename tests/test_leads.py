"""Demo lists for people who said yes on LinkedIn: Kestrel runs Aman's reddit-leads skill from where it lives
(~/.claude/skills/reddit-leads, which reads Reddit through Pigeon's reader) and keeps no copy of it."""
import json
import sys
from pathlib import Path

import pytest

from kestrel.linkedin import worker


def fake_skill(tmp_path):
    sk = tmp_path / "skills" / "reddit-leads"
    (sk / "scripts").mkdir(parents=True)
    (sk / "SKILL.md").write_text("# reddit-leads")
    (sk / "scripts" / "rl.sh").write_text("#!/bin/bash")
    return sk


def test_kestrel_keeps_no_copy_of_the_skill_or_the_reader():
    root = Path(worker.__file__).resolve().parents[1]
    assert not (root / "leads").exists()
    assert worker.SKILL == "~/.claude/skills/reddit-leads"


def test_worker_runs_the_skill_where_it_lives_and_hands_the_sheet_to_lakshyas_process(tmp_path, monkeypatch):
    sk = fake_skill(tmp_path)
    seen = {}

    def fake_run(prompt, cmd, cwd=None, tools="", timeout=0):
        seen.update(prompt=prompt, tools=tools, cwd=cwd, timeout=timeout)
        (Path(cwd) / "gudgumdemolist.xlsx").write_bytes(b"x")
        (Path(cwd) / "result.json").write_text('{"brand": "Gud Gum", "count": 9, "good": 4, "users": ["bob"]}')
        (Path(cwd) / "verdict.md").write_text("kept 9 of 40")
        return ""
    monkeypatch.setattr(worker.brain, "run", fake_run)
    home = tmp_path / "linkedin"
    res = worker.make_list({"name": "Mayank Jain", "brand": "Gud Gum", "website": "https://gudgum.in", "headline": "Founder, Gud Gum",
                            "thread": "THEM: yes send it", "out_dir": str(home / "lists" / "sent"), "seen_users": ["old1"]},
                           {"list_source": "skill", "demo_list_size": 12, "leads_dir": str(tmp_path / "leads"), "leads_skill": str(sk)})
    assert res["inbox"].endswith("demolists/inbox/gudgumdemolist.xlsx") and res["good"] == 4
    assert (home / "demolists" / "inbox" / "gudgumdemolist.txt").read_text().strip() == "Mayank Jain"
    p = seen["prompt"]
    assert "Mayank Jain" in p and "https://gudgum.in" in p and "About 12 leads" in p and "old1" in p and "{{" not in p
    assert f"{sk}/SKILL.md" in p and f"bash {sk}/scripts/rl.sh" in p and f"{sys.executable} {sk}/scripts/build_xlsx.py" in p
    assert not list(Path(seen["cwd"]).glob("SKILL.md"))  # run from the skill, not a copy
    # only the skill's own commands may run
    runs = [t for t in seen["tools"].split(",") if t.startswith("Bash(")]
    assert f"Bash(bash {sk}/scripts/rl.sh:*)" in runs and f"Bash({sys.executable} {sk}/scripts/scan.py:*)" in runs
    assert all(f"{sk}/scripts/" in t or t in ("Bash(mkdir:*)", "Bash(ls:*)") for t in runs)


def test_worker_says_so_when_the_skill_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(worker.brain, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run")))
    res = worker.make_list({"name": "A B", "brand": "X", "website": "https://x.com", "out_dir": str(tmp_path / "l" / "lists" / "sent")},
                           {"list_source": "skill", "leads_skill": str(tmp_path / "nowhere")})
    assert "reddit-leads skill isn't at" in res["error"]


def test_worker_reports_when_the_skill_finds_nothing(tmp_path, monkeypatch):
    sk = fake_skill(tmp_path)
    monkeypatch.setattr(worker.brain, "run", lambda prompt, cmd, cwd=None, **k: (Path(cwd) / "result.json").write_text('{"error": "Reddit has nobody talking about this"}'))
    res = worker.make_list({"name": "A B", "brand": "X", "website": "https://x.com", "out_dir": str(tmp_path / "l" / "lists" / "sent")},
                           {"list_source": "skill", "leads_dir": str(tmp_path / "leads"), "leads_skill": str(sk)})
    assert res["error"] == "Reddit has nobody talking about this"


def make_agent(tmp_path, monkeypatch, dry=True):
    import kestrel.linkedin.agent as A
    import kestrel.linkedin.jobs as J
    for m in (A, J):
        monkeypatch.setattr(m, "HOME", tmp_path)
    monkeypatch.setattr(A, "notify", lambda *a, **k: None)
    monkeypatch.setattr(A.brain, "available", lambda *a: True)
    monkeypatch.setattr(A, "calendly_from", lambda cfg: None)
    cfg = json.loads((Path(A.__file__).parent / "config.example.json").read_text())
    cfg["dry_run"] = dry
    ag = A.Agent(cfg)
    ag.said = []
    ag.say = lambda *a, **k: ag.said.append(a)
    return ag


def test_a_list_request_queues_the_skill_and_waits_for_the_finished_list(tmp_path, monkeypatch):
    ag = make_agent(tmp_path, monkeypatch)
    ag.targets = [{"name": "Mayank Jain", "company": "Gud Gum"}]
    ag.queue_list("Lakshya", {"urn": "u8", "first": "Mayank", "last": "Jain", "headline": "Founder"}, [], delay_min=0)
    assert [(w["name"], w["brand"]) for w in ag.store.get("waiting_lists")] == [("Mayank Jain", "Gud Gum")]
    assert any(t == "demo list started" and "Mayank Jain (Gud Gum) said yes" in m for t, m, *_ in ag.said)
    assert [j["type"] for j in ag.store.get("jobs")] == ["list"]
    started = []
    monkeypatch.setattr("kestrel.linkedin.agent.subprocess.Popen", lambda *a, **k: started.append(a[0]) or type("P", (), {"poll": lambda s: None})())
    ag.run_jobs()  # a dry run still builds lists (building isn't sending)
    assert started and started[0][2] == "kestrel.linkedin.worker"
    ag.on_list({"acct": "Lakshya", "name": "Mayank Jain"}, {"inbox": "x", "brand": "Gud Gum", "count": 9, "good": 4})
    assert [e["kind"] for e in ag.store.events_since(0)] == ["list_started", "rawlist_built"] and ag.said[-1][0] == "leads found"


def test_a_dry_run_never_opens_openers_or_sends_a_finished_list(tmp_path, monkeypatch):
    import kestrel.linkedin.jobs as J
    ag = make_agent(tmp_path, monkeypatch)
    ag.store.set("jobs", [{"id": "o1", "type": "opener", "due": 0}])
    monkeypatch.setattr("kestrel.linkedin.agent.subprocess.Popen", lambda *a, **k: pytest.fail("no opener in dry run"))
    ag.run_jobs()
    work = tmp_path / "work"
    work.mkdir()
    (work / "Gud Gum Demo List.xlsx").write_bytes(b"x")
    ag.store.set("waiting_lists", [{"acct": "Lakshya", "urn": "u8", "name": "Mayank Jain", "first": "Mayank", "brand": "Gud Gum"}])
    for d in ("review", "sent", "inbox", "approved"):
        (tmp_path / "demolists" / d).mkdir(parents=True, exist_ok=True)
    J.demolist_done(ag, {"work": str(work), "out_name": "Gud Gum Demo List.xlsx", "brand": "gudgum", "raw_stem": "gudgumdemolist"}, {"ok": True})
    assert (tmp_path / "demolists" / "review" / "Gud Gum Demo List.xlsx").exists()
    assert not list((tmp_path / "demolists" / "sent").iterdir()) and ag.store.get("waiting_lists")


def test_live_kestrel_still_never_sends_a_list_while_lists_send_is_off(tmp_path, monkeypatch):
    """Aman: make the sheet, don't send it to them. Even live, with someone waiting and the account ready."""
    import kestrel.linkedin.jobs as J
    ag = make_agent(tmp_path, monkeypatch, dry=False)
    assert ag.cfg["lists_send"] is False
    tried = []

    class Acc:
        name = "Lakshya"
        def msgs(self, urn): return []
        def send(self, *a, **k): tried.append(a); return {"ok": True}
    monkeypatch.setattr(ag, "ready", lambda a: Acc())
    monkeypatch.setattr(ag, "recent_convs", lambda acc, days=60: [{"urn": "u8", "first": "Mayank", "last": "Jain"}])
    # the one door every message goes through refuses a list
    assert ag._send(Acc(), "u8", "here is your list", "list", "Mayank Jain", min_gap=0) is False
    # a finished sheet stays in review
    work = tmp_path / "work"
    work.mkdir()
    (work / "Gud Gum Demo List.xlsx").write_bytes(b"x")
    ag.store.set("waiting_lists", [{"acct": "Lakshya", "urn": "u8", "name": "Mayank Jain", "first": "Mayank", "brand": "Gud Gum"}])
    for d in ("review", "sent", "inbox", "approved"):
        (tmp_path / "demolists" / d).mkdir(parents=True, exist_ok=True)
    J.demolist_done(ag, {"work": str(work), "out_name": "Gud Gum Demo List.xlsx", "brand": "gudgum", "raw_stem": "gudgumdemolist"}, {"ok": True})
    assert (tmp_path / "demolists" / "review" / "Gud Gum Demo List.xlsx").exists()
    assert any("send it yourself" in m for t, m, *_ in ag.said if t == "demo list ready")
    # an approved one is never picked up for sending
    (tmp_path / "demolists" / "approved" / "Gud Gum Demo List.xlsx").write_bytes(b"x")
    (tmp_path / "demolists" / "approved" / "Gud Gum Demo List.txt").write_text("Mayank Jain\n")
    J.demolists(ag)
    assert (tmp_path / "demolists" / "approved" / "Gud Gum Demo List.xlsx").exists()
    assert not tried and not list((tmp_path / "demolists" / "sent").iterdir())


def test_approving_a_list_moves_it_and_names_who_gets_it(tmp_path, monkeypatch):
    import kestrel.linkedin.agent as A
    from kestrel.linkedin import manage
    for m in (A, manage):
        monkeypatch.setattr(m, "HOME", tmp_path)
    monkeypatch.setattr(manage, "running", lambda: False)
    manage.setup()
    from kestrel.linkedin.store import Store
    Store(str(tmp_path / "linkedin-dry.db")).set("waiting_lists", [{"name": "Mayank Jain", "brand": "Gud Gum", "acct": "Lakshya", "urn": "u8"}])
    (tmp_path / "demolists" / "review" / "Gud Gum Demo List.xlsx").write_bytes(b"x")
    assert [f["file"] for f in manage.lists()["review"]] == ["Gud Gum Demo List.xlsx"]
    assert "approved" in manage.approve_list("Gud Gum Demo List.xlsx")
    assert (tmp_path / "demolists" / "approved" / "Gud Gum Demo List.txt").read_text().strip() == "Mayank Jain"
    with pytest.raises(ValueError):
        manage.approve_list("nope.xlsx")
    assert manage.make_list("Asha M", "Thea").startswith("queued: Asha M on Thea's account")
    assert json.loads((tmp_path / "control.json").read_text()) == {"add_lists": [{"name": "Asha M", "acct": "Thea"}]}
