"""Calendly (read only) and phone + Mac notifications. Nothing in the LinkedIn agent sends email."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone


# ---------------------------------------------------------------- Calendly (never books, cancels or reschedules)
class Calendly:
    def __init__(self, token: str, user_uri: str):
        self.token, self.user = token, user_uri

    def _get(self, path: str, **q) -> dict:
        url = path if path.startswith("http") else "https://api.calendly.com" + path
        if q:
            url += "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    def events(self, min_start: datetime, status: str | None = "active") -> list:
        q = dict(user=self.user, min_start_time=min_start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                 sort="start_time:asc", count=100)
        if status:
            q["status"] = status
        return self._get("/scheduled_events", **q).get("collection", [])

    def invitees(self, event_uri: str) -> list:
        return self._get(event_uri + "/invitees", count=10).get("collection", [])


def upcoming_calls(cal: Calendly, days_back: int = 3) -> list:
    out = []
    for e in cal.events(datetime.now(timezone.utc) - timedelta(days=days_back)):
        for i in cal.invitees(e["uri"]):
            if i.get("status") == "canceled":
                continue
            out.append({"uuid": e["uri"].rsplit("/", 1)[-1], "start": e["start_time"], "created": e.get("created_at", ""),
                        "name": i.get("name", ""), "email": i.get("email", ""), "tz": i.get("timezone") or "Asia/Kolkata",
                        "note": " ".join(qa.get("answer", "") for qa in i.get("questions_and_answers") or [])})
    return out


# ---------------------------------------------------------------- Calendly token: config, else the macOS Keychain
KEYCHAIN = "kestrel-calendly"


def calendly_token() -> str:
    if os.environ.get("KESTREL_CALENDLY_TOKEN"):
        return os.environ["KESTREL_CALENDLY_TOKEN"]
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", "token", "-w"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def save_calendly_token(token: str) -> str:
    """Checks the token with Calendly, stores it in the Keychain, returns whose calendar it is."""
    me = Calendly(token, "")._get("/users/me")["resource"]
    subprocess.run(["security", "add-generic-password", "-U", "-s", KEYCHAIN, "-a", "token", "-w", token],
                   check=True, capture_output=True, timeout=10)
    return me.get("name") or me.get("email") or me["uri"]


def calendly_from(cfg: dict):
    c = cfg.get("calendly") or {}
    token = c.get("token") or calendly_token()
    if not token:
        return None
    user = c.get("user_uri")
    if not user:
        try:
            user = Calendly(token, "")._get("/users/me")["resource"]["uri"]
        except Exception:
            return None
    return Calendly(token, user)


# ---------------------------------------------------------------- notifications
def notify(cfg: dict, title: str, text: str, urgent: bool = False) -> None:
    try:
        subprocess.run(["osascript", "-e", f'display notification {json.dumps(text[:220])} with title {json.dumps("Kestrel: " + title)}'],
                       timeout=5, capture_output=True)
    except Exception:
        pass
    topic = cfg.get("ntfy_topic")
    if topic:
        try:
            req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=text.encode()[:3500],
                                         headers={"Title": ("Kestrel: " + title).encode("ascii", "ignore").decode(),
                                                  "Priority": "high" if urgent else "default"})
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass
