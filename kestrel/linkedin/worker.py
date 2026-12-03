"""Slow jobs run here, in their own process, so the main loop keeps answering replies.

python -m kestrel.linkedin.worker JOB.json  -> writes JOB.result.json
  type "opener": read the connection's website, decide fit, write the {specific thing} clause
  type "list":   build the Reddit demo list xlsx
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from . import brain, lists


def opener(job: dict, cfg: dict) -> dict:
    p = (Path(__file__).resolve().parent / "prompts" / "opener.md").read_text()
    for k, v in {"NAME": job["name"], "HEADLINE": job.get("headline", ""), "COMPANY": job.get("company", ""), "SELLS": job.get("sells", "")}.items():
        p = p.replace("{{" + k + "}}", v or "")
    return brain._json(brain.run(p, cfg.get("claude_cmd", "claude"), tools="WebFetch,WebSearch", timeout=420))


# Reddit is read through Lakshya's Composio Reddit connection (Reddit's official API), so allow those tools
COMPOSIO_TOOLS = ",".join(f"{srv}__{t}" for srv in ("mcp__composio", "mcp__Composio", "mcp__claude_ai_Composio")
                          for t in ("COMPOSIO_SEARCH_TOOLS", "COMPOSIO_MULTI_EXECUTE_TOOL", "COMPOSIO_GET_TOOL_SCHEMAS", "COMPOSIO_MANAGE_CONNECTIONS"))


def make_list_claude(job: dict, cfg: dict) -> dict:
    """Claude finds the Reddit threads itself (web search), then runs Lakshya's demo-list process on them."""
    import re
    import shutil
    import time
    root = Path(__file__).resolve().parent
    brand = job.get("brand") or ""
    slug = re.sub(r"[^\w]+", "-", job["name"])
    work = Path(job["out_dir"]).parent / "work" / f"{slug}-{int(time.time())}"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(root / "prompts" / "demolists_process.md", work / "demolists_process.md")
    out_name = f"{brand or job['name']} Demo List.xlsx"
    p = (root / "prompts" / "list_claude.md").read_text()
    for k, v in {"NAME": job["name"], "HEADLINE": job.get("headline", ""), "BRAND": brand or "(work it out from their headline and the thread)",
                 "WEBSITE": job.get("website", ""), "THREAD": job.get("thread", "")[-4000:], "SEEN": ", ".join(job.get("seen_users", [])[-300:]) or "none",
                 "OUT": out_name}.items():
        p = p.replace("{{" + k + "}}", v)
    brain.run(p, cfg.get("claude_cmd", "claude"), cwd=str(work),
              tools="Read,Write,Edit,Bash(python3:*),Bash(pip3:*),WebSearch,WebFetch," + COMPOSIO_TOOLS, timeout=3000)
    res = json.loads((work / "result.json").read_text()) if (work / "result.json").exists() else {}
    files = [f for f in work.glob("*Demo List.xlsx")]
    if res.get("error") or not files:
        return {"error": res.get("error") or "no list file produced", "verdict": (work / "verdict.md").read_text()[:600] if (work / "verdict.md").exists() else ""}
    dest = Path(job["out_dir"])
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(files[0], dest / files[0].name)
    return {"path": str(dest / files[0].name), "brand": res.get("brand") or brand, "count": res.get("count"), "users": res.get("users", []),
            "verdict": (work / "verdict.md").read_text()[:600] if (work / "verdict.md").exists() else ""}


def _kestrel_cmd() -> str:
    """The kestrel CLI from this same venv, so lists use this Kestrel."""
    here = Path(sys.executable).with_name("kestrel")
    return str(here) if here.exists() else "kestrel"


def make_list_kestrel(job: dict, cfg: dict) -> dict:
    """Kestrel's own lead finder drafts the raw list on a dedicated demo profile, then Lakshya's .md process turns it into the list."""
    import re
    import shutil
    import subprocess
    import time
    k = cfg.get("kestrel") or {}
    kc, pid = k.get("cmd") or _kestrel_cmd(), k.get("demo_profile_id")
    if not pid:
        return {"error": "no kestrel.demo_profile_id in config.json"}
    root = Path(__file__).resolve().parent
    brand = job.get("brand") or ""
    slug = re.sub(r"[^\w]+", "-", job["name"])
    work = Path(job["out_dir"]).parent / "work" / f"{slug}-{int(time.time())}"
    work.mkdir(parents=True, exist_ok=True)
    website = job.get("website") or ""
    if not website:  # find the brand's site first (Claude reads it; no Reddit involved)
        pl = lists.plan(cfg.get("claude_cmd", "claude"), brand, "", job["name"], job.get("headline", ""), job.get("thread", ""))
        website, brand = pl.get("website") or "", brand or pl.get("brand") or ""
    if not website:
        return {"error": "couldn't find the brand's website"}

    def kx(*args, timeout=1800):
        r = subprocess.run([kc, "agent", *args], capture_output=True, text=True, timeout=timeout)
        (work / "kestrel.log").open("a").write(f"$ kestrel agent {' '.join(args)}\n{r.stdout[-4000:]}\n{r.stderr[-2000:]}\n")
        if r.returncode != 0:
            raise RuntimeError(f"kestrel agent {args[0]} failed: {(r.stderr or r.stdout)[-300:]}")
        return r.stdout

    pid = str(pid)
    kx("clear", pid, "--yes", timeout=120)  # the demo profile only ever holds the current brand's leads
    kx("setup", pid, website, "--extra", (job.get("thread", "") or "")[-1500:], "--headless", timeout=1800)
    kx("run", pid, "--mode", "find", "--minutes", str(k.get("demo_minutes", 25)), "--headless", timeout=3600)
    (work / "kestrel_leads.csv").write_text(kx("leads", pid, "--export", "-", timeout=120))
    try:
        (work / "kestrel_opps.txt").write_text(kx("opps", pid, "--headless", timeout=300))
    except Exception:
        pass
    shutil.copy(root / "prompts" / "demolists_process.md", work / "demolists_process.md")
    out_name = f"{brand or job['name']} Demo List.xlsx"
    p = (root / "prompts" / "list_kestrel.md").read_text()
    for kk, v in {"NAME": job["name"], "HEADLINE": job.get("headline", ""), "BRAND": brand, "WEBSITE": website,
                  "THREAD": job.get("thread", "")[-4000:], "SEEN": ", ".join(job.get("seen_users", [])[-300:]) or "none", "OUT": out_name}.items():
        p = p.replace("{{" + kk + "}}", v)
    brain.run(p, cfg.get("claude_cmd", "claude"), cwd=str(work), tools="Read,Write,Edit,Bash(python3:*),Bash(pip3:*),WebFetch", timeout=2400)
    return _collect(work, job, brand)


def _collect(work: Path, job: dict, brand: str) -> dict:
    import shutil
    res = json.loads((work / "result.json").read_text()) if (work / "result.json").exists() else {}
    files = list(work.glob("*Demo List.xlsx"))
    verdict = (work / "verdict.md").read_text()[:600] if (work / "verdict.md").exists() else ""
    if res.get("error") or not files:
        return {"error": res.get("error") or "no list file produced", "verdict": verdict}
    dest = Path(job["out_dir"])
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(files[0], dest / files[0].name)
    return {"path": str(dest / files[0].name), "brand": res.get("brand") or brand, "count": res.get("count"),
            "users": res.get("users", []), "verdict": verdict}


SKILL = "~/.claude/skills/reddit-leads"  # Aman's skill; it reads Reddit through Pigeon's reader (scripts/rl.sh)
SKILL_SCRIPTS = ("corpus.py", "scan.py", "get.py", "commenters.py", "build_xlsx.py")


def skill_tools(sk: Path, py: str) -> str:
    """Exactly the skill's own commands, and nothing else that runs."""
    run = [f"Bash(bash {sk}/scripts/rl.sh:*)"] + [f"Bash({py} {sk}/scripts/{s}:*)" for s in SKILL_SCRIPTS]
    return ",".join(["Read", "Write", "Edit", "Glob", "Grep", *run, "Bash(mkdir:*)", "Bash(ls:*)", "WebFetch", "WebSearch"])


def make_list_skill(job: dict, cfg: dict) -> dict:
    """Aman's reddit-leads skill, run as it is from where it lives, finds the people and writes <slug>demolist.xlsx.
    Kestrel keeps no copy of it. The sheet lands in demolists/inbox with the asker's name beside it, where Lakshya's
    demo-list process turns it into the list they get."""
    import os
    import re
    import shutil
    import time
    sk = Path(os.path.expanduser(cfg.get("leads_skill") or SKILL)).resolve()
    if not (sk / "SKILL.md").exists() or not (sk / "scripts" / "rl.sh").exists():
        return {"error": f"the reddit-leads skill isn't at {sk}"}
    home = Path(job["out_dir"]).parents[1]  # ~/.kestrel-app/linkedin
    brand, website = job.get("brand") or "", job.get("website") or ""
    if not website:  # find the brand's site first (Claude reads it; no Reddit involved)
        pl = lists.plan(cfg.get("claude_cmd", "claude"), brand, "", job["name"], job.get("headline", ""), job.get("thread", ""))
        website, brand = pl.get("website") or "", brand or pl.get("brand") or ""
    if not website:
        return {"error": "couldn't find the brand's website"}
    slug = re.sub(r"[^a-z0-9]+", "", (brand or job["name"]).lower()) or "brand"
    work = Path(os.path.expanduser(cfg.get("leads_dir") or "~/.kestrel-app/leads")) / f"{slug}-{int(time.time())}"
    work.mkdir(parents=True, exist_ok=True)
    py = sys.executable  # Kestrel's Python has openpyxl, which the skill's builder needs
    p = (Path(__file__).resolve().parent / "prompts" / "demolist_skill.md").read_text()
    for k, v in {"NAME": job["name"], "HEADLINE": job.get("headline", "") or "unknown", "BRAND": brand or "unknown", "WEBSITE": website,
                 "THREAD": (job.get("thread", "") or "")[-4000:] or "(not read)", "WORK": str(work), "SLUG": slug, "SK": str(sk), "PY": py,
                 "COUNT": str(cfg.get("demo_list_size", 10)), "SEEN": ", ".join(job.get("seen_users", [])[-300:]) or "none"}.items():
        p = p.replace("{{" + k + "}}", v)
    brain.run(p, cfg.get("claude_cmd", "claude"), cwd=str(work), tools=skill_tools(sk, py), timeout=int(cfg.get("demo_list_minutes", 60)) * 60)
    res = json.loads((work / "result.json").read_text()) if (work / "result.json").exists() else {}
    xlsx = work / f"{slug}demolist.xlsx"
    if res.get("error") or not xlsx.exists():
        return {"error": res.get("error") or "the skill produced no sheet", "work": str(work)}
    inbox = home / "demolists" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    shutil.copy(xlsx, inbox / xlsx.name)
    (inbox / f"{slug}demolist.txt").write_text(f"{job['name']}\n")  # line 1: who it's for (demolist_done matches on it)
    return {"inbox": str(inbox / xlsx.name), "work": str(work), "brand": res.get("brand") or brand, "website": res.get("website") or website,
            "count": res.get("count"), "good": res.get("good"), "users": res.get("users", []),
            "verdict": (work / "verdict.md").read_text()[:600] if (work / "verdict.md").exists() else ""}


def make_list(job: dict, cfg: dict) -> dict:
    src = cfg.get("list_source", "kestrel")
    if src == "skill":
        return make_list_skill(job, cfg)
    if src == "kestrel":
        return make_list_kestrel(job, cfg)
    if src == "claude":
        return make_list_claude(job, cfg)
    r = cfg.get("reddit") or {}
    api = lists.RedditAPI(r["client_id"], r["client_secret"], r.get("user_agent") or "macos:pigeon-lists:1.0 (by /u/pigeon)")
    return lists.make(api, cfg.get("claude_cmd", "claude"), job.get("brand", ""), job.get("website", ""), job["name"],
                      job.get("headline", ""), job.get("thread", ""), Path(job["out_dir"]), job.get("seen_users", []))


def main():
    jp = Path(sys.argv[1])
    job = json.loads(jp.read_text())
    cfg = json.loads(Path(job["config"]).read_text())
    try:
        if job["type"] == "opener":
            res = opener(job, cfg)
        elif job["type"] == "demolist":  # Lakshya's raw list -> his demo-list process (prompts/demolists_process.md)
            brain.run(job["prompt"], cfg.get("claude_cmd", "claude"), cwd=job["work"],
                      tools="Read,Write,Edit,Bash(python3:*),Bash(pip3:*),WebFetch,WebSearch", timeout=2400)
            res = {"ok": True}
        else:
            res = make_list(job, cfg)
    except Exception as e:
        res = {"error": f"{e}"[:400], "trace": traceback.format_exc()[-1500:]}
    jp.with_suffix(".result.json").write_text(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
