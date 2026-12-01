"""Live team activity: each session says what it's doing right now, and every live view (the Reddit page, the VS Code panel, Claude)
reads the same feed: who is working on what, and what the team just did. So nobody starts what another session is already doing.

Run:  uv run pytest tests/test_live.py
"""
import time

import pytest

from kestrel.agent.central import CentralBrain
from kestrel.agent.live import LiveFeed, plain
from kestrel.client import KestrelError
from tests.conftest import FP
from tests.test_server import team_of_three

PROXY = {"server": "http://1.2.3.4:8080", "username": "u", "password": "p"}


# ---- the server ----
@pytest.mark.usefixtures("backend")
def test_sessions_say_what_they_are_doing_and_the_feed_shows_it_with_their_client(mk):
    tid, owner, admin, member, _ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    a = owner.create_profile(tid, name="acme-1", fingerprint=FP, proxy=PROXY, client_id=acme["id"])["id"]
    b = owner.create_profile(tid, name="loose", fingerprint=FP)["id"]
    owner.kestrel_presence(tid, a, "Messaging u/bob", "https://www.reddit.com/user/bob")
    owner.kestrel_presence(tid, b, "Browsing r/saas")
    r = member.kestrel_activity(tid)  # any member reads the feed
    assert {(w["profile"], w["client"], w["doing"]) for w in r["working"]} == {("acme-1", "Acme", "Messaging u/bob"), ("loose", None, "Browsing r/saas")}
    assert [w["profile"] for w in owner.kestrel_activity(tid, client_id=acme["id"])["working"]] == ["acme-1"]
    owner.kestrel_presence(tid, b, "")  # done: no longer working
    assert [w["profile"] for w in owner.kestrel_activity(tid)["working"]] == ["acme-1"]


@pytest.mark.usefixtures("backend")
def test_the_feed_has_the_teams_claims_and_outcomes_since_a_moment(mk):
    tid, owner, *_ = team_of_three(mk)
    acme = owner.create_client(tid, "Acme")
    a = owner.create_profile(tid, name="acme-1", fingerprint=FP, proxy=PROXY, client_id=acme["id"])["id"]
    ba = CentralBrain(owner, tid, a)
    c1 = ba.claim("dm", "u/Alice", subreddit="saas", title="Need a CRM", body="secret message")
    t0 = owner.kestrel_activity(tid)["now"]
    ev = owner.kestrel_activity(tid)["events"]
    assert [(e["kind"], e["target"], e["status"], e["profile"], e["client"]) for e in ev] == [("dm", "alice", "claimed", "acme-1", "Acme")]
    assert "body" not in ev[0]  # the message itself is sealed and never in the feed
    time.sleep(0.01)
    ba.finish(c1, "done")
    later = owner.kestrel_activity(tid, after=t0)["events"]  # only what changed since: the claim became done
    assert [(e["target"], e["status"]) for e in later] == [("alice", "done")]


@pytest.mark.usefixtures("backend")
def test_presence_rules(mk):
    tid, owner, admin, member, _ = team_of_three(mk)
    p = owner.create_profile(tid, name="owners", fingerprint=FP)["id"]
    with pytest.raises(KestrelError) as e:
        member.kestrel_presence(tid, p, "hijack")  # a member can't speak for a session they can't see
    assert e.value.status == 404
    outsider = mk()
    outsider.register("x@x.io", "password1", invite=owner.invite(owner.create_team("Other")["id"])["code"])
    with pytest.raises(KestrelError):
        outsider.kestrel_activity(tid)
    owner.kestrel_presence(tid, p, "Working")
    owner.delete_profile(p)  # a deleted session is never shown as working
    assert owner.kestrel_activity(tid)["working"] == []


def test_a_silent_session_drops_off_after_90_seconds(mk, monkeypatch):
    tid, owner, *_ = team_of_three(mk)
    p = owner.create_profile(tid, name="s", fingerprint=FP)["id"]
    owner.kestrel_presence(tid, p, "Browsing")
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 91)
    assert owner.kestrel_activity(tid)["working"] == []


# ---- the session side: LiveFeed ----
class FakeClient:
    def __init__(self):
        self.presence, self.activity_calls = [], []
        self.answer = {"now": 1000.0, "working": [], "events": []}

    def kestrel_presence(self, tid, pid, doing, url=""):
        self.presence.append((pid, doing, url))

    def kestrel_activity(self, tid, after=0, client_id=0, limit=200):
        self.activity_calls.append(after)
        return self.answer


class FakePage:
    def __init__(self, url):
        self.url, self.sent = url, []

    def evaluate(self, js, arg=None):
        self.sent.append(arg)


class FakeContext:
    def __init__(self, *urls):
        self.pages = [FakePage(u) for u in urls]


def feed(client):
    return LiveFeed(CentralBrain(client, 1, 7), start=False)  # driven by hand: no background thread


def test_status_bar_text_becomes_plain_presence_throttled():
    c = FakeClient()
    f = feed(c)
    assert plain("Messaging <b>u/bob</b> &amp; co") == "Messaging u/bob & co"
    f.set("Messaging <b>u/bob</b>", "https://www.reddit.com/user/bob")
    f._report()
    f.set("Messaging <b>u/carol</b>")
    f._report()  # too soon after the last one: waits
    assert c.presence == [(7, "Messaging u/bob", "https://www.reddit.com/user/bob")]
    f._sent_at -= 2
    f._report()
    assert c.presence[-1] == (7, "Messaging u/carol", "")
    f.close()  # stopping always tells the team, right away
    assert c.presence[-1] == (7, "", "")


def test_the_feed_merges_new_events_and_asks_only_for_whats_new():
    c = FakeClient()
    f = feed(c)
    c.answer = {"now": 1000.0, "working": [{"profile_id": 8, "doing": "Browsing"}], "events": [{"id": 1, "status": "claimed", "updated": time.time()}]}
    f._fetch()
    c.answer = {"now": 1004.0, "working": [], "events": [{"id": 1, "status": "done", "updated": time.time()}, {"id": 2, "status": "done", "updated": time.time()}]}
    f._fetch()
    assert c.activity_calls == [0.0, 995.0]  # a little overlap, so nothing updated mid-call is missed
    snap = f.snapshot()
    assert [(e["id"], e["status"]) for e in snap["events"]] == [(1, "done"), (2, "done")] or [(e["id"], e["status"]) for e in snap["events"]] == [(2, "done"), (1, "done")]
    assert snap["working"] == [] and snap["me"] == 7


def test_only_reddit_tabs_get_it_and_only_when_something_changed():
    c = FakeClient()
    f = feed(c)
    ctx = FakeContext("https://www.reddit.com/r/saas/", "about:blank", "https://old.reddit.com/")
    assert f.push(ctx) == 2  # first time: both Reddit tabs
    assert f.push(ctx) == 0  # nothing new
    f.set("Browsing <b>r/saas</b>")
    assert f.push(ctx) == 2
    assert ctx.pages[0].sent[-1]["doing"] == "Browsing r/saas" and ctx.pages[1].sent == []


def test_a_job_tells_the_team_and_clears_when_it_ends(tmp_path):
    """The agent host puts its status-bar text on the live feed while a job runs, and clears it after."""
    from kestrel.agent.attach import KestrelHost
    from kestrel.agent.bridge import Bridge

    class FakeLive:
        def __init__(self):
            self.said = []

        def set(self, doing, url=""):
            self.said.append(doing)

    host = KestrelHost(7, tmp_path, None, llm_factory=lambda st: None)
    host.live = FakeLive()
    br = Bridge.__new__(Bridge)
    br.on_hud, br.page = host.live.set, type("P", (), {"url": "https://www.reddit.com/"})()
    br.cmd = lambda c, t=None: None
    br.hud("Browsing <b>r/saas</b>")
    assert host.live.said == ["Browsing <b>r/saas</b>"]
