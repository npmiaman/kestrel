"""How many browsers may run at once on this computer (each Camoufox browser costs real memory). It does not cap how many
profiles exist: an agency keeps several browser sessions per client, and only the open ones use the machine.
Source, in order: KESTREL_MAX_LIVE_PROFILES, `browsers` in the Kestrel config (written when the plan is known), else DEFAULT.
DMs, comments and posts are NOT counted here: those are the team's shared limits, enforced across every account by the
server (see `kestrel team limits`)."""
from __future__ import annotations

import os

DEFAULT = 2


def browsers() -> int:
    raw = os.environ.get("KESTREL_MAX_LIVE_PROFILES")
    if not raw:
        try:
            from .client import load_config
            raw = str(load_config().get("browsers") or "")
        except Exception:
            raw = ""
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT
    return n if n > 0 else DEFAULT


def refusal(kind: str, have: int, adding: int = 1) -> str | None:
    """None if `adding` more is fine, else the sentence to show the person."""
    n = browsers()
    if have + adding <= n:
        return None
    return f"Your plan includes {n} browser{'s' if n != 1 else ''} running at once; {have} {'is' if have == 1 else 'are'} running. Stop one first."
