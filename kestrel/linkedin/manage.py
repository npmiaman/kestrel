"""`kestrel linkedin ...`: set up, sign in, test, start/stop under launchd, status, logs, wins, import from Lakshya's Mac."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from . import baton
from .agent import HOME, db_name

LABEL = "com.amanpandit.kestrel.linkedin"
PLIST = Path("~/Library/LaunchAgents").expanduser() / f"{LABEL}.plist"
EXAMPLE = Path(__file__).with_name("config.example.json")
# from Lakshya's config.json: the lists and settings that carry his history. Never his Gmail, billing or tokens.
CARRY = ("do_not_contact", "lists_already_sent", "openers_hold", "sequence_start", "list_backlog_since", "send_hours_ist",
         "caps", "gap_seconds", "followup_scan_ist", "poll_seconds", "lists_auto_send")  # not list_source or list_delay_min: Kestrel builds lists with the skill, started as soon as they say yes


def cfg_path() -> Path:
    return HOME / "config.json"


def load() -> dict:
    return json.loads(cfg_path().read_text())


def save(cfg: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = cfg_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    tmp.replace(cfg_path())


def setup() -> dict:
    """Writes the config (dry run on) if there isn't one yet."""
    if not cfg_path().exists():
        save(json.loads(EXAMPLE.read_text()))
    for d in ("logs", "jobs", "demolists/inbox", "demolists/review", "demolists/approved", "demolists/sent"):
        (HOME / d).mkdir(parents=True, exist_ok=True)
    return load()


def import_from(folder: str) -> list[str]:
    """Bring over what lives only on Lakshya's Mac: targets.json, config.json (lists only) and pigeon.db.

    pigeon.db becomes both linkedin.db and linkedin-dry.db, so the dry run knows everything already sent
    and doesn't treat old threads as new. Dry run stays on whatever his config said."""
    src = Path(folder).expanduser()
    cfg = setup()
    did = []
    t = src / "targets.json"
    if t.exists():
        n = len(json.loads(t.read_text()))
        shutil.copy(t, HOME / "targets.json")
        did.append(f"targets.json: {n} people")
    c = src / "config.json"
    if c.exists():
        his = json.loads(c.read_text())
        for k in CARRY:
            if k in his:
                cfg[k] = his[k]
        for k, v in (his.get("jobs") or {}).items():
            if k in cfg["jobs"]:
                cfg["jobs"][k] = v
        if (his.get("kestrel") or {}).get("demo_profile_id"):
            did.append(f"his demo profile id ({his['kestrel']['demo_profile_id']}) was NOT copied: it's a profile on his Kestrel, not this one")
        cfg["dry_run"] = True
        save(cfg)
        did.append(f"config.json: {len(cfg.get('do_not_contact', []))} do-not-contact names, "
                   f"{len(cfg.get('lists_already_sent', []))} lists already sent")
    d = src / "pigeon.db"
    if d.exists():
        for name in (db_name(False), db_name(True)):
            dest = HOME / name
            if dest.exists():
                dest.rename(dest.with_name(f"{dest.name}.before-import-{int(time.time())}"))
            s, o = sqlite3.connect(f"file:{d}?mode=ro", uri=True), sqlite3.connect(dest)
            s.backup(o)
            o.close()
            s.close()
        n = sqlite3.connect(HOME / db_name(False)).execute("select count(*) from done").fetchone()[0]
        did.append(f"pigeon.db: {n} things already done (sent, seen, booked)")
    return did or ["nothing found: put targets.json, config.json and pigeon.db in that folder"]


def login(names: list[str] | None = None) -> list[str]:
    """Opens each account's own Chrome window on LinkedIn so the person can sign in once."""
    from .li import launch_chrome
    cfg = setup()
    out = []
    for name, a in cfg["accounts"].items():
        if names and name not in names:
            continue
        launch_chrome(a["port"], a["profile_dir"], "https://www.linkedin.com/login")
        out.append(f"{name}: Chrome open on port {a['port']} ({a['profile_dir']}). Sign in as {a.get('expect_name', name)}, then leave the window open.")
    return out


def check() -> dict:
    """Is each Chrome window up and signed in as the right person?"""
    from playwright.sync_api import sync_playwright
    from .li import Account, port_up
    cfg = setup()
    out = {}
    with sync_playwright() as pw:
        for name, a in cfg["accounts"].items():
            if not port_up(a["port"]):
                out[name] = "Chrome window isn't open (kestrel linkedin login)"
                continue
            acc = Account(pw, name, a)
            try:
                ok = acc.check_identity()
                who = (acc.me or {}).get("name") or "nobody"
                out[name] = f"signed in as {who}" + ("" if ok else f" (expected {a.get('expect_name', name)})")
            except Exception as e:
                out[name] = f"couldn't read LinkedIn: {str(e)[:160]}"
            finally:
                acc.close()
    return out


def _python() -> str:
    return sys.executable


def plist() -> str:
    repo = Path(__file__).resolve().parents[2]
    log = Path("~/Library/Logs/kestrel-linkedin.log").expanduser()
    path = f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array><string>{_python()}</string><string>-m</string><string>kestrel.linkedin</string><string>--config</string><string>{cfg_path()}</string></array>
  <key>WorkingDirectory</key><string>{repo}</string>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>{path}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>60</integer>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
"""


def _launchctl(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def running() -> bool:
    return _launchctl("print", f"gui/{os.getuid()}/{LABEL}").returncode == 0


def start() -> str:
    cfg = setup()
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_text(plist())
    if running():
        _launchctl("kickstart", "-k", f"gui/{os.getuid()}/{LABEL}")
    else:
        r = _launchctl("bootstrap", f"gui/{os.getuid()}", str(PLIST))
        if r.returncode != 0:
            raise RuntimeError(f"launchctl bootstrap failed: {r.stderr.strip()}")
    return "started" + (" in DRY RUN (nothing gets sent)" if cfg.get("dry_run", True) else " LIVE: it sends on LinkedIn")


def stop() -> str:
    if not running():
        return "it wasn't running"
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
    return "stopped"


def status() -> dict:
    cfg = setup()
    st = {}
    f = HOME / "status.json"
    if f.exists():
        st = json.loads(f.read_text())
    now = HOME / "now.json"
    return {"running": running(), "dry_run": cfg.get("dry_run", True), "accounts": list(cfg["accounts"]),
            "targets": len(json.loads((HOME / "targets.json").read_text())) if (HOME / "targets.json").exists() else 0,
            "last_cycle": st.get("at"), "per_account": st.get("accounts", {}), "claude": st.get("claude"),
            "calendly": st.get("calendly"), "doing": json.loads(now.read_text()).get("text") if now.exists() else "",
            "other_agent_last_seen": other_agent(), "quiet_hours": baton.QUIET_HOURS}


def events(hours: float = 24, dry: bool | None = None) -> list[dict]:
    if dry is None:
        dry = setup().get("dry_run", True)
    p = HOME / db_name(dry)
    if not p.exists():
        return []
    from .store import Store
    return Store(str(p)).events_since(time.time() - hours * 3600)


def _store(dry: bool):
    from .store import Store
    p = HOME / db_name(dry)
    return Store(str(p)) if p.exists() else None


def other_agent() -> dict:
    """Per account: when another agent last sent a templated message on it (seen in either dry or live checks)."""
    stores = [x for x in (_store(True), _store(False)) if x]
    accts = list(setup()["accounts"])
    return {a: baton.last_seen(stores, a) for a in accts}


def compare(hours: float = 48) -> dict:
    """What Kestrel's dry run would have sent vs what the other agent actually sent, on the same people."""
    s = _store(True)
    r = baton.compare(s.events_since(time.time() - hours * 3600) if s else [])
    r["hours"] = hours
    return r


def go_live() -> str:
    """Turn dry run off. Refused while another agent has sent on any account within the quiet window,
    or before a dry run has checked every account signed in."""
    cfg = setup()
    if not cfg.get("dry_run", True):
        live = _store(False)
        if live and all(baton.last_seen([live], a) <= (live.get("live_since") or 0) for a in cfg["accounts"]):
            return "already live"
    now = time.time()
    busy = {a: t for a, t in other_agent().items() if now - t < baton.QUIET_HOURS * 3600}
    if busy:
        raise RuntimeError("Not live: another agent is still sending. " + "; ".join(
            f"{a}: last templated message from it {(now - t) / 3600:.0f}h ago" for a, t in busy.items())
            + f". Stop Lakshya's agent and his cloud tasks; Kestrel can go live {baton.QUIET_HOURS}h after the last one.")
    st = status()
    bad = [a for a in cfg["accounts"] if not (st["per_account"].get(a) or {}).get("login")]
    if not st["last_cycle"] or bad:
        raise RuntimeError("Not live: run the dry run first with every account signed in"
                           + (f" ({', '.join(bad)} not signed in)" if bad else "") + ".")
    from .store import Store
    HOME.mkdir(parents=True, exist_ok=True)
    Store(str(HOME / db_name(False))).set("live_since", now)
    cfg["dry_run"] = False
    save(cfg)
    if running():
        start()
    return "LIVE: Kestrel now sends on " + ", ".join(cfg["accounts"]) + ("" if running() else " once started")


def go_dry() -> str:
    cfg = setup()
    cfg["dry_run"] = True
    save(cfg)
    if running():
        start()
    return "dry run: nothing gets sent"


def flags(hours: float = 72) -> list[dict]:
    """Replies that need a person (flagged by the agent, or a yes waiting), newest first."""
    keep = ("flag", "won", "send_failed", "blocked", "held", "other_agent")
    evs = [e for e in events(hours) if e["kind"] in keep or (e["kind"] == "reply" and (e.get("triage") or {}).get("needs_lakshya"))]
    return list(reversed(evs))


def do_not_contact(name: str, remove: bool = False) -> list[str]:
    cfg = setup()
    xs = [x for x in cfg.get("do_not_contact", []) if x.strip().lower() != name.strip().lower()]
    if not remove:
        xs.append(name.strip())
    cfg["do_not_contact"] = xs
    save(cfg)
    if running():
        start()
    return xs


def wins() -> list[dict]:
    p = HOME / db_name(False)
    if not p.exists():
        return []
    from .store import Store
    return Store(str(p)).get("wins") or []


def lists() -> dict:
    """Demo lists: people waiting for one, lists ready for a look (review/), approved (go out on the next check), sent."""
    base = HOME / "demolists"
    files = lambda d: sorted(({"file": f.name, "path": str(f), "at": f.stat().st_mtime,
                               "verdict": (f.with_name(f.stem.removesuffix(" Demo List") + " verdict.md").read_text()[:400]
                                           if f.with_name(f.stem.removesuffix(" Demo List") + " verdict.md").exists() else "")}
                              for f in (base / d).glob("*.xlsx")), key=lambda x: -x["at"]) if (base / d).exists() else []
    cfg = setup()
    st = _store(cfg.get("dry_run", True))
    return {"waiting": [{k: w.get(k) for k in ("name", "brand", "acct", "at")} for w in (st.get("waiting_lists") or [])] if st else [],
            "building": files("inbox"), "review": files("review"), "approved": files("approved"), "sent": files("sent")[:20],
            "source": cfg.get("list_source", "skill"), "send": bool(cfg.get("lists_send", False))}


def approve_list(file: str, for_name: str = "") -> str:
    """Move a finished list from review/ to approved/: it goes out on LinkedIn on the next check (live only)."""
    base = HOME / "demolists"
    src = base / "review" / Path(file).name
    if not src.exists():
        raise ValueError(f"no list called {Path(file).name} waiting for a look")
    dest = base / "approved" / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if for_name:
        dest.with_suffix(".txt").write_text(for_name.strip() + "\n")
    else:  # who asked, when exactly one person waiting matches the brand
        brand = src.stem.removesuffix(" Demo List").replace(" ", "").lower()
        st = _store(setup().get("dry_run", True))
        hits = [w for w in (st.get("waiting_lists") or [] if st else []) if w.get("brand") and w["brand"].replace(" ", "").lower() == brand]
        if len(hits) == 1:
            dest.with_suffix(".txt").write_text(hits[0]["name"] + "\n")
    src.rename(dest)
    cfg = setup()
    if not cfg.get("lists_send", False):
        return f"{src.name} approved. Kestrel doesn't send lists (lists_send is off): send it to them yourself."
    return f"{src.name} approved" + (" and goes out on the next check" if not cfg.get("dry_run", True) else " (dry run: it goes out once Kestrel is live)")


def make_list(name: str, account: str = "") -> str:
    """Build a demo list for someone in a LinkedIn conversation (the agent finds the thread and queues it)."""
    cfg = setup()
    acct = account or next(iter(cfg["accounts"]))
    if acct not in cfg["accounts"]:
        raise ValueError(f"no LinkedIn account called {acct}: {', '.join(cfg['accounts'])}")
    f = HOME / "control.json"
    cmd = json.loads(f.read_text()) if f.exists() else {}
    cmd.setdefault("add_lists", []).append({"name": name.strip(), "acct": acct})
    f.write_text(json.dumps(cmd, ensure_ascii=False))
    return f"queued: {name} on {acct}'s account" + ("" if running() else " (start the LinkedIn agent to build it)")


def win_done(urn: str) -> list[dict]:
    """Aman has dealt with this yes (client and documents made in Kestrel): take it off the queue."""
    st = _store(False)
    if not st:
        return []
    left = [w for w in st.get("wins") or [] if w["urn"] != urn]
    st.set("wins", left)
    return left


def overview(hours: float = 72) -> dict:
    """Everything the dashboard and chat need in one go."""
    s = status()
    c = compare(48)
    ev = events(hours)
    return {**s, "wins": wins(), "flags": flags(hours)[:30], "lists": lists(),
            "compare": {k: len(c[k]) for k in ("both", "his_only", "ours_only")},
            "sent": {k: sum(1 for e in ev if e["kind"] == k or e["kind"] == "dry_" + k or (k == "followups" and e["kind"].removeprefix("dry_").startswith("FU")))
                     for k in ("reply", "callbook", "opener", "followups", "list")},
            "recent": [{k: e.get(k) for k in ("at", "account", "kind", "name", "text", "sent", "reason")} for e in reversed(ev[-40:])]}


def main(args) -> None:
    a = args.action
    if a == "setup":
        setup()
        print(f"Config: {cfg_path()} (dry run is on until you set \"dry_run\": false)")
    elif a == "import":
        if not args.arg:
            raise SystemExit("say which folder: kestrel linkedin import ~/Downloads/from-lakshya")
        for line in import_from(args.arg):
            print(line)
    elif a == "login":
        for line in login(args.arg.split(",") if args.arg else None):
            print(line)
    elif a == "check":
        for k, v in check().items():
            print(f"{k}: {v}")
    elif a == "test":
        cfg = setup()
        print("One pass over the inboxes, " + ("dry run: nothing gets sent." if cfg.get("dry_run", True) else "LIVE: real messages may go out."))
        r = subprocess.run([_python(), "-m", "kestrel.linkedin", "--once", "--config", str(cfg_path())])
        raise SystemExit(r.returncode)
    elif a in ("start", "restart"):
        print(start())
    elif a == "stop":
        print(stop())
    elif a == "status":
        s = status()
        print(f"{'running' if s['running'] else 'stopped'}, {'DRY RUN' if s['dry_run'] else 'LIVE'}; "
              f"accounts {', '.join(s['accounts'])}; {s['targets']} targets; last check {s['last_cycle'] or 'never'}")
        for k, v in s["per_account"].items():
            paused = v.get("paused_until") or 0
            print(f"  {k}: login {'ok' if v.get('login') else v.get('login')}, {v.get('fu_queue', 0)} follow-ups queued"
                  + (f", paused until {time.strftime('%d %b %H:%M', time.localtime(paused))}" if paused > time.time() else ""))
        if s["doing"]:
            print(f"  now: {s['doing']}")
    elif a == "logs":
        f = HOME / "logs" / "agent.log"
        print("\n".join(f.read_text().splitlines()[-int(args.arg or 60):]) if f.exists() else "no log yet")
    elif a == "events":
        for e in events(float(args.arg or 24)):
            print(f"{time.strftime('%d %b %H:%M', time.localtime(e['at']))}  {e['account']:8} {e['kind']:14} {e['name'][:28]:28} {e['text'][:90]!r}")
    elif a == "wins":
        ws = wins()
        for w in ws:
            print(f"{time.strftime('%d %b', time.localtime(w['at']))}  {w['name']} ({w.get('brand') or '?'}) via {w['account']}"
                  f"  email: {w.get('email') or 'none yet'}")
        if not ws:
            print("no wins waiting")
    elif a == "compare":
        r = compare(float(args.arg or 48))
        print(f"Last {r['hours']:.0f}h: {len(r['both'])} the same, {len(r['his_only'])} only his agent sent, "
              f"{len(r['ours_only'])} only Kestrel would have sent")
        for k, label in (("his_only", "only his"), ("ours_only", "only Kestrel")):
            for x in r[k]:
                print(f"  {label:12} {x['account']:8} {x['kind']:9} {x['name']}")
    elif a == "live":
        try:
            print(go_live())
        except RuntimeError as e:
            raise SystemExit(str(e))
    elif a == "dry":
        print(go_dry())
    elif a == "calendly":
        import getpass
        from .services import save_calendly_token
        try:
            who = save_calendly_token(getpass.getpass("Calendly personal access token (hidden): ").strip())
        except Exception as e:
            raise SystemExit(f"Not saved: {e}")
        print(f"Saved in the Keychain (kestrel-calendly). Reading {who}'s calendar.")
