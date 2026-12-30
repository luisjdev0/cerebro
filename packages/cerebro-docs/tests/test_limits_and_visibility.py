"""Response and search limits, who is told about a category, and what a rename may not open."""

from __future__ import annotations

import asyncio
import uuid

from cerebro_docs import api
from cerebro_docs.auth import hash_token
from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _connect,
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


def _slug() -> str:
    return f"lim-{uuid.uuid4().hex[:8]}"


def _group(*granted: str) -> uuid.UUID:
    return _make_group(
        get_settings().database_url,
        allowed_modules=["docs"],
        module_scopes={"docs": {"categories": list(granted)}},
    )


def _new_category(client, headers, slug: str, **extra):
    return client.post("/categories", json={"slug": slug, "name": "n", **extra}, headers=headers)


def _listed(client, headers) -> set[str]:
    resp = client.get("/categories", params={"include_hidden": "true"}, headers=headers)
    assert resp.status_code == 200, resp.text
    return {c["slug"] for c in resp.json()}


def test_a_user_is_told_only_about_categories_they_have_a_part_in(client, root_headers):
    granted, others = _make_category(client, root_headers), _make_category(client, root_headers)
    group = _group(granted)
    person = _person(group=group)
    hidden_of_another = _slug()
    assert _new_category(client, _person(), hidden_of_another, hidden=True, locked=True).status_code == 201
    mine = _slug()
    assert _new_category(client, person, mine).status_code == 201

    assert _listed(client, person) == {granted, mine}
    assert client.get("/stats", headers=person).json()["categories"] == 2
    # writing by the exact slug is as before, and holding a document there lists it
    _make_document(client, person, others, slug=_slug())
    assert _listed(client, person) == {granted, mine, others}

    # an owner keeps what their groups' scopes give; an admin is never scoped
    assert _listed(client, _person("owner", group=group)) == {granted}
    for headers in (_person("admin"), root_headers):
        assert {granted, others, mine, hidden_of_another} <= _listed(client, headers)


def test_a_slug_a_group_names_cannot_be_taken_by_renaming_or_creating(client, root_headers):
    dangling = _slug()
    alice = _person(group=_group(dangling))
    mine = _slug()
    assert _new_category(client, alice, mine).status_code == 201
    theirs = _make_document(client, _person(), mine, slug=_slug())

    resp = client.patch(f"/categories/{mine}", json={"slug": dangling}, headers=alice)
    assert resp.status_code == 409 and "reserved" in resp.json()["detail"]
    assert _new_category(client, alice, dangling).status_code == 409
    assert client.get(f"/documents/{mine}/{theirs['slug']}", headers=alice).status_code == 404

    assert _new_category(client, root_headers, dangling).status_code == 201


def test_history_follows_the_category_restriction_of_the_token(client, root_headers):
    open_slug, closed_slug = _make_category(client, root_headers), _make_category(client, root_headers)
    dsn = get_settings().database_url
    token, user_id = _make_user_token(dsn, access_level="user", scopes=["read", "write"], allowed_modules=["docs"])
    full = {"Authorization": f"Bearer {token}"}
    doc = _make_document(client, full, closed_slug, content="secret", slug=_slug())
    moved = client.patch(
        f"/documents/{doc['id']}", json={"title": "t", "content": "clean", "category": open_slug}, headers=full
    )
    assert moved.status_code == 200, moved.text

    narrow_secret = _slug()

    async def add_token() -> None:  # the same user, with a narrower token
        conn = await _connect(dsn)
        try:
            await conn.execute(
                "INSERT INTO cerebro_auth.api_tokens (token_hash, name, user_id, scopes, allowed_modules, module_scopes) "
                "VALUES ($1, $2, $3, '{read}', '{docs}', $4::jsonb)",
                hash_token(narrow_secret),
                narrow_secret,
                user_id,
                f'{{"docs": {{"categories": ["{open_slug}"]}}}}',
            )
        finally:
            await conn.close()

    asyncio.run(add_token())
    narrow = {"Authorization": f"Bearer {narrow_secret}"}
    assert len(client.get(f"/documents/{doc['id']}/versions", headers=full).json()) == 1
    assert client.get(f"/documents/{doc['id']}/versions", headers=narrow).json() == []
    assert client.get(f"/documents/{doc['id']}/versions", params={"version": 1}, headers=narrow).status_code == 404
    assert client.get("/stats", headers=narrow).json()["versions"] == 0


def test_renaming_a_category_leaves_other_peoples_redirects(client, root_headers):
    first, second = _slug(), _slug()
    alice, bob = _person(), _person()
    assert _new_category(client, alice, first).status_code == 201
    name = _slug()
    old = _make_document(client, bob, first, content="bob", slug=name)
    away = _make_category(client, root_headers)
    assert client.patch(
        f"/documents/{old['id']}", json={"title": "t", "content": "bob", "category": away}, headers=bob
    ).status_code == 200
    _make_document(client, alice, first, content="alice", slug=name)
    assert client.patch(f"/categories/{first}", json={"slug": second}, headers=alice).status_code == 200

    assert client.get(f"/documents/{first}/{name}", headers=bob).json()["content"] == "bob"


def test_stored_text_and_searches_are_limited(client, root_headers, monkeypatch):
    for body in ({"name": "n" * 501}, {"description": "d" * 4001}):
        resp = client.post("/categories", json={"slug": _slug(), "name": "n", **body}, headers=root_headers)
        assert resp.status_code == 422, resp.text
    for path in ("/documents", "/documents/browse"):
        assert client.get(path, params={"q": " ".join(["o"] * 51)}, headers=root_headers).status_code == 422
        assert client.get(path, params={"q": "o" * 1001}, headers=root_headers).status_code == 422

    _make_document(client, root_headers, _make_category(client, root_headers), slug=_slug())
    monkeypatch.setattr(api, "SEARCH_TIMEOUT_SECONDS", 1e-9)
    assert client.get("/documents", params={"q": "contenido"}, headers=root_headers).status_code == 503


def test_full_listings_and_history_are_bounded(client, root_headers, monkeypatch):
    category = _make_category(client, root_headers)
    doc = _make_document(client, root_headers, category, content="a" * 60, slug=_slug())
    _make_document(client, root_headers, category, content="b" * 60, slug=_slug())
    for text in ("c" * 60, "d" * 60):
        body = {"title": "t", "content": text, "category": category}
        assert client.patch(f"/documents/{doc['id']}", json=body, headers=root_headers).status_code == 200
    monkeypatch.setattr(api, "MAX_RESPONSE_CHARS", 100)

    for path, params in (("/documents", {"category": category}), (f"/documents/{doc['id']}/versions", {})):
        assert client.get(path, params=params, headers=root_headers).status_code == 413
        summary = client.get(path, params={**params, "view": "summary"}, headers=root_headers)
        assert summary.status_code == 200 and len(summary.json()) == 2
    one = client.get(f"/documents/{doc['id']}/versions", params={"version": 1}, headers=root_headers)
    assert one.status_code == 200 and one.json()[0]["content"] == "a" * 60
    single = client.get("/documents", params={"category": category, "limit": 1}, headers=root_headers)
    assert single.status_code == 200
