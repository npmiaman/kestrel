"""Build a Reddit demo list for a prospect, the way Lakshya's demo-list process does it.

plan (Claude reads their site, writes searches) -> Reddit search through Chrome -> Claude judges, drops,
ranks and writes the rows -> styled xlsx in his exact format.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import brain

PROMPTS = Path(__file__).resolve().parent / "prompts"


def _fill(name: str, **kw) -> str:
    s = (PROMPTS / name).read_text()
    for k, v in kw.items():
        s = s.replace("{{" + k + "}}", str(v))
    return s


def plan(cmd: str, brand: str, website: str, name: str, headline: str, thread: str) -> dict:
    out = brain.run(_fill("list_plan.md", BRAND=brand or "(work it out from the thread and headline)", WEBSITE=website,
                          NAME=name, HEADLINE=headline, THREAD=thread[-4000:]),
                    cmd, tools="WebFetch,WebSearch", timeout=600)
    return brain._json(out)


class RedditAPI:
    """Reddit's official Data API, app-only OAuth (client id + secret from reddit.com/prefs/apps)."""

    def __init__(self, cid: str, secret: str, ua: str):
        self.cid, self.secret, self.ua, self.tok, self.exp = cid, secret, ua, "", 0

    def _token(self):
        import base64
        import urllib.parse
        import urllib.request
        if self.tok and time.time() < self.exp - 60:
            return self.tok
        req = urllib.request.Request("https://www.reddit.com/api/v1/access_token", data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
                                     headers={"Authorization": "Basic " + base64.b64encode(f"{self.cid}:{self.secret}".encode()).decode(), "User-Agent": self.ua})
        j = json.loads(urllib.request.urlopen(req, timeout=30).read())
        self.tok, self.exp = j["access_token"], time.time() + int(j.get("expires_in", 3600))
        return self.tok

    def search(self, q: str, t: str = "year", limit: int = 25, sub: str = "") -> list:
        import urllib.parse
        import urllib.request
        path = f"/r/{sub}/search" if sub else "/search"
        qs = urllib.parse.urlencode({"q": q, "sort": "relevance", "t": t, "limit": limit, "type": "link", "restrict_sr": 1 if sub else 0, "raw_json": 1})
        req = urllib.request.Request(f"https://oauth.reddit.com{path}?{qs}", headers={"Authorization": f"bearer {self._token()}", "User-Agent": self.ua})
        j = json.loads(urllib.request.urlopen(req, timeout=30).read())
        out = []
        for c in j.get("data", {}).get("children", []):
            d = c["data"]
            if d.get("over_18") or d.get("author") in ("[deleted]", "AutoModerator"):
                continue
            out.append({"id": d["id"], "sub": d["subreddit"], "title": d["title"], "user": d["author"], "url": "https://www.reddit.com" + d["permalink"],
                        "created": d["created_utc"], "comments": d["num_comments"], "text": (d.get("selftext") or "")[:700]})
        return out


def gather(api, queries: list, max_age_days: int = 120) -> list:
    seen, posts, errors = set(), [], []
    cutoff = time.time() - max_age_days * 86400
    if hasattr(api, "search_many"):
        for p in api.search_many(queries[:14]):
            if p.get("id") and p["id"] not in seen and p.get("created", 0) >= cutoff:
                seen.add(p["id"])
                posts.append(p)
        return posts
    for q in queries[:14]:
        try:
            found = api.search(q.get("q", ""), "year", 25, (q.get("sub", "") or "").replace("r/", ""))
        except Exception as e:
            errors.append(str(e)[:120])
            found = []
        for p in found:
            if p["id"] in seen or p["created"] < cutoff:
                continue
            seen.add(p["id"])
            posts.append(p)
        time.sleep(1.2)
    if not posts and errors:
        raise RuntimeError("Reddit API: " + errors[0])
    return posts


def rows(cmd: str, brand: str, facts: dict, posts: list, seen_users: list) -> dict:
    lines = "\n".join(json.dumps({k: p[k] for k in ("id", "sub", "title", "user", "comments", "text")}, ensure_ascii=False) for p in posts[:90])
    process = (PROMPTS / "demolists_process.md").read_text()
    out = brain.run(_fill("list_rows.md", BRAND=brand, FACTS=json.dumps(facts, ensure_ascii=False), POSTS=lines,
                          SEEN=", ".join(seen_users[-400:]) or "none", PROCESS=process), cmd, timeout=900)
    return brain._json(out)


def build_xlsx(brand: str, picked: list, posts_by_id: dict, out_dir: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]\*\?/\\:]", "", brand)[:31] or "List"
    head = ["#", "Segment", "Reddit user", "Link", "Posted", "Why reach out", "Step 1: Comment on their post", "Step 2: DM to start a conversation"]
    widths = [5, 20, 22, 36, 9, 62, 50, 50]
    side = Side(style="thin", color="D9D9D9")
    border = Border(left=side, right=side, top=side, bottom=side)
    f = Font(name="Arial", size=10, color="000000")
    ws.append(head)
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    for c in ws[1]:
        c.font = Font(name="Arial", size=10, bold=True, color="000000")
        c.fill = PatternFill("solid", fgColor="F3F3F3")
        c.border = border
        c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if c.column == 1 else None)
    ws.row_dimensions[1].height = 30
    n = 0
    for r in picked:
        p = posts_by_id.get(r.get("id"))
        if not p:
            continue
        n += 1
        posted = datetime.fromtimestamp(p["created"], timezone.utc).strftime("%b %-d")
        why = f"{r.get('situation', '').strip()}\n\n{r.get('why', '').strip()}"
        vals = [n, r.get("segment", ""), "u/" + p["user"], p["url"], posted, why, r.get("comment", ""), r.get("dm", "")]
        ws.append(vals)
        row = ws.max_row
        lines = 1
        for i, v in enumerate(vals):
            c = ws.cell(row=row, column=i + 1)
            c.font = f
            c.border = border
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if i == 0 else None)
            est = sum(max(1, -(-len(part) // max(1, int(widths[i] * 1.3)))) for part in str(v).split("\n"))
            lines = max(lines, est)
        link = ws.cell(row=row, column=4)
        link.hyperlink = p["url"]
        link.font = Font(name="Arial", size=10, color="1155CC", underline="single")
        ws.row_dimensions[row].height = lines * 12.75 + 6
    ws.freeze_panes = "A2"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{re.sub(r'[/:]', '', brand)} Demo List.xlsx"
    wb.save(path)
    return path


def make(api, cmd: str, brand: str, website: str, name: str, headline: str, thread: str, out_dir: Path, seen_users: list) -> dict:
    """Returns {path, brand, count, verdict, users} or {error}."""
    pl = plan(cmd, brand, website, name, headline, thread)
    if not pl.get("queries"):
        return {"error": "couldn't plan searches (site unreadable?)"}
    brand = pl.get("brand") or brand or ""
    posts = gather(api, pl["queries"])
    if len(posts) < 5:
        return {"error": f"only {len(posts)} Reddit posts found"}
    res = rows(cmd, brand or "you", {k: pl.get(k) for k in ("sells", "audience", "ships", "notes", "icp", "website")}, posts, seen_users)
    picked = res.get("rows") or []
    by_id = {p["id"]: p for p in posts}
    picked = [r for r in picked if r.get("id") in by_id]
    if len(picked) < 5:
        return {"error": f"only {len(picked)} good fits out of {len(posts)} posts", "verdict": res.get("verdict", "")}
    path = build_xlsx(brand or name, picked[:15], by_id, out_dir)
    return {"path": str(path), "brand": brand, "count": min(15, len(picked)), "verdict": res.get("verdict", ""),
            "users": [by_id[r["id"]]["user"] for r in picked[:15]]}
