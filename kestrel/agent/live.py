"""Live activity for a running session: what this session is doing right now, told to the team, and what every session is doing
and has just done, shown on every Reddit tab in this browser.

The network calls run on a background thread: the session thread owns the browser and must never wait on the server. The session
thread only calls `set()` (cheap) and `push()` (hands the latest picture to the open Reddit tabs)."""
from __future__ import annotations

import re
import threading
import time

from .central import CentralBrain

PRESENCE_GAP = 1.5  # at most this often a new "doing" goes to the server
HEARTBEAT = 30.0  # while working, say so again this often (the server forgets a session after 90s of silence)
FETCH_EVERY = 4.0  # how often the team's activity is read
PUSH_EVERY = 2.0  # how often the open Reddit tabs get the latest picture
KEEP = 150  # events shown on the page


def plain(html: str) -> str:
    """The status bar's text without its markup: '<b>r/saas</b>' -> 'r/saas'."""
    return " ".join(re.sub(r"<[^>]+>", "", html or "").replace("&amp;", "&").split())


class LiveFeed:
    def __init__(self, brain: CentralBrain, start: bool = True):
        self.brain = brain
        self.pid = brain.pid
        self.doing, self.url = "", ""
        self._sent: tuple[str, str] = ("", "")
        self._sent_at = 0.0
        self.working: list[dict] = []
        self.events: dict[int, dict] = {}
        self._after = 0.0
        self._pushed_at = 0.0
        self._version, self._pushed_version = 0, -1
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"kestrel-live-{self.pid}", daemon=True)
        if start:
            self._thread.start()

    # ---- session thread -----------------------------------------------------------------------
    def set(self, doing: str, url: str = "") -> None:
        """What this session is doing now ('' = nothing). Takes the status bar's HTML as it is."""
        text = plain(doing)[:300]
        with self._lock:
            if (text, url) == (self.doing, self.url):
                return
            self.doing, self.url = text, url[:500]
            self._version += 1
        self._wake.set()

    def snapshot(self) -> dict:
        with self._lock:
            events = sorted(self.events.values(), key=lambda e: e.get("updated") or 0, reverse=True)[:KEEP]
            return {"me": self.pid, "doing": self.doing, "working": list(self.working), "events": events, "at": time.time()}

    def push(self, context, force: bool = False) -> int:
        """Hand the latest picture to every open Reddit tab. Cheap to call often: it only sends when there's something new, or every
        PUSH_EVERY seconds so a freshly loaded tab fills in. Returns how many tabs got it."""
        now = time.monotonic()
        with self._lock:
            fresh = self._version != self._pushed_version
        if not force and not fresh and now - self._pushed_at < PUSH_EVERY:
            return 0
        data, n = self.snapshot(), 0
        for page in list(getattr(context, "pages", []) or []):
            try:
                if "reddit.com" not in (page.url or ""):
                    continue
                page.evaluate("d => window.postMessage({ __kestrelActivity: d }, location.origin)", data)
                n += 1
            except Exception:
                pass  # navigating or closed: the next push reaches it
        self._pushed_at = now
        with self._lock:
            self._pushed_version = self._version
        return n

    def close(self) -> None:
        self.set("")
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)
        self._report(force=True)  # make sure the team sees this session stop

    # ---- background thread --------------------------------------------------------------------
    def _report(self, force: bool = False) -> None:
        with self._lock:
            cur = (self.doing, self.url)
        now = time.monotonic()
        due = cur != self._sent and now - self._sent_at >= PRESENCE_GAP
        beat = bool(cur[0]) and now - self._sent_at >= HEARTBEAT
        if not (force or due or beat) or self.pid is None:
            return
        try:
            self.brain.c.kestrel_presence(self.brain.tid, self.pid, cur[0], cur[1])
            self._sent, self._sent_at = cur, now
        except Exception:
            pass  # the server is unreachable: the next round tries again

    def _fetch(self) -> None:
        try:
            r = self.brain.c.kestrel_activity(self.brain.tid, after=self._after)
        except Exception:
            return
        cutoff = time.time() - 86400
        with self._lock:
            changed = r["working"] != self.working or bool(r["events"])
            self.working = r["working"]
            for e in r["events"]:
                self.events[e["id"]] = e
            for k in [k for k, e in self.events.items() if (e.get("updated") or 0) < cutoff]:
                del self.events[k]
            if changed:
                self._version += 1
        self._after = max(self._after, r["now"] - 5)  # a little overlap: an event updated during the call isn't missed

    def _loop(self) -> None:
        next_fetch = 0.0
        while not self._stop.is_set():
            self._report()
            if time.monotonic() >= next_fetch:
                self._fetch()
                next_fetch = time.monotonic() + FETCH_EVERY
            self._wake.wait(timeout=0.5)
            self._wake.clear()
