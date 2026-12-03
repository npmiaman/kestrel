"""Reddit reads for lead lists: search, a thread with its comments, subreddit search, a subreddit's about.

A Python port of the read paths of Pigeon's reader (apps/reader/src/reddit.ts), returning the same shapes, so the
skill's scripts (corpus, scan, get, commenters, build) work unchanged. Two ways to Reddit, reads only:

- "api": Reddit's API with an app-only token (a registered app's id and secret, Keychain "kestrel-reddit"),
  signed in as nobody, so it cannot post. 1,000 reads per 10 minutes; paced to one a second.
- "vm": Pigeon's reader on the VM (what the skill has always used), over ssh. Used when no app is saved.
"""
from __future__ import annotations

import base64
import json
import os
import shlex
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

KEYCHAIN = "kestrel-reddit"
SETTINGS = os.path.expanduser("~/.kestrel-app/leads.json")  # local only: {"vm": "user@host"}; never in the repo
CONTAINER = os.environ.get("KESTREL_READER_CONTAINER", "pigeon-backend-reader-1")
UA = os.environ.get("KESTREL_REDDIT_USER_AGENT", "macos:kestrel-leads:1.0")
API = "https://oauth.reddit.com"
GAP = 1.0  # seconds between API reads


# ---------------------------------------------------------------- the shapes (reddit.ts postFrom / commentFrom)
def iso(utc) -> str:
    return datetime.fromtimestamp(utc, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z") if isinstance(utc, (int, float)) else ""


def post_from(d: dict) -> dict:
    return {"id": str(d.get("id", "")), "subreddit": str(d.get("subreddit", "")), "title": str(d.get("title", "")),
            "url": f"https://www.reddit.com{d.get('permalink', '')}", "author": str(d.get("author") or "[deleted]"),
            "created": iso(d.get("created_utc")), "score": int(d.get("score") or 0),
            "upvote_ratio": d.get("upvote_ratio") if isinstance(d.get("upvote_ratio"), (int, float)) else None,
            "num_comments": int(d.get("num_comments") or 0), "flair": d.get("link_flair_text"),
            "is_crosspost": bool(d.get("crosspost_parent") or d.get("crosspost_parent_list")),
            "body": str(d.get("selftext") or ""), "link": None if d.get("is_self") else (d.get("url_overridden_by_dest") or d.get("url")),
            "locked": bool(d.get("locked") or d.get("archived"))}


def thread_from(j: list) -> dict:
    post = post_from(((j[0].get("data") or {}).get("children") or [{}])[0].get("data") or {}) if j else post_from({})
    comments, not_loaded = [], 0

    def walk(children, depth):
        nonlocal not_loaded
        for c in children or []:
            if c.get("kind") == "more":
                not_loaded += int((c.get("data") or {}).get("count") or 0)
                continue
            if c.get("kind") != "t1":
                continue
            d = c["data"]
            comments.append({"id": str(d.get("id")), "parent": str(d.get("parent_id") or ""), "author": str(d.get("author") or "[deleted]"),
                             "body": str(d.get("body") or ""), "score": int(d.get("score") or 0), "created": iso(d.get("created_utc")),
                             "depth": depth, "isOp": d.get("author") == post["author"] and post["author"] != "[deleted]"})
            if isinstance(d.get("replies"), dict):
                walk((d["replies"].get("data") or {}).get("children"), depth + 1)
    walk(((j[1].get("data") or {}).get("children") if len(j) > 1 else []), 0)
    return {"post": post, "comments": comments, "notLoaded": not_loaded}


# ---------------------------------------------------------------- Reddit's API, app-only
def _keychain(account: str) -> str:
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", account, "-w"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def app() -> tuple[str, str]:
    return (os.environ.get("KESTREL_REDDIT_CLIENT_ID") or _keychain("client_id"),
            os.environ.get("KESTREL_REDDIT_CLIENT_SECRET") or _keychain("client_secret"))


def source() -> str:
    forced = os.environ.get("KESTREL_READER", "")
    if forced in ("api", "vm"):
        return forced
    return "api" if all(app()) else "vm"


class Api:
    def __init__(self, cid: str, secret: str):
        self.cid, self.secret, self.token, self.until, self.last = cid, secret, "", 0.0, 0.0

    def _token(self) -> str:
        if self.token and time.time() < self.until - 60:
            return self.token
        req = urllib.request.Request("https://www.reddit.com/api/v1/access_token", data=b"grant_type=client_credentials",
                                     headers={"Authorization": "Basic " + base64.b64encode(f"{self.cid}:{self.secret}".encode()).decode(), "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read())
        if not j.get("access_token"):
            raise RuntimeError(f"Reddit refused the app's id and secret: {j}")
        self.token, self.until = j["access_token"], time.time() + float(j.get("expires_in", 3600))
        return self.token

    def get(self, path: str, **q):
        q = {k: v for k, v in q.items() if v is not None}
        url = API + path + ("?" + urllib.parse.urlencode(q) if q else "")
        for attempt in range(4):
            wait = self.last + GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token()}", "User-Agent": UA})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    left, reset = r.headers.get("x-ratelimit-remaining"), r.headers.get("x-ratelimit-reset")
                    body = json.loads(r.read())
                if left is not None and float(left) < 5 and reset:
                    time.sleep(float(reset) + 1)
                return body
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3:
                    time.sleep(float(e.headers.get("x-ratelimit-reset") or 60) + 1)
                    continue
                if e.code == 401 and attempt < 3:
                    self.token = ""
                    continue
                raise


_api: Api | None = None


def _get(path: str, **q):
    global _api
    if _api is None:
        _api = Api(*app())
    return _api.get(path, **q)


def _sub(s: str) -> str:
    return s.strip().removeprefix("r/").removeprefix("/r/").strip("/")


# ---------------------------------------------------------------- the Pigeon VM reader (what the skill used)
def vm_host() -> str:
    """The reader VM's ssh address: env KESTREL_READER_VM, else ~/.kestrel-app/leads.json. Kept off the repo."""
    host = os.environ.get("KESTREL_READER_VM", "")
    if not host:
        try:
            host = json.loads(open(SETTINGS).read()).get("vm", "")
        except (OSError, ValueError):
            host = ""
    if not host:
        raise RuntimeError(f"no Reddit app saved (kestrel leads app) and no reader VM set in {SETTINGS}")
    return host


def _vm(*args: str, timeout: int = 600):
    host = vm_host()
    cmd = "docker exec {} npx tsx src/cli.ts {}".format(CONTAINER, " ".join(shlex.quote(a) for a in args))
    r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=10", "-o", "BatchMode=yes", host, cmd],
                       capture_output=True, text=True, timeout=timeout)
    line = next((x for x in r.stdout.splitlines() if x.startswith('{"data"')), None)
    if line is None:
        raise RuntimeError(f"the reader on {host} gave nothing: {(r.stderr or r.stdout)[-300:]}")
    return json.loads(line)["data"]


# ---------------------------------------------------------------- reads
def search(q: str, sub: str | None = None, t: str = "month", limit: int = 100, sort: str = "new") -> list[dict]:
    if source() == "vm":
        args = ["reddit.search", "--q", q, "--sort", sort, "--t", t, "--limit", str(limit)] + (["--sub", sub] if sub else [])
        d = _vm(*args)
        return (d.get("posts") if isinstance(d, dict) else d) or []
    base = f"/r/{_sub(sub)}/search" if sub else "/search"
    posts, after = [], None
    while len(posts) < limit:
        j = _get(base, q=q, restrict_sr=1 if sub else None, sort=sort, t=t, limit=100, raw_json=1, after=after)
        kids = (j.get("data") or {}).get("children") or []
        posts += [post_from(c["data"]) for c in kids if c.get("kind") == "t3"]
        after = (j.get("data") or {}).get("after")
        if not after or not kids:
            break
    return posts[:limit]


def thread(tid: str, limit: int = 500) -> dict | None:
    tid = tid.strip().removeprefix("t3_")
    if source() == "vm":
        return _vm("reddit.thread", "--thread", tid, "--limit", str(limit))
    return thread_from(_get(f"/comments/{tid}", limit=limit, raw_json=1))


def subs(q: str, limit: int = 25) -> list[dict]:
    if source() == "vm":
        return _vm("reddit.subs", "--q", q) or []
    j = _get("/subreddits/search", q=q, limit=limit, raw_json=1)
    return [{"name": c["data"].get("display_name"), "subscribers": c["data"].get("subscribers"), "title": c["data"].get("title"),
             "description": (c["data"].get("public_description") or "")[:300], "url": f"https://www.reddit.com/r/{c['data'].get('display_name')}/"}
            for c in (j.get("data") or {}).get("children") or [] if c.get("kind") == "t5"]


def about(sub: str) -> dict:
    if source() == "vm":
        return _vm("reddit.about", "--sub", sub)
    d = (_get(f"/r/{_sub(sub)}/about", raw_json=1) or {}).get("data") or {}
    return {"name": d.get("display_name"), "subscribers": d.get("subscribers"), "active": d.get("active_user_count"),
            "title": d.get("title"), "description": (d.get("public_description") or "")[:500], "over18": d.get("over18"),
            "created": iso(d.get("created_utc"))}


def save_app(cid: str, secret: str) -> str:
    """Check a Reddit app's id and secret by taking a token, then keep both in the Keychain."""
    Api(cid, secret)._token()
    for account, value in (("client_id", cid), ("client_secret", secret)):
        subprocess.run(["security", "add-generic-password", "-U", "-s", KEYCHAIN, "-a", account, "-w", value], check=True, capture_output=True, timeout=10)
    return "saved"


def check() -> dict:
    """Which way to Reddit is in use, and whether it answers."""
    s = source()
    try:
        n = len(search("reddit", sub="AskReddit", t="day", limit=5))
        return {"source": s, "ok": True, "note": f"read {n} posts from r/AskReddit"}
    except Exception as e:
        return {"source": s, "ok": False, "note": str(e)[:300]}
