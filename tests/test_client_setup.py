"""Each client has its own shared agent setup (product, subreddits, template). A client's sessions follow their client's setup;
sessions without a client follow the team's. One client's product never reaches another client's sessions.

Run:  uv run pytest tests/test_client_setup.py
"""
import pytest

from kestrel.agent import ops
from kestrel.agent.central import CentralBrain
from kestrel.client import KestrelError, rotate_team_key
from tests.test_kestrel_full import ctx_for
from tests.test_team_brain import team  # noqa: F401  (fixture)


def acme_and_beta(owner, tid, a, b):
    acme, beta = owner.create_client(tid, "Acme"), owner.create_client(tid, "Beta")
    owner.patch_profile(a, client_id=acme["id"])
    owner.patch_profile(b, client_id=beta["id"])
    return acme, beta


def product(c, name):
    c.st.product = dict(c.st.product or {}, name=name)
    return c


def test_publishing_on_a_clients_session_shares_with_that_client_only(team, tmp_path):
    owner, _, tid, a, b, _ = team
    acme, beta = acme_and_beta(owner, tid, a, b)
    a2 = owner.create_profile(tid, name="acme-2", fingerprint={"os": "windows"}, client_id=acme["id"])["id"]

    src = product(ctx_for(tmp_path / "a", brain=CentralBrain(owner, tid, a)), "Acme Product")
    r = ops.run_state_op(src, "team_publish")
    assert r["scope"] == f"client:{acme['id']}" and "shared setup of Acme v1" in r["out"]
    assert owner.client_setup(tid, acme["id"])["setup"]["product"]["name"] == "Acme Product"
    assert owner.kestrel_config(tid)["setup"] is None  # the team's own setup is untouched

    other = product(ctx_for(tmp_path / "b", brain=CentralBrain(owner, tid, b)), "Beta Product")
    r = ops.run_state_op(other, "team_pull")
    assert not r["pulled"] and "Beta has no shared setup yet" in r["out"] and other.st.product["name"] == "Beta Product"

    sibling = product(ctx_for(tmp_path / "a2", brain=CentralBrain(owner, tid, a2)), "stale")
    assert ops.run_state_op(sibling, "team_pull")["pulled"] and sibling.st.product["name"] == "Acme Product"
    assert owner.clients(tid)[0]["setup_version"] == 1


def test_sessions_without_a_client_keep_following_the_team(team, tmp_path):
    owner, _, tid, a, b, mine = team
    acme_and_beta(owner, tid, a, b)
    owner.kestrel_put_config(tid, 0, setup={"product": {"name": "Team Product"}})
    loose = product(ctx_for(tmp_path / "m", brain=CentralBrain(owner, tid, mine)), "old")
    assert ops.run_state_op(loose, "team_pull")["pulled"] and loose.st.product["name"] == "Team Product"
    client_s = product(ctx_for(tmp_path / "a", brain=CentralBrain(owner, tid, a)), "Acme Product")
    assert not ops.run_state_op(client_s, "team_pull")["pulled"] and client_s.st.product["name"] == "Acme Product"


def test_a_session_moved_to_another_client_follows_its_new_client(team, tmp_path):
    owner, _, tid, a, b, _ = team
    acme, beta = acme_and_beta(owner, tid, a, b)
    ops.run_state_op(product(ctx_for(tmp_path / "a", brain=CentralBrain(owner, tid, a)), "Acme Product"), "team_publish")
    ops.run_state_op(product(ctx_for(tmp_path / "b", brain=CentralBrain(owner, tid, b)), "Beta Product"), "team_publish")

    s = ctx_for(tmp_path / "x", brain=CentralBrain(owner, tid, a))
    ops.run_state_op(s, "team_pull")
    assert s.st.product["name"] == "Acme Product" and (s.st.team_version, s.st.team_scope) == (1, f"client:{acme['id']}")
    owner.patch_profile(a, client_id=beta["id"])
    # Beta's setup is also at v1: the version alone would say "up to date", the scope says it's someone else's
    assert ops.run_state_op(s, "team_pull")["pulled"] and s.st.product["name"] == "Beta Product"


def test_only_owners_and_admins_publish_a_clients_setup(team, tmp_path):
    owner, member, tid, a, b, mine = team
    acme = owner.create_client(tid, "Acme")
    member.patch_profile(mine, client_id=acme["id"])
    with pytest.raises(KestrelError) as e:
        member.put_client_setup(tid, acme["id"], 0, {"product": {"name": "x"}})
    assert e.value.status == 403
    assert member.client_setup(tid, acme["id"])["version"] == 0  # but a member's session can read it


def test_a_key_rotation_carries_every_clients_setup_along(team):
    owner, member, tid, a, b, _ = team
    acme, beta = acme_and_beta(owner, tid, a, b)
    owner.put_client_setup(tid, acme["id"], 0, {"product": {"name": "Acme Product"}})
    before = owner.j("GET", f"/clients/{acme['id']}/setup")["setup"]
    rotate_team_key(owner, tid, log=lambda m: None)
    assert owner.j("GET", f"/clients/{acme['id']}/setup")["setup"] != before  # re-sealed with the new key
    for who in (owner, member):
        got = who.client_setup(tid, acme["id"])
        assert got["setup"] == {"product": {"name": "Acme Product"}} and not got["unreadable"]
    assert owner.client_setup(tid, beta["id"])["setup"] is None  # a client with no setup stays without one


def test_a_clients_setup_cant_be_moved_onto_another_client(team):
    owner, _, tid, a, b, _ = team
    acme, beta = acme_and_beta(owner, tid, a, b)
    owner.put_client_setup(tid, acme["id"], 0, {"product": {"name": "Acme Product"}})
    sealed = owner.j("GET", f"/clients/{acme['id']}/setup")["setup"]
    owner.j("PUT", f"/clients/{beta['id']}/setup", {"setup": sealed, "base_version": 0}, headers=owner._eh(tid))  # a raw copy
    assert owner.client_setup(tid, beta["id"])["unreadable"] is True  # bound to Acme: it doesn't open as Beta's
