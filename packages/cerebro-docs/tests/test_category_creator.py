"""A document category is modified only by the user who created it, or by an admin."""

from __future__ import annotations

import uuid

from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _join_group,
    _make_category,
    _make_document,
    _make_group,
    _make_user_token,
    client,
    root_headers,
)


def _person(level: str = "user", *, group: uuid.UUID | None = None, categories: list[str] | None = None):
    dsn = get_settings().database_url
    token, user_id = _make_user_token(
        dsn,
        access_level=level,
        scopes=["read", "write"],
        allowed_modules=None if level == "owner" else ["docs"],
        module_scopes={"docs": {"categories": categories}} if categories is not None else None,
    )
    if group is not None:
        _join_group(dsn, user_id=user_id, group_id=group)
    return {"Authorization": f"Bearer {token}"}


def _create(client, headers, **extra) -> str:
    slug = f"own-{uuid.uuid4().hex[:8]}"
    resp = client.post("/categories", json={"slug": slug, "name": "original", **extra}, headers=headers)
    assert resp.status_code == 201, resp.text
    return slug


UPDATES = [{"name": "changed"}, {"description": "changed"}, {"hidden": True}, {"hidden": False}, {}]


def test_category_is_modified_only_by_its_creator_or_an_admin(client, root_headers):
    group = _make_group(get_settings().database_url, allowed_modules=["docs"])
    creator = _person(group=group)
    mate = _person("owner", group=group)
    stranger = _person()
    admin = _person("admin")
    slug = _create(client, creator)

    for headers in (mate, stranger):
        for body in [*UPDATES, {"slug": f"{slug}-moved"}]:
            resp = client.patch(f"/categories/{slug}", json=body, headers=headers)
            assert resp.status_code == 403, resp.text
            assert resp.json()["detail"] == f"only the user who created category '{slug}', or an admin, can modify it"
        # adding content is not modifying the category
        _make_document(client, headers, slug, slug=f"doc-{uuid.uuid4().hex[:8]}")
        assert slug in [c["slug"] for c in client.get("/categories", headers=headers).json()]

    for headers in (creator, admin, root_headers):
        for body in UPDATES:
            resp = client.patch(f"/categories/{slug}", json=body, headers=headers)
            assert resp.status_code == 200, resp.text
    # a rename keeps the creator
    moved = f"{slug}-moved"
    assert client.patch(f"/categories/{slug}", json={"slug": moved}, headers=creator).status_code == 200
    assert client.patch(f"/categories/{moved}", json={"name": "still mine"}, headers=creator).status_code == 200
    assert client.delete(f"/categories/{moved}?force=true", headers=creator).status_code == 403


def test_include_hidden_keeps_the_category_scope(client, root_headers):
    allowed = _create(client, root_headers, hidden=True)
    other = _create(client, root_headers, hidden=True)
    scoped = _person(categories=[allowed])
    _make_document(client, scoped, allowed, slug=f"doc-{uuid.uuid4().hex[:8]}")

    resp = client.get("/categories", params={"include_hidden": "true"}, headers=scoped)
    assert resp.status_code == 200, resp.text
    slugs = {c["slug"] for c in resp.json()}
    assert allowed in slugs and other not in slugs


def test_category_without_a_creator_is_admin_only(client, root_headers):
    slug = _make_category(client, root_headers)
    assert client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person()).status_code == 403
    assert client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person("admin")).status_code == 200


def test_locked_category_answers_the_permission_first(client):
    creator = _person()
    slug = _create(client, creator, hidden=True, locked=True)
    assert client.patch(f"/categories/{slug}", json={"hidden": False}, headers=_person()).status_code == 403
    assert client.patch(f"/categories/{slug}", json={"hidden": False}, headers=creator).status_code == 409


def test_a_category_outside_the_scope_or_missing_keeps_its_answer(client, root_headers):
    allowed = _make_category(client, root_headers)
    slug = _make_category(client, root_headers)
    resp = client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person(categories=[allowed]))
    assert resp.status_code == 403 and "is not allowed to access category" in resp.json()["detail"]
    assert client.patch("/categories/nope-nope", json={"name": "x"}, headers=_person()).status_code == 404
