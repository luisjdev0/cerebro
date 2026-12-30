"""What a `user`-level account reaches: its own memories, plus reading the contexts a group
of theirs names one by one."""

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


def _person(*, modules=None, contexts=None) -> tuple[dict[str, str], uuid.UUID]:
    """By default a token shaped like a password session: no modules, no scopes."""
    token, user_id = _create_user_token(
        access_level="user", scopes=["read", "write"], allowed_modules=modules, contexts=contexts
    )
    return {"Authorization": f"Bearer {token}"}, user_id


def _grant(user_id: uuid.UUID, contexts: list[str] | None, modules=("memory",)) -> uuid.UUID:
    group_id = _run_sql(_do_create_group)
    _run_sql(_do_add_to_group, user_id, group_id)
    _run_sql(
        _do_set_group_scopes,
        group_id,
        allowed_modules=list(modules),
        module_scopes={"memory": {"contexts": contexts}} if contexts is not None else None,
    )
    return group_id


async def _leave(conn, group_id):
    await conn.execute("DELETE FROM cerebro_auth.user_groups WHERE group_id = $1", group_id)


async def _deactivate(conn, user_id):
    await conn.execute("UPDATE cerebro_auth.users SET revoked_at = now() WHERE id = $1", user_id)


def _ids(client, headers, path: str, **params) -> set[str]:
    resp = client.get(path, headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    items = body.get("results", body.get("items"))
    return {i["id"] for i in items}


def _reads(client, headers, slug: str, word: str) -> dict[str, set[str]]:
    return {
        "list": _ids(client, headers, "/memories"),
        "list context": _ids(client, headers, "/memories", context=slug),
        "search": _ids(client, headers, "/memories/search", q=word, context=slug),
        "search all": _ids(client, headers, "/memories/search", q=word, scope="all", limit=50),
        "timeline": _ids(client, headers, "/timeline"),
    }


def _auto_search(client, headers, word: str) -> set[str]:
    body = client.get("/memories/search", headers=headers, params={"q": word}).json()
    found = [*body["results"], *(m for rows in (body["scope_decision"].get("results_by_candidate") or {}).values() for m in rows)]
    return {m["id"] for m in found}


def _counted(client, headers) -> tuple[int, int, int]:
    stats = client.get("/stats", headers=headers).json()
    size = client.get("/size", headers=headers).json()
    activity = client.get("/activity", headers=headers).json()
    return (
        sum(row["count"] for row in stats["memories_by_context"]),
        size["totals"]["active_memories"],
        sum(day["created"] for day in activity["days"]),
    )


@pytest.mark.parametrize("group", [None, "whole module", "empty list", "other module"])
def test_others_memories_stay_invisible(client, root_headers, group):
    slug = _make_context(client, root_headers)
    owner, _ = _person()
    me, my_id = _person()
    if group == "whole module":
        _grant(my_id, None)
    elif group == "empty list":
        _grant(my_id, [])
    elif group == "other module":
        _grant(my_id, [slug], modules=("docs",))
    word = f"zebrafish{uuid.uuid4().hex[:6]}"
    theirs = _make_memory(client, owner, slug, f"{word} private", "decision")

    assert all(found == set() for found in _reads(client, me, slug, word).values())
    assert theirs not in _auto_search(client, me, word)
    assert client.get(f"/memories/{theirs}", headers=me).status_code == 404
    assert client.get(f"/memories/{theirs}/related", headers=me).status_code == 404
    assert client.patch(f"/memories/{theirs}", json={"content": "x"}, headers=me).status_code == 404
    assert client.delete(f"/memories/{theirs}", headers=me).status_code == 404
    assert _counted(client, me) == (0, 0, 0)


def test_named_context_grants_reading_only(client, root_headers):
    shared, private = _make_context(client, root_headers), _make_context(client, root_headers)
    owner, _ = _person()
    me, my_id = _person()
    group_id = _grant(my_id, [shared])
    word = f"zebrafish{uuid.uuid4().hex[:6]}"
    theirs = _make_memory(client, owner, shared, f"{word} shared", "decision")
    hidden = _make_memory(client, owner, private, f"{word} private", "decision")
    linked = client.post(
        f"/memories/{theirs}/edges", json={"to_memory": hidden, "relation": "relates_to"}, headers=owner
    )
    assert linked.status_code == 201, linked.text

    for name, found in _reads(client, me, shared, word).items():
        assert found == {theirs}, name
    assert _auto_search(client, me, word) <= {theirs}
    assert client.get(f"/memories/{theirs}", headers=me).status_code == 200
    assert client.get(f"/memories/{hidden}", headers=me).status_code == 404
    assert client.get(f"/memories/{theirs}/related", headers=me).json()["related"] == []
    assert _counted(client, me) == (1, 1, 1)

    mine = _make_memory(client, me, shared, "my own note")
    edge = f"/memories/{theirs}/edges/{linked.json()['id']}"
    for method, path, body in (
        ("PATCH", f"/memories/{theirs}", {"content": "x"}),
        ("PATCH", f"/memories/{theirs}", {"importance": 0.1}),
        ("DELETE", f"/memories/{theirs}", None),
        ("DELETE", f"/memories/{theirs}?hard=true", None),
        ("POST", f"/memories/{mine}/edges", {"to_memory": theirs, "relation": "relates_to"}),
        ("POST", f"/memories/{theirs}/edges", {"to_memory": mine, "relation": "relates_to"}),
    ):
        resp = client.request(method, path, headers=me, json=body)
        assert resp.status_code == 403, (method, path, resp.text)
    # The other end of that edge is not visible, so neither is the edge.
    assert client.delete(edge, headers=me).status_code == 404
    assert client.get(f"/memories/{theirs}", headers=owner).json()["status"] == "active"

    _run_sql(_leave, group_id)
    assert client.get(f"/memories/{theirs}", headers=me).status_code == 404
    assert _ids(client, me, "/memories") == {mine}


@pytest.mark.parametrize("narrow", [{"modules": ["docs"]}, {"contexts": []}], ids=["modules", "contexts"])
def test_narrowed_token_gains_nothing_beyond_itself(client, root_headers, narrow):
    shared = _make_context(client, root_headers)
    owner, _ = _person()
    me, my_id = _person(**narrow)
    _grant(my_id, [shared])
    theirs = _make_memory(client, owner, shared, "shared knowledge")
    assert client.get(f"/memories/{theirs}", headers=me).status_code == (403 if "modules" in narrow else 404)


def test_deactivated_user_is_refused(client, root_headers):
    me, user_id = _person()
    assert client.get("/memories", headers=me).status_code == 200
    _run_sql(_deactivate, user_id)
    assert client.get("/memories", headers=me).status_code == 401
