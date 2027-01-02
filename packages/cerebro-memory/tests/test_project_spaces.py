"""A planner project owns a context: whoever can use the project has full access inside it,
and it lives and dies with the project. Outside it, nothing changes.

The contexts are created with the SQL function cerebro-planner calls; the planner is not needed."""

from __future__ import annotations

import uuid

import pytest

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _create_user_token,
    _do_add_to_group,
    _do_create_group,
    _do_create_token,
    _do_set_group_scopes,
    _make_context,
    _make_memory,
    _run_sql,
    client,
    root_headers,
)


def _token(user_id: uuid.UUID, *, scopes=("read", "write"), modules=None, module_scopes=None) -> dict[str, str]:
    """By default shaped like a password session: no modules, no scopes."""
    token = _run_sql(
        _do_create_token,
        user_id=user_id,
        scopes=list(scopes),
        access_level=None,
        allowed_modules=modules,
        module_scopes=module_scopes,
        name=None,
    )
    return {"Authorization": f"Bearer {token}"}


def _person(level: str = "user") -> tuple[dict[str, str], uuid.UUID]:
    _, user_id = _create_user_token(access_level=level, scopes=["read"], allowed_modules=None)
    return _token(user_id), user_id


def _group(*user_ids: uuid.UUID, projects=None, contexts=None, modules=("planner", "memory")) -> uuid.UUID:
    group_id = _run_sql(_do_create_group)
    scopes: dict = {}
    if projects is not None:
        scopes["planner"] = {"projects": projects}
    if contexts is not None:
        scopes["memory"] = {"contexts": contexts}
    _run_sql(_do_set_group_scopes, group_id, allowed_modules=list(modules), module_scopes=scopes or None)
    for user_id in user_ids:
        _run_sql(_do_add_to_group, user_id, group_id)
    return group_id


async def _query(conn, query: str, *args):
    return await conn.fetch(query, *args)


def _sql(query: str, *args):
    return _run_sql(_query, query, *args)


def _space(creator: uuid.UUID | None, project: str | None = None) -> tuple[str, str]:
    """(project slug, context slug), as creating the project would leave them."""
    project = project or f"proj-{uuid.uuid4().hex[:8]}"
    slug = _sql("SELECT cerebro_memory.project_space_create($1, 'A project', $2, 'test') AS slug", project, creator)
    return project, slug[0]["slug"]


@pytest.fixture
def team(client, root_headers):
    """A project's context with a memory of its creator, and a second member through a group."""
    creator, creator_id = _person()
    member, member_id = _person()
    outsider, outsider_id = _person()
    project, slug = _space(creator_id)
    group_id = _group(member_id, projects=[project])
    memory = _make_memory(client, creator, slug, f"the zanzibar decision {uuid.uuid4().hex}", "decision")
    return {
        "project": project, "slug": slug, "group": group_id, "memory": memory,
        "creator": creator, "creator_id": creator_id, "member": member, "member_id": member_id,
        "outsider": outsider, "outsider_id": outsider_id,
    }


def _search_ids(client, headers, slug: str) -> set[str]:
    resp = client.get("/memories/search", headers=headers, params={"q": "zanzibar decision", "context": slug})
    assert resp.status_code == 200, resp.text
    return {r["id"] for r in resp.json()["results"]}


def _listed(client, headers) -> set[str]:
    resp = client.get("/contexts", headers=headers)
    assert resp.status_code == 200, resp.text
    return {c["slug"] for c in resp.json()}


def _list_ids(client, headers, path: str, **params) -> set[str]:
    resp = client.get(path, headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return {i["id"] for i in resp.json()["items"]}


# --------------------------------------------------------------------------- full access


def test_a_member_reads_everything_inside(client, team):
    member, slug, memory = team["member"], team["slug"], team["memory"]
    assert slug in _listed(client, member)
    assert _search_ids(client, member, slug) == {memory}
    assert client.get(f"/memories/{memory}", headers=member).status_code == 200
    assert memory in _list_ids(client, member, "/memories", context=slug)
    assert memory in _list_ids(client, member, "/timeline", context=slug)
    assert client.get(f"/memories/{memory}/related", headers=member).status_code == 200
    size = client.get("/size", headers=member, params={"context": slug})
    assert size.status_code == 200 and size.json()["totals"]["active_memories"] == 1, size.text


def test_a_member_changes_what_others_wrote(client, team):
    member, slug, memory = team["member"], team["slug"], team["memory"]
    renamed = client.patch(f"/memories/{memory}", headers=member, json={"title": "edited by a member"})
    assert renamed.status_code == 200, renamed.text
    other = _make_memory(client, member, slug, "zanzibar addendum by the member")
    link = client.post(f"/memories/{other}/edges", headers=team["creator"], json={"to_memory": memory, "relation": "relates_to"})
    assert link.status_code in (200, 201), link.text
    assert client.delete(f"/memories/{other}/edges/{link.json()['id']}", headers=member).status_code in (200, 204)
    new_version = client.patch(f"/memories/{memory}", headers=member, json={"content": "zanzibar, revised"})
    assert new_version.status_code == 200, new_version.text
    assert client.delete(f"/memories/{new_version.json()['id']}", headers=member).status_code == 200


def test_a_member_compacts_and_undoes(client, team):
    member, slug, memory = team["member"], team["slug"], team["memory"]
    batch = client.get(f"/contexts/{slug}/compaction", headers=member)
    assert batch.status_code == 200 and [i["id"] for i in batch.json()["items"]] == [memory], batch.text
    applied = client.post(
        f"/contexts/{slug}/compaction",
        headers=member,
        json={"summaries": [{"content": "zanzibar summary", "type": "decision", "replaces": [memory]}]},
    )
    assert applied.status_code in (200, 201), applied.text
    compaction = applied.json()["compaction_id"]
    assert client.get(f"/contexts/{slug}/compaction/{compaction}", headers=member).status_code == 200
    undone = client.post(f"/contexts/{slug}/compaction/{compaction}/undo", headers=member)
    assert undone.status_code == 200, undone.text


def test_owner_level_members_of_the_creators_group(client, team):
    boss, boss_id = _person("owner")
    _group(boss_id, team["creator_id"], modules=("memory", "planner"), contexts=["nothing-here"])
    assert team["slug"] in _listed(client, boss)
    assert client.patch(f"/memories/{team['memory']}", headers=boss, json={"title": "boss"}).status_code == 200


def test_the_creator_has_full_access_to_what_members_wrote(client, team):
    theirs = _make_memory(client, team["member"], team["slug"], "zanzibar note from the member")
    assert client.delete(f"/memories/{theirs}", headers=team["creator"]).status_code == 200


# --------------------------------------------------------------------------- who gains nothing


def _sees_nothing(client, headers, team) -> None:
    slug, memory = team["slug"], team["memory"]
    assert slug not in _listed(client, headers)
    assert memory not in _list_ids(client, headers, "/memories", context=slug)
    assert memory not in _search_ids(client, headers, slug)
    assert client.get(f"/memories/{memory}", headers=headers).status_code == 404
    assert client.patch(f"/memories/{memory}", headers=headers, json={"title": "no"}).status_code == 404
    assert client.delete(f"/memories/{memory}", headers=headers).status_code == 404


def test_a_non_member_gains_nothing(client, team):
    _sees_nothing(client, team["outsider"], team)


def test_a_group_naming_the_context_slug_as_a_project_of_another_name_gives_nothing(client, team):
    _group(team["outsider_id"], projects=["some-other-project"])
    _sees_nothing(client, team["outsider"], team)


def test_a_group_without_the_planner_module_gives_nothing(client, team):
    _group(team["outsider_id"], projects=[team["project"]], modules=("memory",))
    _sees_nothing(client, team["outsider"], team)


def test_access_ends_with_the_membership(client, team):
    member = team["member"]
    assert client.get(f"/memories/{team['memory']}", headers=member).status_code == 200
    _sql("DELETE FROM cerebro_auth.user_groups WHERE group_id = $1", team["group"])
    _sees_nothing(client, member, team)


@pytest.mark.parametrize(
    "limits",
    [
        {"module_scopes": {"planner": {"projects": ["another"]}}},
        {"module_scopes": {"planner": {"projects": []}}},
        {"module_scopes": {"memory": {"contexts": ["another"]}}},
        {"modules": ["memory"]},  # cannot use the planner
    ],
)
def test_a_narrowed_token_gains_nothing_outside_its_limits(client, team, limits):
    narrowed = _token(team["member_id"], **limits)
    memory = team["memory"]
    assert client.get(f"/memories/{memory}", headers=narrowed).status_code in (403, 404)
    assert client.patch(f"/memories/{memory}", headers=narrowed, json={"title": "no"}).status_code == 404
    assert client.delete(f"/memories/{memory}", headers=narrowed).status_code == 404


def test_a_token_limited_to_the_project_still_reaches_it(client, team):
    narrowed = _token(team["member_id"], module_scopes={"planner": {"projects": [team["project"]]}})
    assert client.patch(f"/memories/{team['memory']}", headers=narrowed, json={"title": "yes"}).status_code == 200


def test_a_token_without_the_memory_module_stays_out(client, team):
    narrowed = _token(team["member_id"], modules=["planner"])
    assert client.get("/contexts", headers=narrowed).status_code == 403


def test_a_read_only_token_stays_read_only(client, team):
    reader = _token(team["member_id"], scopes=("read",))
    assert client.get(f"/memories/{team['memory']}", headers=reader).status_code == 200
    assert client.patch(f"/memories/{team['memory']}", headers=reader, json={"title": "no"}).status_code == 403
    assert client.delete(f"/memories/{team['memory']}", headers=reader).status_code == 403


# --------------------------------------------------------------------------- outside the space


def test_nothing_changes_outside_the_space(client, root_headers, team):
    """The same member and creator, in a context no project owns."""
    plain = _make_context(client, root_headers)
    _group(team["member_id"], contexts=[plain])  # shared: read-only, as ever
    theirs = _make_memory(client, team["creator"], plain, "zanzibar outside the project")
    member = team["member"]
    assert client.get(f"/memories/{theirs}", headers=member).status_code == 200
    assert client.patch(f"/memories/{theirs}", headers=member, json={"title": "no"}).status_code == 403
    assert client.delete(f"/memories/{theirs}", headers=member).status_code == 403


def test_a_linked_context_is_not_a_space(client, root_headers):
    """A context a project only links to carries no `project_slug`: no access follows."""
    creator, creator_id = _person()
    member, member_id = _person()
    plain = _make_context(client, root_headers)
    theirs = _make_memory(client, creator, plain, "zanzibar in a linked context")
    _group(member_id, creator_id, projects=["linking-project"])
    assert client.get(f"/memories/{theirs}", headers=member).status_code == 404


# --------------------------------------------------------------------------- the context itself


def test_it_is_not_archived_deleted_or_expired_by_itself(client, root_headers, team):
    slug = team["slug"]
    for headers in (root_headers, team["creator"], team["member"]):
        assert client.post(f"/contexts/{slug}/archive", headers=headers).status_code == 409
        assert client.post(f"/contexts/{slug}/unarchive", headers=headers).status_code == 409
    assert client.delete(f"/contexts/{slug}", headers=root_headers, params={"force": True}).status_code == 409
    assert client.patch(f"/contexts/{slug}", headers=root_headers, json={"expires_in_days": 3}).status_code == 409
    assert client.patch(f"/contexts/{slug}", headers=team["creator"], json={"expires_in_days": 3}).status_code == 409
    assert client.post(f"/contexts/{slug}/archive", headers=team["outsider"]).status_code == 403
    assert client.delete(f"/contexts/{slug}", headers=team["member"]).status_code == 403


def test_members_may_describe_it(client, team):
    slug = team["slug"]
    edited = client.patch(f"/contexts/{slug}", headers=team["member"], json={"name": "Renamed", "description": "d"})
    assert edited.status_code == 200 and edited.json()["name"] == "Renamed", edited.text
    assert client.patch(f"/contexts/{slug}", headers=team["member"], json={"kind": "domain"}).status_code == 403
    assert client.patch(f"/contexts/{slug}", headers=team["outsider"], json={"name": "no"}).status_code == 403


# --------------------------------------------------------------------------- the SQL the planner calls


def test_the_slug_is_never_an_existing_or_granted_one(client, root_headers):
    taken = _make_context(client, root_headers)
    assert _space(None, taken)[1] == f"{taken}-2"
    granted = f"granted-{uuid.uuid4().hex[:8]}"
    _group(contexts=[granted])
    assert _space(None, granted)[1] == f"{granted}-2"
    project = uuid.uuid4().hex + "a" * 68  # 100 characters, the longest slug
    assert _space(None, project)[1] == project
    _sql("UPDATE cerebro_memory.contexts SET project_slug = NULL WHERE slug = $1", project)
    assert _space(None, project)[1] == project[:98] + "-2"


def test_count_and_delete(client, team):
    project, slug, creator = team["project"], team["slug"], team["creator"]
    theirs = _make_memory(client, team["member"], slug, "zanzibar note from the member")
    revised = client.patch(f"/memories/{theirs}", headers=creator, json={"content": "zanzibar note, revised"})
    assert revised.status_code == 200, revised.text  # leaves a superseded row behind
    [row] = _sql("SELECT * FROM cerebro_memory.project_space_count($1, $2)", project, team["creator_id"])
    assert (row["slug"], row["total"], row["by_others"]) == (slug, 3, 2)

    _sql("SELECT cerebro_memory.project_space_delete($1, 'test')", project)
    assert _sql("SELECT 1 FROM cerebro_memory.contexts WHERE slug = $1", slug) == []
    ids = [uuid.UUID(i) for i in (team["memory"], theirs, revised.json()["id"])]
    assert _sql("SELECT 1 FROM cerebro_memory.memories WHERE id = ANY($1::uuid[])", ids) == []


def test_archiving_follows_the_project(client, team):
    _sql("SELECT cerebro_memory.project_space_archive($1, true, 'test')", team["project"])
    resp = client.post("/memories", headers=team["member"], json={"content": "late", "context": team["slug"], "type": "semantic"})
    assert resp.status_code == 409, resp.text
    _sql("SELECT cerebro_memory.project_space_archive($1, false, 'test')", team["project"])
    _make_memory(client, team["member"], team["slug"], "back")
