"""Only one agent may send on a LinkedIn account. This spots another one.

Lakshya's own agent (and his cloud tasks) send the same templates Kestrel's does. Every inbox check, any of our-side
message carrying one of those templates that Kestrel didn't send itself is "another agent". In dry run that's the
comparison (what his agent did vs what Kestrel would have done). Live, it stops Kestrel sending on that account at once,
and going live is refused while another agent has sent anything in the last QUIET_HOURS.
"""
from __future__ import annotations

import hashlib
import time

from . import rules, templates as T

QUIET_HOURS = 48

# our-side templates, by the kind name the agent logs when it sends them
MARKERS = [
    ("opener", (T.MARK_OPENER,)),
    ("callbook", T.MARK_CALLBOOK),
    ("reminder", T.MARK_REMINDER),
    ("qual1", T.MARK_QUAL1 + T.MARK_PLAIN_YES),
    ("qual2", T.MARK_QUAL2),
    ("qual3", T.MARK_QUAL3),
    ("list", T.MARK_LIST),
    ("FU1", ("just following up!",)),
    ("FU2", ("Something worth considering: people on Reddit often share",)),
    ("FU3", ("There's also a brand visibility opportunity on Reddit",)),
    ("FU4", ("here's what I'd love to put together for",)),
    ("FU5", ("I'll make this my last follow-up",)),
]


def kind_of(text: str) -> str | None:
    t = rules._q(text)
    for kind, ms in MARKERS:
        if any(rules._q(m) in t for m in ms):
            return kind
    return None


def fingerprint(text: str) -> str:
    return hashlib.sha1(rules.norm(rules._q(text))[:400].encode()).hexdigest()[:16]


def remember_ours(store, account: str, text: str) -> None:
    """Called just before Kestrel sends, so its own message is never mistaken for another agent's."""
    k = f"ours:{account}"
    cut = time.time() - 14 * 86400
    xs = [x for x in (store.get(k) or []) if x["at"] > cut][-3000:]
    xs.append({"h": fingerprint(text), "at": time.time()})
    store.set(k, xs)


def is_ours(store, account: str, text: str) -> bool:
    h = fingerprint(text)
    return any(x["h"] == h for x in store.get(f"ours:{account}") or [])


def watch(store, account: str, name: str, urn: str, msgs: list, since_ms: int) -> list[dict]:
    """Our-side templated messages in this thread since since_ms that Kestrel didn't send. Each is logged once."""
    found = []
    for m in rules.live(msgs):
        if not m.get("mine") or m["at"] < since_ms:
            continue
        kind = kind_of(m["text"])
        if not kind or is_ours(store, account, m["text"]):
            continue
        key = f"{account}:{urn}:{m['at']}"
        if store.done("other_agent", key):
            continue
        store.mark("other_agent", key, {"kind": kind})
        store.event(account, "other_agent", name, m["text"], sent=kind, urn=urn, msg_at=m["at"])
        store.set(f"other_seen:{account}", max(store.get(f"other_seen:{account}") or 0, m["at"] / 1000))
        found.append({"kind": kind, "at": m["at"]})
    return found


def last_seen(stores: list, account: str) -> float:
    return max([s.get(f"other_seen:{account}") or 0 for s in stores] or [0])


def compare(events: list[dict]) -> dict:
    """Dry-run events vs another agent's sends, matched on account + person + kind.

    both: Kestrel would have sent what his agent sent. his_only: his agent sent it, Kestrel wouldn't have.
    ours_only: Kestrel would have sent it, his agent didn't (Claude-written replies can't be matched: his aren't templated)."""
    ours, his = {}, {}
    for e in events:
        if e["kind"].startswith("dry_"):
            ours.setdefault((e["account"], rules.norm(e["name"]), e["kind"][4:]), e)
        elif e["kind"] == "other_agent":
            his.setdefault((e["account"], rules.norm(e["name"]), e.get("sent")), e)
    row = lambda k, e: {"account": k[0], "name": e["name"], "kind": k[2], "at": e["at"], "text": e["text"][:200]}
    return {"both": [row(k, e) for k, e in his.items() if k in ours],
            "his_only": [row(k, e) for k, e in his.items() if k not in ours],
            "ours_only": [row(k, e) for k, e in ours.items() if k not in his]}
