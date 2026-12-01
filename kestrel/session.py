"""The interactive part of `kestrel run`: keeps the browser open, serves the control channel, and lets tools
(Kestrel) attach to the live session."""
from __future__ import annotations

import hashlib
import threading
import time
from pathlib import Path
from typing import Callable

from .control import SessionControl
from .agent.attach import KestrelHost


def interactive(context, pid: int, info: dict, *, home: Path, log: Callable[[str], None] = print,
                tick: float = 0.4, host_factory=KestrelHost, client=None,
                should_stop: Callable[[], bool] = lambda: False) -> None:
    """Open the profile's start page, then block until the browser closes. While it is open, the control channel
    is up, and an attached Kestrel agent (if asked for) runs here, on the thread that owns the browser."""
    from playwright.sync_api import TimeoutError as PWTimeout

    closed = threading.Event()
    context.on("close", lambda *_: closed.set())
    page = context.pages[0] if context.pages else context.new_page()
    if info.get("start_url"):
        page.goto(info["start_url"])

    central = None
    if client is not None and info.get("team_id"):  # the team's shared memory: who was DMed, where we commented
        from .agent.central import CentralBrain
        central = CentralBrain(client, info["team_id"], pid)
    host = host_factory(pid, home, central)
    live = None
    if central is not None:  # live activity: this session tells the team what it's doing, and every Reddit tab shows the team's
        from .agent.live import LiveFeed
        live = LiveFeed(central)
        host.live = live
    px = info.get("proxy") or {}  # whether this browser is on a proxy, and its label: never the address or the credentials
    # proxy_id says "same proxy as that profile?" without the address or credentials (a hash of server+username: a gateway that hands each
    # account its own sticky username is different identities on one host)
    pid_hash = hashlib.sha256(f"{px.get('server', '')}|{px.get('username', '')}".encode()).hexdigest()[:8] if px else ""
    host.network = {"proxied": bool(px), "proxy_name": px.get("name") or "", "proxy_id": pid_hash}
    host.should_stop = should_stop
    ctl = SessionControl(pid, home)
    host.mount(ctl)
    ctl.start()
    log(f"control channel up for profile {pid}: `kestrel agent attach {pid}` connects the agent")
    try:
        while not closed.is_set():
            if should_stop():
                log("stop requested: closing and syncing")
                break
            try:
                context.wait_for_event("close", timeout=tick * 1000)  # also pumps Playwright's events
            except PWTimeout:
                pass
            except Exception:
                break  # the browser is gone
            if closed.is_set():
                break
            host.pump(context)
            if live is not None:
                live.push(context)
    finally:
        host.shutdown()  # stop any running agent and persist Kestrel state before the profile is packed and uploaded
        if live is not None:
            live.close()
        ctl.close()
