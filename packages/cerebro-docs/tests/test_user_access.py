"""What a `user`-level account reaches: its own documents (a password session names no
modules), plus reading the categories a group of theirs names one by one."""

from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest

from cerebro_docs.auth import hash_token
from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _connect,
    _join_group,
    _make_category,
    _make_document,
    _make_group,
    _make_service_token,
    _make_user_token,
    client,
    root_headers,
)


def _sql(query: str, *args):
    async def run():
        conn = await _connect(get_settings().database_url)
        try:
            return await conn.execute(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def _person(*, modules=None, categories=None) -> tuple[dict[str, str], uuid.UUID]:
    """By default a token shaped like a password session: no modules, no scopes."""
    token, user_id = _make_user_token(
        get_settings().database_url,
        access_level="user",
        scopes=["read", "write"],
        allowed_modules=modules,
        module_scopes={"docs": {"categories": categories}} if categories is not None else None,
    )
    return {"Authorization": f"Bearer {token}"}, user_id


def _grant(user_id: uuid.UUID, categories: list[str] | None, modules=("docs",)) -> uuid.UUID:
    group_id = _make_group(
        get_settings().database_url,
        allowed_modules=list(modules),
        module_scopes={"docs": {"categories": categories}} if categories is not None else None,
    )
    _join_group(get_settings().database_url, user_id=user_id, group_id=group_id)
    return group_id


def _paths(client, headers, path: str, **params) -> set[str]:
    resp = client.get(path, headers=headers, params={"limit": 100, **params})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return {d["id"] for d in (body["items"] if isinstance(body, dict) else body)}


WRITES = {
    "replace": ("PATCH", "/documents/{id}", {"title": "x", "content": "## Part\n\nx"}),
    "section": ("PATCH", "/documents/{id}/section", {"heading": "Part", "operation": "replace", "body": "x"}),
    "archive": ("POST", "/documents/{id}/archive", None),
    "unarchive": ("POST", "/documents/{id}/unarchive", None),
    "delete": ("DELETE", "/documents/{id}", None),
}


def _write(client, headers, name: str, document_id: str, category: str):
    method, path, body = WRITES[name]
    if name == "replace":
        body = {**body, "category": category}
    return client.request(method, path.format(id=document_id), headers=headers, json=body)


def test_session_like_token_creates_and_reads_its_own(client, root_headers):
    category = _make_category(client, root_headers)
    me, _ = _person()
    doc = _make_document(client, me, category, content="## Part\n\nmine")
    assert client.get(f"/documents/{category}/{doc['slug']}", headers=me).status_code == 200
    assert _paths(client, me, "/documents") == {doc["id"]}
    assert client.get("/stats", headers=me).json()["documents"] == 1
    for name in WRITES:
        assert _write(client, me, name, doc["id"], category).status_code == 200, name


@pytest.mark.parametrize("group", [None, "whole module", "empty list", "other module"])
def test_others_documents_stay_invisible(client, root_headers, group):
    category = _make_category(client, root_headers)
    owner, _ = _person()
    me, my_id = _person()
    if group == "whole module":
        _grant(my_id, None)
    elif group == "empty list":
        _grant(my_id, [])
    elif group == "other module":
        _grant(my_id, [category], modules=("flows",))
    doc = _make_document(client, owner, category, content="## Part\n\nzebrafish secret")

    assert client.get(f"/documents/{category}/{doc['slug']}", headers=me).status_code == 404
    assert client.get(f"/documents/{doc['id']}/versions", headers=me).status_code == 404
    for path, params in (
        ("/documents", {}),
        ("/documents", {"category": category}),
        ("/documents", {"q": "zebrafish"}),
        ("/documents/browse", {"q": "zebra"}),
        ("/documents/browse", {"status": "all"}),
        ("/documents/archived", {}),
    ):
        assert _paths(client, me, path, **params) == set(), (path, params)
    assert client.get("/stats", headers=me).json()["documents"] == 0
    assert client.get("/size", headers=me).json()["totals"]["documents"] == 0
    assert client.get("/activity", headers=me).json() == {"days": [], "years": []}
    for name in WRITES:
        assert _write(client, me, name, doc["id"], category).status_code == 404, name


def test_named_category_grants_reading_only(client, root_headers):
    shared, private = _make_category(client, root_headers), _make_category(client, root_headers)
    owner, _ = _person()
    me, my_id = _person()
    group_id = _grant(my_id, [shared])
    doc = _make_document(client, owner, shared, content="## Part\n\nzebrafish shared")
    hidden = _make_document(client, owner, private, content="## Part\n\nzebrafish private")

    got = client.get(f"/documents/{shared}/{doc['slug']}", headers=me)
    assert got.status_code == 200 and "shared" in got.json()["content"]
    assert client.get(f"/documents/{private}/{hidden['slug']}", headers=me).status_code == 404
    for path, params in (
        ("/documents", {}),
        ("/documents", {"q": "zebrafish"}),
        ("/documents/browse", {}),
        ("/documents/browse", {"q": "zebra"}),
    ):
        assert _paths(client, me, path, **params) == {doc["id"]}, (path, params)
    assert client.get("/stats", headers=me).json()["documents_by_category"] == [
        {"slug": shared, "name": "Test auth category", "count": 1}
    ]
    assert [c["category"] for c in client.get("/size", headers=me).json()["categories"]] == [shared]
    assert sum(d["created"] for d in client.get("/activity", headers=me).json()["days"]) == 1

    for name in WRITES:
        resp = _write(client, me, name, doc["id"], shared)
        assert resp.status_code == 403, (name, resp.text)
    assert client.get(f"/documents/{shared}/{doc['slug']}", headers=owner).json()["content"] == doc["content"]

    mine = _make_document(client, me, shared, title="Mine")
    assert _write(client, me, "archive", mine["id"], shared).status_code == 200
    assert _paths(client, me, "/documents/archived") == {mine["id"]}

    _sql("DELETE FROM cerebro_auth.user_groups WHERE group_id = $1", group_id)
    assert client.get(f"/documents/{shared}/{doc['slug']}", headers=me).status_code == 404
    assert doc["id"] not in _paths(client, me, "/documents")


@pytest.mark.parametrize("narrow", [{"modules": ["memory"]}, {"categories": []}], ids=["modules", "categories"])
def test_narrowed_token_gains_nothing_beyond_itself(client, root_headers, narrow):
    shared = _make_category(client, root_headers)
    owner, _ = _person()
    me, my_id = _person(**narrow)
    _grant(my_id, [shared])
    doc = _make_document(client, owner, shared)
    assert client.get(f"/documents/{shared}/{doc['slug']}", headers=me).status_code == 403


def test_versions_saved_outside_the_shared_category_are_not_published(client, root_headers):
    shared, private = _make_category(client, root_headers), _make_category(client, root_headers)
    owner, _ = _person()
    me, my_id = _person()
    _grant(my_id, [shared])
    doc = _make_document(client, owner, private, content="old secret draft")
    for content, category in (("published", shared), ("published again", shared)):
        body = {"title": doc["title"], "content": content, "category": category}
        assert client.patch(f"/documents/{doc['id']}", json=body, headers=owner).status_code == 200

    versions = client.get(f"/documents/{doc['id']}/versions", headers=me).json()
    assert [v["content"] for v in versions] == ["published"]
    assert client.get(f"/documents/{doc['id']}/versions?version=1", headers=me).status_code == 404
    assert len(client.get(f"/documents/{doc['id']}/versions", headers=owner).json()) == 2
    assert client.get("/stats", headers=me).json()["versions"] == 1
    assert client.get("/size", headers=me).json()["totals"]["history_chars"] == len("published")
    # The old address leads to the shared document.
    moved = client.get(f"/documents/{private}/{doc['slug']}", headers=me)
    assert moved.status_code == 200 and moved.json()["redirected_from"]["category"] == private


def test_redirect_of_someone_else_is_not_taken_over(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _person()
    other, _ = _person()

    def move(headers, doc, slug):
        body = {"title": doc["title"], "content": doc["content"], "category": category, "slug": slug}
        assert client.patch(f"/documents/{doc['id']}", json=body, headers=headers).status_code == 200

    mine = _make_document(client, owner, category, slug="old-place")
    move(owner, mine, "new-place")
    theirs = _make_document(client, other, category, slug="old-place")
    move(other, theirs, "elsewhere")

    followed = client.get(f"/documents/{category}/old-place", headers=owner)
    assert followed.status_code == 200 and followed.json()["id"] == mine["id"]


def test_deactivated_user_is_refused(client, root_headers):
    me, user_id = _person()
    assert client.get("/documents", headers=me).status_code == 200
    _sql("UPDATE cerebro_auth.users SET revoked_at = now() WHERE id = $1", user_id)
    assert client.get("/documents", headers=me).status_code == 401


def test_service_tokens_are_unchanged(client, root_headers):
    dsn = get_settings().database_url
    category = _make_category(client, root_headers)
    owner, _ = _person()
    doc = _make_document(client, owner, category)
    service = _make_service_token(dsn, scopes=["read"], access_level="user", allowed_modules=["docs"])
    assert client.get(f"/documents/{category}/{doc['slug']}", headers={"Authorization": f"Bearer {service}"}).status_code == 200
    # A service token with no modules cannot even be stored.
    with pytest.raises(asyncpg.CheckViolationError):
        _make_service_token(dsn, scopes=["read"], access_level="user", allowed_modules=None)
