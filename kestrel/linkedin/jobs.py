"""Weekly jobs: Mon/Sat team update, learning review, demo lists. (Client runs and trackers are Kestrel's own.)"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import brain, rules, templates as T

HOME = Path(os.environ.get("KESTREL_LINKEDIN_HOME") or os.path.expanduser("~/.kestrel-app/linkedin"))
PROMPTS = Path(__file__).resolve().parent / "prompts"


# ------------------------------------------------------------------ Mon/Sat: team update (a Mac notification and a file; never emailed)
def reports(agent) -> None:
    day = rules.ist().strftime("%a")
    since = time.time() - (2 if day == "Mon" else 5) * 86400  # Sat covers Mon-Fri, Mon covers the weekend
    out_dir = HOME / "reports" / rules.ist().strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    # team update for Lakshya and Aman: wins, issues, missed
    ev = agent.store.events_since(since)
    c = lambda k: sum(1 for e in ev if e["kind"] == k)
    fus = sum(1 for e in ev if e["kind"].startswith("FU"))
    wins = [e["name"] for e in ev if e["kind"] == "won"]
    issues = [f"{e['account']}: {e['kind']} {e['name']} {e.get('err', '')}"[:120] for e in ev if e["kind"] in ("send_failed", "blocked")]
    missed = [e["name"] for e in ev if e["kind"] == "reply" and (e.get("triage") or {}).get("needs_lakshya")]
    text = (f"Since {datetime.fromtimestamp(since):%a %d %b}:\n"
            f"replies {c('reply')}, call links {c('callbook')}, calls booked {c('call_booked')}, reminders {c('reminder')}, "
            f"follow-ups {fus}, list requests {c('list_request')}\n"
            f"Wins: {', '.join(wins) or 'none'}\n"
            f"Issues: {'; '.join(issues) or 'none'}\n"
            f"Replies that needed you: {', '.join(sorted(set(missed))) or 'none'}")
    (out_dir / "team-update.txt").write_text(text)
    agent.say(f"{day} update", text)


# ------------------------------------------------------------------ weekly learning review (suggests; never changes templates)
def learning(agent) -> None:
    ev = agent.store.events_since(time.time() - 7 * 86400)
    if not ev or not agent.has_claude:
        return
    lines = "\n".join(json.dumps({k: v for k, v in e.items() if k != "at"}, ensure_ascii=False)[:400] for e in ev[-600:])
    note = brain.run((PROMPTS / "learning.md").read_text().replace("{{EVENTS}}", lines), agent.cfg.get("claude_cmd", "claude"), timeout=300)
    d = HOME / "learning"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rules.ist():%Y-%m-%d}.md").write_text(note)
    agent.say("weekly lessons", f"This week's ICP and funnel review is in ~/.kestrel-app/linkedin/learning/{rules.ist():%Y-%m-%d}.md")


# ------------------------------------------------------------------ demo lists
# inbox/<brand>demolist.xlsx  -> Claude builds "<Brand> Demo List.xlsx" into review/ (his demo-list process)
# approved/<Brand> Demo List.xlsx -> sent on LinkedIn with his list message, then moved to sent/
def demolists(agent) -> None:
    base = HOME / "demolists"
    for sub in ("inbox", "review", "approved", "sent", "work"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    for raw in sorted((base / "inbox").glob("*.xlsx")):
        if agent.store.done("demolist_built", raw.name) or not agent.has_claude:
            continue
        agent.store.mark("demolist_built", raw.name)
        brand = re.sub(r"(?i)[ _-]*demo[ _-]*list.*$", "", raw.stem).strip() or raw.stem
        sq = rules.norm(brand).replace(" ", "")
        for w in agent.store.get("waiting_lists") or []:  # use the brand's real spelling ("gudgum" -> "Gud Gum")
            if w.get("brand") and rules.norm(w["brand"]).replace(" ", "") == sq:
                brand = w["brand"]
                break
        website, notes = _site_from_raw(raw), ""
        side = raw.with_suffix(".txt")
        if side.exists():
            notes = side.read_text()[:3000]
        work = base / "work" / f"{brand}-{int(time.time())}"
        work.mkdir(parents=True)
        shutil.copy(raw, work / raw.name)
        shutil.copy(PROMPTS / "demolists_process.md", work / "demolists_process.md")
        out_name = f"{brand} Demo List.xlsx"
        p = (PROMPTS / "demolist.md").read_text().replace("{{RAW}}", raw.name).replace("{{BRAND}}", brand) \
            .replace("{{WEBSITE}}", website or "see the Company website column").replace("{{NOTES}}", notes) \
            .replace("{{DELIVERED}}", str(base / "sent")).replace("{{OUT}}", out_name)
        agent.queue_job({"type": "demolist", "acct": "", "name": brand, "brand": brand, "work": str(work), "out_name": out_name, "prompt": p,
                         "raw_stem": raw.stem})
        agent.say("raw list received", f"Building the {brand} list from {raw.name} now.")

    for f in sorted((base / "approved").glob("*.xlsx")) if not agent.dry and agent.cfg.get("lists_send", False) else []:
        brand = re.sub(r"(?i)\s*demo\s*list$", "", f.stem).strip()
        who = [t for t in agent.targets if rules.norm(t.get("company")) == rules.norm(brand)]
        side = f.with_suffix(".txt")  # optional: "Firstname Lastname" on line 1 when the brand isn't in the targets
        if side.exists():
            n = side.read_text().strip().splitlines()[0]
            who = [{"name": n, "company": brand, "account": ""}]
        if len(who) != 1:
            if not agent.store.done("demolist_ask", f.name):
                agent.store.mark("demolist_ask", f.name)
                agent.say("who gets this list?", f"Couldn't tell who {f.name} is for. Put their full name in '{f.stem}.txt' next to it.", True)
            continue
        t = who[0]
        sent = False
        for a in ([t["account"]] if t.get("account") in agent.cfg["accounts"] else list(agent.cfg["accounts"])):
            acc = agent.ready(a)
            if not acc:
                continue
            for c in agent.recent_convs(acc, days=60):
                if rules.norm(f"{c['first']} {c['last']}") == rules.norm(t["name"]):
                    msgs = acc.msgs(c["urn"])
                    if rules.sent_marker(msgs, T.MARK_LIST, now_cut(30)):
                        sent = True
                        break
                    text = T.fill(T.LIST, rules.first_name(c["first"]), brand)
                    if agent._send(acc, c["urn"], text, "list", t["name"], file=str(f)):
                        sent = True
                    break
            if sent:
                break
        if sent:
            shutil.move(str(f), str(base / "sent" / f.name))
            agent.say("list sent", f"{f.name} sent to {t['name']}.")


def demolist_done(agent, job: dict, res: dict) -> None:
    """Worker finished a list from Lakshya's raw file: send it to whoever asked for that brand, else leave it in review/."""
    base = HOME / "demolists"
    work, out_name, brand = Path(job["work"]), job["out_name"], job["brand"]
    if res.get("error") or not (work / out_name).exists():
        agent.say("demo list failed", f"{brand}: {res.get('error') or 'no file produced'}. Work folder: {work}", True)
        agent.store.event("", "list_failed", brand, res.get("error") or "no file produced")
        return
    shutil.copy(work / out_name, base / "review" / out_name)
    verdict = (work / "verdict.md").read_text()[:600] if (work / "verdict.md").exists() else ""
    if verdict:
        shutil.copy(work / "verdict.md", base / "review" / f"{brand} verdict.md")
    agent.store.event("", "demolist_ready", brand, verdict)
    waiting = agent.store.get("waiting_lists") or []
    b = rules.norm(brand).replace(" ", "")
    hits = [w for w in waiting if w.get("brand") and (rules.norm(w["brand"]).replace(" ", "") in b or b in rules.norm(w["brand"]).replace(" ", ""))]
    side = base / "inbox" / (job.get("raw_stem", "") + ".txt")
    if not hits and side.exists():
        who = rules.norm(side.read_text().strip().splitlines()[0]) if side.read_text().strip() else ""
        hits = [w for w in waiting if rules.norm(w["name"]) == who]
    if len(hits) == 1 and agent.cfg.get("lists_send", False) and agent.cfg.get("lists_auto_send", True) and not agent.dry:
        w = hits[0]
        acc = agent.ready(w["acct"])
        if acc:
            path = base / "sent" / out_name
            shutil.copy(base / "review" / out_name, path)
            agent.send_list(acc, w, {"path": str(path), "brand": w.get("brand") or brand, "verdict": verdict})
            (base / "review" / out_name).unlink(missing_ok=True)
            agent.store.set("waiting_lists", [x for x in waiting if x is not w and x.get("urn") != w["urn"]])
            return
    who = "nobody waiting matched" if not hits else f"{len(hits)} people match"
    how = "Approve it in the dashboard to send it" if agent.cfg.get("lists_send", False) else "Kestrel doesn't send lists: open it and send it yourself"
    agent.say("demo list ready", f"{out_name} is in ~/.kestrel-app/linkedin/demolists/review ({who}). {how}.\n{verdict[:200]}", True)


def now_cut(days: int) -> int:
    return int((time.time() - days * 86400) * 1000)


def _site_from_raw(p: Path) -> str:
    try:
        from openpyxl import load_workbook
        ws = load_workbook(p, read_only=True).active
        rows = ws.iter_rows(values_only=True)
        head = [str(h or "").strip().lower() for h in next(rows)]
        if "company website" in head:
            i = head.index("company website")
            for r in rows:
                if r[i]:
                    return str(r[i])
    except Exception:
        pass
    return ""
