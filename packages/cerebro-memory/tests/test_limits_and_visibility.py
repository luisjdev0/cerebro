"""Who is told about a context, what a memory's source says, and field limits."""

from __future__ import annotations

import uuid

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _do_add_to_group,
    _do_create_group,
    _do_set_group_scopes,
    _make_context,
    _run_sql,
    client,
    root_headers,
)
from .test_creators_and_learning import _create_context, _person


def _listed(client, headers) -> set[str]:
    resp = client.get("/contexts", headers=headers)
    assert resp.status_code == 200, resp.text
    return {c["slug"] for c in resp.json()}


def _remember(client, headers, context: str, **extra):
    body = {"content": f"note {uuid.uuid4().hex}", "context": context, "type": "semantic", **extra}
    return client.post("/memories", json=body, headers=headers)


def _group(*granted: str) -> uuid.UUID:
    group_id = _run_sql(_do_create_group)
    _run_sql(
        _do_set_group_scopes,
        group_id,
        allowed_modules=["memory"],
        module_scopes={"memory": {"contexts": list(granted)}},
    )
    return group_id


def test_a_user_is_told_only_about_contexts_they_have_a_part_in(client, root_headers):
    granted, others = _make_context(client, root_headers), _make_context(client, root_headers)
    person, user_id = _person()
    _run_sql(_do_add_to_group, user_id, _group(granted))
    mine = _create_context(client, person)

    assert _listed(client, person) == {granted, mine}
    # a search that names another's context offers it no candidate
    decision = client.get("/memories/search", params={"q": others}, headers=person).json()["scope_decision"]
    assert others not in str(decision)
    assert _remember(client, person, others).status_code == 201  # writing by slug is as before
    assert _listed(client, person) == {granted, mine, others}
    admin, _ = _person("admin")
    assert {granted, others, mine} <= _listed(client, admin)


def test_a_slug_a_group_names_is_only_an_admins_to_create(client, root_headers):
    dangling = f"res-{uuid.uuid4().hex[:8]}"
    _group(dangling)
    person, _ = _person()
    body = {"slug": dangling, "name": "n", "kind": "domain"}
    assert client.post("/contexts", json=body, headers=person).status_code == 409
    assert client.post("/contexts", json=body, headers=root_headers).status_code == 201


def test_source_is_the_caller_and_the_client_value_is_kept_apart(client, root_headers):
    slug = _make_context(client, root_headers)
    person, _ = _person()
    made = _remember(client, person, slug, source="someone-else").json()
    assert made["source"] != "someone-else" and made["client_source"] == "someone-else"

    changed = client.patch(f"/memories/{made['id']}", json={"content": "new text"}, headers=person).json()
    assert (changed["source"], changed["client_source"]) == (made["source"], "someone-else")
    found = client.get(f"/memories/{changed['id']}", headers=person).json()
    assert found["client_source"] == "someone-else"


def test_stored_text_and_queries_are_limited(client, root_headers):
    slug = _make_context(client, root_headers)
    for extra in ({"name": "n" * 501}, {"description": "d" * 4001}, {"kind": "k" * 101}):
        body = {"slug": f"l-{uuid.uuid4().hex[:8]}", "name": "n", "kind": "domain", **extra}
        assert client.post("/contexts", json=body, headers=root_headers).status_code == 422
    assert _remember(client, root_headers, slug, source="s" * 501).status_code == 422
    assert client.get("/memories/search", params={"q": "q" * 2001}, headers=root_headers).status_code == 422
