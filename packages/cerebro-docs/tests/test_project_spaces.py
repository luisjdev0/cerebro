"""A planner project owns a category: whoever can use the project has full access inside it,
and it lives and dies with the project. Outside it, nothing changes.

The categories are created with the SQL function cerebro-planner calls; the planner is not
needed."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _connect,
    _insert_token,
    _join_group,
    _make_category,
    _make_document,
    _make_group,
    _make_user_token,
    client,
    root_headers,
)


def _sql(query: str, *args):
    async def run():
        conn = await _connect(get_settings().database_url)
        try:
            return await conn.fetch(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def _token(user_id: uuid.UUID, *, scopes=("read", "write"), modules=None, module_scopes=None) -> dict[str, str]:
    """By default shaped like a password session: no modules, no scopes."""

    async def run():
        conn = await _connect(get_settings().database_url)
        try:
            return await _insert_token(
                conn, name=f"t-{uuid.uuid4().hex}", user_id=user_id, scopes=list(scopes), access_level=None,
                allowed_modules=modules, module_scopes=module_scopes,
            )
        finally:
            await conn.close()

    return {"Authorization": f"Bearer {asyncio.run(run())}"}


def _person(level: str = "user") -> tuple[dict[str, str], uuid.UUID]:
    _, user_id = _make_user_token(get_settings().database_url, access_level=level, scopes=["read"])
    return _token(user_id), user_id


def _group(*user_ids: uuid.UUID, projects=None, categories=None, modules=("planner", "docs")) -> uuid.UUID:
    dsn = get_settings().database_url
    scopes: dict = {}
    if projects is not None:
        scopes["planner"] = {"projects": projects}
    if categories is not None:
        scopes["docs"] = {"categories": categories}
    group_id = _make_group(dsn, allowed_modules=list(modules), module_scopes=scopes or None)
    for user_id in user_ids:
        _join_group(dsn, user_id=user_id, group_id=group_id)
    return group_id


def _space(creator: uuid.UUID | None, project: str | None = None) -> tuple[str, str]:
    """(project slug, category slug), as creating the project would leave them."""
    project = project or f"proj-{uuid.uuid4().hex[:8]}"
    rows = _sql("SELECT cerebro_docs.project_space_create($1, 'A project', $2, 'test') AS slug", project, creator)
    return project, rows[0]["slug"]


@pytest.fixture
def team(client):
    """A project's category with a document of its creator, and a second member through a
    group."""
    creator, creator_id = _person()
    member, member_id = _person()
    outsider, outsider_id = _person()
    project, slug = _space(creator_id)
    group_id = _group(member_id, projects=[project])
    document = _make_document(client, creator, slug, title="Zanzibar", content="## Plan\n\nthe zanzibar plan", slug="zanzibar")
    return {
        "project": project, "slug": slug, "group": group_id, "id": document["id"],
        "creator": creator, "creator_id": creator_id, "member": member, "member_id": member_id,
        "outsider": outsider, "outsider_id": outsider_id,
    }


def _ids(client, headers, path: str, **params) -> set[str]:
    resp = client.get(path, headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return {i["id"] for i in (body if isinstance(body, list) else body["items"])}


def _listed(client, headers) -> set[str]:
    resp = client.get("/categories", headers=headers)
    assert resp.status_code == 200, resp.text
    return {c["slug"] for c in resp.json()}


def _replace(client, headers, document_id: str, category: str, content: str = "replaced", **extra):
    body = {"title": "Zanzibar", "content": content, "category": category, **extra}
    return client.patch(f"/documents/{document_id}", headers=headers, json=body)


# --------------------------------------------------------------------------- full access


def test_a_member_reads_everything_inside(client, team):
    member, slug, document = team["member"], team["slug"], team["id"]
    assert slug in _listed(client, member)
    assert client.get(f"/documents/{slug}/zanzibar", headers=member).status_code == 200
    assert document in _ids(client, member, "/documents", category=slug)
    assert document in _ids(client, member, "/documents", q="zanzibar")
    assert client.get(f"/documents/{document}/versions", headers=member).status_code == 200
    browse = client.get("/documents/browse", headers=member, params={"category": slug})
    assert browse.status_code == 200 and document in str(browse.json()), browse.text
    size = client.get("/size", headers=member, params={"category": slug})
    assert size.status_code == 200 and size.json()["totals"]["documents"] == 1, size.text
    stats = client.get("/stats", headers=member)
    assert stats.status_code == 200 and slug in str(stats.json()), stats.text


def test_a_member_changes_what_others_wrote(client, team):
    member, slug, document = team["member"], team["slug"], team["id"]
    patched = client.patch(
        f"/documents/{document}/section", headers=member,
        json={"heading": "Plan", "operation": "replace", "body": "by a member"},
    )
    assert patched.status_code == 200, patched.text
    assert _replace(client, member, document, slug, slug="zanzibar-2").status_code == 200
    assert client.get(f"/documents/{slug}/zanzibar", headers=member).status_code in (200, 301, 307)
    versions = client.get(f"/documents/{document}/versions", headers=team["creator"])
    assert versions.status_code == 200, versions.text
    assert client.post(f"/documents/{document}/archive", headers=member).status_code == 200
    assert document in _ids(client, member, "/documents/archived")
    assert client.post(f"/documents/{document}/unarchive", headers=member).status_code == 200
    assert client.delete(f"/documents/{document}", headers=member).status_code == 200


def test_owner_level_members_of_the_creators_group(client, team):
    boss, boss_id = _person("owner")
    _group(boss_id, team["creator_id"], categories=["nothing-here"])
    assert team["slug"] in _listed(client, boss)
    assert _replace(client, boss, team["id"], team["slug"]).status_code == 200


def test_the_creator_has_full_access_to_what_members_wrote(client, team):
    theirs = _make_document(client, team["member"], team["slug"], title="By the member")
    assert client.delete(f"/documents/{theirs['id']}", headers=team["creator"]).status_code == 200


def test_a_member_cannot_move_someone_elses_document_out(client, root_headers, team):
    plain = _make_category(client, root_headers)
    assert _replace(client, team["member"], team["id"], plain).status_code == 403
    own = _make_document(client, team["member"], team["slug"], title="Own")
    assert _replace(client, team["member"], own["id"], plain).status_code == 200


# --------------------------------------------------------------------------- who gains nothing


def _sees_nothing(client, headers, team) -> None:
    slug, document = team["slug"], team["id"]
    assert slug not in _listed(client, headers)
    assert document not in _ids(client, headers, "/documents")
    assert client.get(f"/documents/{slug}/zanzibar", headers=headers).status_code == 404
    assert client.get(f"/documents/{document}/versions", headers=headers).status_code == 404
    assert _replace(client, headers, document, slug).status_code == 404
    assert client.delete(f"/documents/{document}", headers=headers).status_code == 404


def test_a_non_member_gains_nothing(client, team):
    _sees_nothing(client, team["outsider"], team)


def test_a_group_without_the_planner_module_gives_nothing(client, team):
    _group(team["outsider_id"], projects=[team["project"]], modules=("docs",))
    _sees_nothing(client, team["outsider"], team)


def test_access_ends_with_the_membership(client, team):
    member = team["member"]
    assert client.get(f"/documents/{team['slug']}/zanzibar", headers=member).status_code == 200
    _sql("DELETE FROM cerebro_auth.user_groups WHERE group_id = $1", team["group"])
    _sees_nothing(client, member, team)


@pytest.mark.parametrize(
    "limits",
    [
        {"module_scopes": {"planner": {"projects": ["another"]}}},
        {"module_scopes": {"planner": {"projects": []}}},
        {"module_scopes": {"docs": {"categories": ["another"]}}},
        {"modules": ["docs"]},  # cannot use the planner
    ],
)
def test_a_narrowed_token_gains_nothing_outside_its_limits(client, team, limits):
    narrowed = _token(team["member_id"], **limits)
    assert client.get(f"/documents/{team['slug']}/zanzibar", headers=narrowed).status_code in (403, 404)
    assert _replace(client, narrowed, team["id"], team["slug"]).status_code in (403, 404)
    assert client.delete(f"/documents/{team['id']}", headers=narrowed).status_code in (403, 404)


def test_a_token_limited_to_the_project_still_reaches_it(client, team):
    narrowed = _token(team["member_id"], module_scopes={"planner": {"projects": [team["project"]]}})
    assert _replace(client, narrowed, team["id"], team["slug"]).status_code == 200


def test_a_read_only_token_stays_read_only(client, team):
    reader = _token(team["member_id"], scopes=("read",))
    assert client.get(f"/documents/{team['slug']}/zanzibar", headers=reader).status_code == 200
    assert _replace(client, reader, team["id"], team["slug"]).status_code == 403
    assert client.delete(f"/documents/{team['id']}", headers=reader).status_code == 403


# --------------------------------------------------------------------------- outside the space


def test_nothing_changes_outside_the_space(client, root_headers, team):
    plain = _make_category(client, root_headers)
    _group(team["member_id"], categories=[plain])  # shared: read-only, as ever
    theirs = _make_document(client, team["creator"], plain, title="Outside", slug="outside")
    member = team["member"]
    assert client.get(f"/documents/{plain}/outside", headers=member).status_code == 200
    assert _replace(client, member, theirs["id"], plain).status_code == 403
    assert client.delete(f"/documents/{theirs['id']}", headers=member).status_code == 403
    # nor may it be moved into the space to gain write access
    assert _replace(client, member, theirs["id"], team["slug"]).status_code == 403


def test_a_linked_category_is_not_a_space(client, root_headers):
    creator, creator_id = _person()
    member, member_id = _person()
    plain = _make_category(client, root_headers)
    _make_document(client, creator, plain, title="Linked", slug="linked")
    _group(member_id, creator_id, projects=["linking-project"])
    assert client.get(f"/documents/{plain}/linked", headers=member).status_code == 404


# --------------------------------------------------------------------------- the category itself


def test_it_is_not_archived_deleted_or_renamed_away(client, root_headers, team):
    slug = team["slug"]
    for headers in (root_headers, team["creator"], team["member"]):
        assert client.post(f"/categories/{slug}/archive", headers=headers).status_code == 409
        assert client.post(f"/categories/{slug}/unarchive", headers=headers).status_code == 409
    assert client.delete(f"/categories/{slug}", headers=root_headers, params={"force": True}).status_code == 409
    for headers in (root_headers, team["creator"]):
        assert client.patch(f"/categories/{slug}", headers=headers, json={"slug": f"{slug}-x"}).status_code == 409
    assert client.patch(f"/categories/{slug}", headers=team["member"], json={"slug": f"{slug}-x"}).status_code == 403
    assert client.post(f"/categories/{slug}/archive", headers=team["outsider"]).status_code == 403
    assert client.delete(f"/categories/{slug}", headers=team["member"]).status_code == 403


def test_members_may_describe_it(client, team):
    slug = team["slug"]
    edited = client.patch(f"/categories/{slug}", headers=team["member"], json={"name": "Renamed", "description": "d"})
    assert edited.status_code == 200 and edited.json()["name"] == "Renamed", edited.text
    assert client.patch(f"/categories/{slug}", headers=team["member"], json={"hidden": True}).status_code == 403
    assert client.patch(f"/categories/{slug}", headers=team["outsider"], json={"name": "no"}).status_code == 403


# --------------------------------------------------------------------------- the SQL the planner calls


def test_the_slug_is_never_an_existing_or_granted_one(client, root_headers):
    taken = _make_category(client, root_headers)
    assert _space(None, taken)[1] == f"{taken}-2"
    granted = f"granted-{uuid.uuid4().hex[:8]}"
    _group(categories=[granted])
    assert _space(None, granted)[1] == f"{granted}-2"


def test_count_and_delete_take_documents_and_history(client, root_headers, team):
    project, slug, creator = team["project"], team["slug"], team["creator"]
    theirs = _make_document(client, team["member"], slug, title="By the member")
    assert _replace(client, team["member"], theirs["id"], slug).status_code == 200
    # a document moved elsewhere keeps the versions it saved inside the space: they go too
    moved = _make_document(client, creator, slug, title="Moved", slug="moved")
    plain = _make_category(client, root_headers)
    assert _replace(client, creator, moved["id"], plain, content="outside now").status_code == 200
    [row] = _sql("SELECT * FROM cerebro_docs.project_space_count($1, $2)", project, team["creator_id"])
    assert (row["slug"], row["total"], row["by_others"]) == (slug, 2, 1)
    [category] = _sql("SELECT id FROM cerebro_docs.categories WHERE slug = $1", slug)

    _sql("SELECT cerebro_docs.project_space_delete($1, 'test')", project)
    ids = [uuid.UUID(team["id"]), uuid.UUID(theirs["id"])]
    assert _sql("SELECT 1 FROM cerebro_docs.categories WHERE slug = $1", slug) == []
    assert _sql("SELECT 1 FROM cerebro_docs.documents WHERE id = ANY($1::uuid[])", ids) == []
    assert _sql("SELECT 1 FROM cerebro_docs.document_versions WHERE document_id = ANY($1::uuid[])", ids) == []
    assert _sql("SELECT 1 FROM cerebro_docs.document_versions WHERE category_id = $1", category["id"]) == []
    assert client.get(f"/documents/{plain}/moved", headers=creator).status_code == 200


def test_archiving_follows_the_project(client, team):
    _sql("SELECT cerebro_docs.project_space_archive($1, true, 'test')", team["project"])
    body = {"title": "late", "content": "late", "category": team["slug"]}
    assert client.post("/documents", headers=team["member"], json=body).status_code == 409
    _sql("SELECT cerebro_docs.project_space_archive($1, false, 'test')", team["project"])
    assert client.post("/documents", headers=team["member"], json=body).status_code == 201
