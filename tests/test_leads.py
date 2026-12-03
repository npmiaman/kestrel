"""Aman's reddit-leads skill inside Kestrel: the reader, the `kestrel leads` steps, and demo lists for people who said yes."""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from kestrel.leads import cli, reader, skill_dir


def raw_post(i, sub="trekkingIndia", author=None, days_ago=1, title="what food to carry on kedarkantha?", body="first solo trek in feb"):
    ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)).timestamp()
    return {"kind": "t3", "data": {"id": i, "subreddit": sub, "title": title, "permalink": f"/r/{sub}/comments/{i}/x/", "author": author or f"user_{i}",
                                   "created_utc": ts, "score": 3, "num_comments": 4, "selftext": body, "is_self": True}}


def test_reddit_shapes_match_pigeons_reader():
    p = reader.post_from(raw_post("abc1")["data"])
    assert p["id"] == "abc1" and p["url"] == "https://www.reddit.com/r/trekkingIndia/comments/abc1/x/" and p["link"] is None
    assert p["created"].endswith("Z") and p["body"] == "first solo trek in feb"
    t = reader.thread_from([{"data": {"children": [raw_post("abc1")]}},
                            {"data": {"children": [{"kind": "t1", "data": {"id": "c1", "parent_id": "t3_abc1", "author": "hiker", "body": "i carry mtr packets",
                                                                           "created_utc": time.time(), "replies": {"data": {"children": [
                                                                               {"kind": "t1", "data": {"id": "c2", "author": "user_abc1", "body": "thanks", "created_utc": time.time()}}]}}}},
                                                   {"kind": "more", "data": {"count": 7, "children": []}}]}}])
    assert [(c["author"], c["depth"], c["isOp"]) for c in t["comments"]] == [("hiker", 0, False), ("user_abc1", 1, True)] and t["notLoaded"] == 7


def test_api_search_pages_until_the_limit(monkeypatch):
    monkeypatch.setenv("KESTREL_READER", "api")
    calls = []

    def fake_get(path, **q):
        calls.append((path, q.get("after"), q.get("restrict_sr")))
        n = len(calls)
        return {"data": {"children": [raw_post(f"p{n}_{k}") for k in range(100)], "after": f"t3_{n}" if n < 3 else None}}
    monkeypatch.setattr(reader, "_get", fake_get)
    posts = reader.search("food", sub="r/trekkingIndia", limit=150)
    assert len(posts) == 150 and calls[0] == ("/r/trekkingIndia/search", None, 1) and calls[1][1] == "t3_1"


def test_reader_uses_the_api_only_when_an_app_is_saved(monkeypatch):
    monkeypatch.delenv("KESTREL_READER", raising=False)
    monkeypatch.setattr(reader, "app", lambda: ("", ""))
    assert reader.source() == "vm"
    monkeypatch.setattr(reader, "app", lambda: ("id", "secret"))
    assert reader.source() == "api"


@pytest.fixture
def fake_reddit(monkeypatch):
    posts = {"a": [reader.post_from(raw_post(f"t{k}", author=f"trekker{k}")["data"]) for k in range(5)]}

    def search(q, sub=None, t="month", limit=100, sort="new"):
        return posts["a"] if "food" in q else []
    monkeypatch.setattr(reader, "search", search)
    monkeypatch.setattr(reader, "thread", lambda tid, limit=500: {"post": posts["a"][0], "comments": [
        {"id": "c1", "author": "pgguy", "body": "i live in a pg and the food is bad, i carry snacks on every trek", "created": posts["a"][0]["created"]}]})
    return posts


def test_the_skill_steps_run_end_to_end_and_build_the_sheet(tmp_path, fake_reddit, capsys):
    w = tmp_path / "work"
    w.mkdir()
    (w / "q.txt").write_text("trekkingIndia|food\n-|nothing here\n")
    assert "2 searches" in cli.search_batch(str(w), "a", str(w / "q.txt"))
    cli.main(["corpus", str(w), "a"])
    assert "corpus now 5" in capsys.readouterr().out
    cli.main(["scan", str(w), "--title", "kedarkantha", "--limit", "3"])
    assert "5 match" in capsys.readouterr().out
    cli.thread_batch(str(w), "t1", ["t0"])
    cli.main(["commenters", str(w), "t1", "--rx", "pg"])
    assert "u/pgguy" in capsys.readouterr().out
    leads = [{"id": "t1", "segment": "Trek planner", "signal": "Situation", "grade": "Good", "why": "first solo trek",
              "comment": "kedarkantha in feb is cold, carry extra", "dm": "hey, saw your post about doing kedarkantha solo. do u carry food or eat at camp?"},
             {"id": "t0", "user": "pgguy", "segment": "PG", "signal": "Comment", "grade": "Maybe", "why": "lives in a pg", "dm": "hey, saw your comment about pg food. what do u eat on treks?"}]
    (w / "leads.json").write_text(json.dumps(leads))
    cli.main(["build", str(w / "leads.json"), "--name", "indicrootsdemolist", "--website", "https://indicroots.in", "--sheet", "Indic Roots", "--out-dir", str(w)])
    assert "2 leads" in capsys.readouterr().out and (w / "indicrootsdemolist.xlsx").exists()
    from openpyxl import load_workbook
    rows = list(load_workbook(w / "indicrootsdemolist.xlsx").active.values)
    assert rows[0][:3] == ("#", "Company website", "Segment") and rows[1][1] == "https://indicroots.in" and rows[2][5] == "u/pgguy"


def test_the_builder_still_refuses_dashes_and_links(tmp_path, fake_reddit, capsys):
    w = tmp_path / "work"
    w.mkdir()
    (w / "q.txt").write_text("trekkingIndia|food\n")
    cli.search_batch(str(w), "a", str(w / "q.txt"))
    cli.main(["corpus", str(w), "a"])
    (w / "leads.json").write_text(json.dumps([{"id": "t1", "segment": "Trek", "signal": "Stated", "dm": "hey — check www.x.com"}]))
    with pytest.raises(SystemExit):
        cli.main(["build", str(w / "leads.json"), "--name", "xdemolist", "--out-dir", str(w)])
    out = capsys.readouterr().out
    assert "em/en dash" in out and "has a link" in out


def test_the_skill_ships_with_kestrel_and_uses_kestrel_leads():
    sk = skill_dir()
    text = (sk / "SKILL.md").read_text() + "".join(p.read_text() for p in (sk / "reference").glob("*.md"))
    assert "kestrel leads search" in text and "rl.sh" not in text and "$PY" not in text and "~/.claude/skills" not in text
    assert "Don't write too perfect" in text and "One lead per author" in text  # Aman's rules came over word for word
    run = (sk / "run.md").read_text()
    assert "{{WEBSITE}}" in run and "kestrel leads build" in run and "never mention Pigeon" in run


# ---------------------------------------------------------------- LinkedIn: someone said yes to a list
def test_worker_runs_the_skill_and_hands_the_sheet_to_lakshyas_process(tmp_path, monkeypatch):
    from kestrel.linkedin import worker
    seen = {}

    def fake_run(prompt, cmd, cwd=None, tools="", timeout=0):
        seen.update(prompt=prompt, tools=tools, cwd=cwd, timeout=timeout)
        assert (Path(cwd) / "SKILL.md").exists() and (Path(cwd) / "reference" / "messages.md").exists()
        (Path(cwd) / "gudgumdemolist.xlsx").write_bytes(b"x")
        (Path(cwd) / "result.json").write_text('{"brand": "Gud Gum", "count": 9, "good": 4, "users": ["bob"]}')
        (Path(cwd) / "verdict.md").write_text("kept 9 of 40")
        return ""
    monkeypatch.setattr(worker.brain, "run", fake_run)
    home = tmp_path / "linkedin"
    res = worker.make_list({"name": "Mayank Jain", "brand": "Gud Gum", "website": "https://gudgum.in", "headline": "Founder, Gud Gum",
                            "thread": "THEM: yes send it", "out_dir": str(home / "lists" / "sent"), "seen_users": ["old1"]},
                           {"list_source": "skill", "demo_list_size": 12, "leads_dir": str(tmp_path / "leads")})
    assert res["inbox"].endswith("demolists/inbox/gudgumdemolist.xlsx") and res["good"] == 4
    assert (home / "demolists" / "inbox" / "gudgumdemolist.txt").read_text().strip() == "Mayank Jain"
    p = seen["prompt"]
    assert "Mayank Jain" in p and "https://gudgum.in" in p and "About 12 leads" in p and "old1" in p and "{{" not in p
    assert "Bash(kestrel leads:*)" in seen["tools"] and "Bash(" not in seen["tools"].replace("Bash(kestrel leads:*)", "").replace("Bash(mkdir:*)", "").replace("Bash(ls:*)", "").replace("Bash(cd:*)", "")


def test_worker_reports_when_the_skill_finds_nothing(tmp_path, monkeypatch):
    from kestrel.linkedin import worker
    monkeypatch.setattr(worker.brain, "run", lambda prompt, cmd, cwd=None, **k: (Path(cwd) / "result.json").write_text('{"error": "Reddit has nobody talking about this"}'))
    res = worker.make_list({"name": "A B", "brand": "X", "website": "https://x.com", "out_dir": str(tmp_path / "l" / "lists" / "sent")},
                           {"list_source": "skill", "leads_dir": str(tmp_path / "leads")})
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
    assert [j["type"] for j in ag.store.get("jobs")] == ["list"]
    started = []
    monkeypatch.setattr("kestrel.linkedin.agent.subprocess.Popen", lambda *a, **k: started.append(a[0]) or type("P", (), {"poll": lambda s: None})())
    ag.run_jobs()  # a dry run still builds lists (building isn't sending)
    assert started and started[0][2] == "kestrel.linkedin.worker"
    ag.on_list({"acct": "Lakshya", "name": "Mayank Jain"}, {"inbox": "x", "brand": "Gud Gum", "count": 9, "good": 4})
    assert [e["kind"] for e in ag.store.events_since(0)] == ["rawlist_built"] and ag.said[-1][0] == "leads found"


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
