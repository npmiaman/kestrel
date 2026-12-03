"""Pure decision logic, tested in tests/test_rules.py. No network here."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import templates as T

HOUR = 3600 * 1000
FU_GAP_MS = 44 * HOUR  # two days between steps on twice-daily scans (playbook)

DNC_NAMES: list = []  # real names live in config.json "do_not_contact", never in the repo
SLP_RE = re.compile(r"\bslp\b|speech[- ]?(language|therap)", re.I)
CONNECT_NOTE_RE = re.compile(r"connect|great to|nice to|thanks for", re.I)
STOP_RE = re.compile(r"not interested|no thanks|no thank you|don'?t (message|contact|text)|stop (messaging|sending)|unsubscribe|remove me|not for us|we'?re good|pass on this", re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def is_dnc(full_name: str, headline: str, extra_names: list | None = None) -> bool:
    n = norm(full_name)
    for d in DNC_NAMES + [norm(x) for x in (extra_names or [])]:
        if d and (n == d or n.startswith(d + " ") or (len(d.split()) == 1 and n.split(" ")[:1] == [d])):
            return True
    return bool(SLP_RE.search(headline or ""))


def live(msgs: list) -> list:
    """drop recalled (unsent) messages"""
    return [m for m in msgs if not m.get("recalled")]


def opener_index(msgs: list) -> int:
    for i, m in enumerate(msgs):
        if m["mine"]:
            return i
    return -1


def is_cold(msgs: list) -> bool:
    """We wrote first, or they only sent a short connection note before our first message."""
    fi = opener_index(msgs)
    if fi < 0:
        return False
    before = [m for m in msgs[:fi] if not m["mine"]]
    return all(CONNECT_NOTE_RE.search(m["text"]) and len(m["text"]) < 160 for m in before)


def they_replied_after_opener(msgs: list) -> bool:
    fi = opener_index(msgs)
    return fi >= 0 and any(not m["mine"] for m in msgs[fi + 1:])


def fu_step_due(msgs: list, now_ms: int, seq_start_ms: int) -> int | None:
    """Next no-reply step (1..5) if due now, else None."""
    msgs = live(msgs)
    fi = opener_index(msgs)
    if fi < 0 or not is_cold(msgs) or they_replied_after_opener(msgs):
        return None
    if msgs[fi]["at"] < seq_start_ms:
        return None
    n = sum(1 for m in msgs[fi + 1:] if m["mine"])
    if n >= 5:
        return None
    if now_ms - msgs[-1]["at"] < FU_GAP_MS:
        return None
    return n + 1


def waiting_on_us(msgs: list) -> list:
    """Their messages after our last message (what we haven't answered)."""
    msgs = live(msgs)
    out = []
    for m in reversed(msgs):
        if m["mine"]:
            break
        out.append(m)
    return list(reversed(out))


def ours_after(msgs: list, at_ms: int) -> list:
    return [m for m in live(msgs) if m["mine"] and m["at"] >= at_ms]


def _q(s: str) -> str:
    return (s or "").lower().replace("\u2019", "'").replace("\u2018", "'")


def sent_marker(msgs: list, marker, after_ms: int = 0) -> bool:
    ms = (marker,) if isinstance(marker, str) else tuple(marker)
    return any(_q(k) in _q(m["text"]) for m in ours_after(msgs, after_ms) for k in ms)


def last_ours_has(msgs: list, marker) -> bool:
    """True if our most recent message carries the marker (used to step through the qualifying questions)."""
    ours = [m for m in msgs if m.get("mine") and not m.get("recalled")]
    if not ours:
        return False
    ms = (marker,) if isinstance(marker, str) else tuple(marker)
    return any(_q(k) in _q(ours[-1]["text"]) for k in ms)


# --- cheap pre-filters (the Claude triage decides when it's available)
CALL_RE = re.compile(r"\b(call|calls|meet|meeting|zoom|g ?meet|google meet|hop on|jump on|get on|catch up|connect over|speak|talk)\b", re.I)
CALL_STRONG_RE = re.compile(
    r"(let'?s|can we|could we|shall we|happy to|open to|up for|down for|would love to|we can|set up|schedule|book|hop on|jump on|get on)\b[^.?!]{0,40}\b(call|meet|meeting|zoom|chat over|connect over|speak|talk)", re.I)
TIME_RE = re.compile(r"\b(\d{1,2}(:\d{2})?\s?(am|pm)|tomorrow|today|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun|this week|next week|evening|morning|afternoon)\b", re.I)
PLAIN_YES_RE = re.compile(r"^\s*(yes|yeah|yep|yup|sure|ok|okay|sounds good|go ahead|please share|please do|send (them|it) over|share (it|them)|would love (to see )?(them|that|it)?|why not|definitely|absolutely|of course)[\s!.,]*(please|thanks|thank you|sure)?[\s!.,🙂😊👍]*$", re.I)


# prices are decided per deal by a person (Aman, 3 Dec 2026): a reply that names one never goes out on its own
PRICE_RE = re.compile(r"[₹$€£]\s?\d|\b(rs\.?|inr|usd|eur|gbp)\s?\d|\d[\d,.]*\s?(k|lakh|lakhs|lac|rupees|dollars|usd|inr)\b"
                      r"|\d\s?(/|per |a )(month|mo|week|year)\b", re.I)


def quotes_price(text: str) -> bool:
    return bool(PRICE_RE.search(text or ""))


def looks_like_call(text: str) -> bool:
    return bool(CALL_STRONG_RE.search(text or ""))


def mentions_time(text: str) -> bool:
    return bool(TIME_RE.search(text or ""))


def looks_like_plain_yes(text: str) -> bool:
    return bool(PLAIN_YES_RE.match(text or "")) and "?" not in (text or "")


def looks_like_stop(text: str) -> bool:
    return bool(STOP_RE.search(text or ""))


# --- reminder time text
def zone_label(dt: datetime) -> str:
    n = dt.tzname() or "UTC"
    if re.fullmatch(r"[+-]\d{2}(\d{2})?", n):
        h = int(n[1:3])
        mm = n[3:5]
        return f"GMT{n[0]}{h}" + (f":{mm}" if mm and mm != "00" else "")
    return n


def reminder_time(start_iso: str, tz: str) -> tuple[str, str]:
    dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(ZoneInfo(tz or "Asia/Kolkata"))
    t = dt.strftime("%I:%M %p").lstrip("0")
    return t, zone_label(dt)


def ist(ts_ms: int | float | None = None) -> datetime:
    t = datetime.now(timezone.utc) if ts_ms is None else datetime.fromtimestamp(ts_ms / 1000, timezone.utc)
    return t.astimezone(ZoneInfo("Asia/Kolkata"))


TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "er", "ca", "cs", "adv", "sri", "shri", "smt", "capt", "col", "vaidya"}


def first_name(name: str) -> str:
    w = [x for x in (name or "").strip().split() if x.strip(".,").lower() not in TITLES] or (name or "").split()
    if not w:
        return ""
    w = [x for x in w if len(x.strip(".")) > 1] or w
    f = w[0].strip(",")
    return f.capitalize() if (f.islower() or (f.isupper() and len(f) > 1)) else f


def reminder_text(first: str, start_iso: str = "", tz: str = "") -> str:
    return T.REMINDER.format(first=first)


def is_tomorrow(start_iso: str, tz: str, now=None) -> bool:
    """The call falls on the calendar day after today, in the invitee's own time zone."""
    z = ZoneInfo(tz or "Asia/Kolkata")
    st = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(z)
    nw = (now or datetime.now(timezone.utc)).astimezone(z)
    return (st.date() - nw.date()).days == 1
