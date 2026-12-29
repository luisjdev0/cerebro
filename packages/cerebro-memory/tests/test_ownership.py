"""Ownership gate on by-id memory routes, edges and aggregates: a memory the caller does
not own must behave exactly like one that does not exist."""

from __future__ import annotations

import uuid

import pytest

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _create_user_token,
    _do_add_to_group,
    _do_create_group,
    _do_set_group_scopes,
    _make_context,
    _make_memory,
    _run_sql,
    client,
    root_headers,
)


def _user(*, contexts: list[str] | None = None) -> tuple[dict[str, str], uuid.UUID]:
    token, user_id = _create_user_token(access_level="user", scopes=["read", "write"], contexts=contexts)
    return {"Authorization": f"Bearer {token}"}, user_id


def _same_as_missing(client, headers, method: str, path: str, foreign_id: str, **kwargs):
    """`path` has an `{id}` placeholder; `kwargs` may be a callable taking the id."""
    build = kwargs.pop("build", lambda _id: {})
    missing_id = str(uuid.uuid4())
    foreign = client.request(method, path.format(id=foreign_id), headers=headers, **build(foreign_id), **kwargs)
    missing = client.request(method, path.format(id=missing_id), headers=headers, **build(missing_id), **kwargs)
    assert foreign.status_code == 404, foreign.text
    assert (foreign.status_code, foreign.text.replace(foreign_id, "ID")) == (
        missing.status_code,
        missing.text.replace(missing_id, "ID"),
    )


BY_ID = {
    "get": ("GET", "/memories/{id}", {}),
    "update content": ("PATCH", "/memories/{id}", {"json": {"content": "stolen"}}),
    "update metadata": ("PATCH", "/memories/{id}", {"json": {"importance": 0.9}}),
    "archive": ("DELETE", "/memories/{id}", {}),
    "hard delete": ("DELETE", "/memories/{id}?hard=true", {}),
    "related": ("GET", "/memories/{id}/related", {}),
}


@pytest.mark.parametrize("name", list(BY_ID))
@pytest.mark.parametrize("restricted", [False, True], ids=["all-contexts", "other-context"])
def test_foreign_memory_is_indistinguishable_from_missing(client, root_headers, name, restricted):
    slug = _make_context(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user(contexts=[_make_context(client, root_headers)] if restricted else None)
    memory_id = _make_memory(client, owner, slug, "private knowledge of the owner")

    method, path, kwargs = BY_ID[name]
    _same_as_missing(client, intruder, method, path, memory_id, **kwargs)

    after = client.get(f"/memories/{memory_id}", headers=owner).json()
    assert (after["content"], after["status"]) == ("private knowledge of the owner", "active")


def test_update_of_foreign_inactive_memory_does_not_leak_its_status(client, root_headers):
    slug = _make_context(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user()
    memory_id = _make_memory(client, owner, slug, "soon archived")
    assert client.delete(f"/memories/{memory_id}", headers=owner).status_code == 200
    _same_as_missing(client, intruder, "PATCH", "/memories/{id}", memory_id, json={"content": "x"})


@pytest.mark.parametrize("foreign_end", ["from", "to", "both"])
def test_link_requires_owning_both_ends(client, root_headers, foreign_end):
    slug = _make_context(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user()
    theirs = _make_memory(client, owner, slug, "their memory")
    theirs_too = _make_memory(client, owner, slug, "their other memory")
    mine = _make_memory(client, intruder, slug, "my memory")
    relation = "contradicts"

    if foreign_end == "from":
        _same_as_missing(
            client, intruder, "POST", "/memories/{id}/edges", theirs, json={"to_memory": mine, "relation": relation}
        )
    elif foreign_end == "to":
        _same_as_missing(
            client, intruder, "POST", f"/memories/{mine}/edges", theirs,
            build=lambda i: {"json": {"to_memory": i, "relation": relation}},
        )
    else:
        _same_as_missing(
            client, intruder, "POST", "/memories/{id}/edges", theirs,
            json={"to_memory": theirs_too, "relation": relation},
        )
    assert client.get(f"/memories/{theirs}/related", headers=owner).json()["related"] == []


def test_unlink_of_an_edge_reaching_a_foreign_memory_is_not_found(client, root_headers):
    slug = _make_context(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user()
    theirs = _make_memory(client, owner, slug, "their memory")
    theirs_too = _make_memory(client, owner, slug, "their other memory")
    mine = _make_memory(client, intruder, slug, "my memory")

    def link(a: str, b: str) -> str:
        resp = client.post(f"/memories/{a}/edges", json={"to_memory": b, "relation": "relates_to"}, headers=root_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    theirs_edge = link(theirs, theirs_too)
    bridge = link(mine, theirs)

    # Through the foreign memory: same answer as for a memory that does not exist.
    _same_as_missing(client, intruder, "DELETE", f"/memories/{{id}}/edges/{theirs_edge}", theirs)
    # Through my own memory: the neighbor is invisible to me, so is the edge.
    resp = client.delete(f"/memories/{mine}/edges/{bridge}", headers=intruder)
    assert (resp.status_code, resp.json()) == (404, {"detail": f"no edge '{bridge}' touching memory '{mine}'"})

    edges = {r["edge_id"] for r in client.get(f"/memories/{theirs}/related", headers=root_headers).json()["related"]}
    assert edges == {theirs_edge, bridge}


def test_stats_counts_only_visible_memories(client, root_headers):
    slug = _make_context(client, root_headers)
    owner, _ = _user()
    other, _ = _user()
    _make_memory(client, owner, slug, "one memory in this context")

    def count(headers) -> int:
        rows = client.get("/stats", headers=headers).json()["memories_by_context"]
        return sum(r["count"] for r in rows if r["context"] == slug)

    assert count(owner) == 1
    assert count(root_headers) == 1
    assert count(other) == 0


def test_owner_group_keeps_access(client, root_headers):
    slug = _make_context(client, root_headers)
    group_id = _run_sql(_do_create_group)
    _run_sql(_do_set_group_scopes, group_id, allowed_modules=["memory"], module_scopes=None)
    author, author_id = _user()
    _run_sql(_do_add_to_group, author_id, group_id)
    token, _ = _create_user_token(access_level="owner", scopes=["read", "write"], group_id=group_id)
    lead = {"Authorization": f"Bearer {token}"}

    a = _make_memory(client, author, slug, "from the author")
    b = _make_memory(client, lead, slug, "from the lead")
    assert client.get(f"/memories/{a}", headers=lead).status_code == 200
    edge = client.post(f"/memories/{a}/edges", json={"to_memory": b, "relation": "relates_to"}, headers=lead)
    assert edge.status_code == 201, edge.text
    assert client.get(f"/memories/{a}/related", headers=lead).status_code == 200
    assert client.delete(f"/memories/{a}/edges/{edge.json()['id']}", headers=lead).status_code == 200
    assert client.patch(f"/memories/{a}", json={"importance": 0.9}, headers=lead).status_code == 200
    assert client.delete(f"/memories/{a}", headers=lead).status_code == 200
    stats = client.get("/stats", headers=lead).json()["memories_by_context"]
    assert sum(r["count"] for r in stats if r["context"] == slug) == 2
