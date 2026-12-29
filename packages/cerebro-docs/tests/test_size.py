"""`GET /size`: character counts per category and the largest documents, with the same
visibility as `GET /documents`."""

from __future__ import annotations

import uuid

from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _join_group,
    _make_category,
    _make_document,
    _make_group,
    _make_service_token,
    _make_user_token,
    client,
    root_headers,
)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _size(client, headers, **params):
    resp = client.get("/size", params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _restricted(categories: list[str]) -> dict[str, str]:
    return _bearer(
        _make_service_token(
            get_settings().database_url, scopes=["read"], access_level="user", allowed_modules=["docs"],
            module_scopes={"docs": {"categories": categories}},
        )
    )


def _hidden_category(client, root_headers) -> str:
    slug = f"test-size-hidden-{uuid.uuid4().hex[:8]}"
    resp = client.post("/categories", json={"slug": slug, "name": "Hidden", "hidden": True}, headers=root_headers)
    assert resp.status_code == 201, resp.text
    return slug


def test_counts_active_archived_history_and_top(client, root_headers):
    cat = _make_category(client, root_headers)
    small = _make_document(client, root_headers, cat, title="Small", content="a" * 10)
    big = _make_document(client, root_headers, cat, title="Big", content="b" * 100)
    old = _make_document(client, root_headers, cat, title="Old", content="c" * 1000)
    resp = client.patch(
        f"/documents/{small['id']}", json={"title": "Small", "content": "d" * 25, "category": cat}, headers=root_headers
    )
    assert resp.status_code == 200, resp.text
    assert client.post(f"/documents/{old['id']}/archive", headers=root_headers).status_code == 200

    body = _size(client, root_headers, category=cat)
    totals = {"documents": 2, "chars": 125, "archived_documents": 1, "archived_chars": 1000, "history_chars": 10}
    assert body["categories"] == [{"category": cat, **totals}]
    assert body["totals"] == totals
    # archived documents are not in the ranking
    assert body["top"] == [
        {"category": cat, "slug": big["slug"], "title": "Big", "size_chars": 100},
        {"category": cat, "slug": small["slug"], "title": "Small", "size_chars": 25},
    ]
    assert [d["title"] for d in _size(client, root_headers, category=cat, top=1)["top"]] == ["Big"]


def test_top_is_bounded(client, root_headers):
    for top in (0, 51):
        assert client.get("/size", params={"top": top}, headers=root_headers).status_code == 422


def test_restricted_token_sees_only_its_categories(client, root_headers):
    allowed = _make_category(client, root_headers)
    other = _make_category(client, root_headers)
    hidden = _hidden_category(client, root_headers)
    _make_document(client, root_headers, allowed, content="x" * 7)
    _make_document(client, root_headers, other, content="y" * 9000)
    _make_document(client, root_headers, hidden, content="h" * 8000)
    headers = _restricted([allowed, hidden])

    body = _size(client, headers, top=50)
    assert [c["category"] for c in body["categories"]] == [allowed]
    assert body["totals"]["chars"] == 7
    assert [d["category"] for d in body["top"]] == [allowed]
    assert client.get("/size", params={"category": other}, headers=headers).status_code == 403
    # a hidden category is reachable by its exact slug, like in the listing
    assert _size(client, headers, category=hidden)["totals"]["chars"] == 8000


def test_hidden_category_is_left_out_unless_named(client, root_headers):
    hidden = _hidden_category(client, root_headers)
    _make_document(client, root_headers, hidden, content="h" * 50_000)

    body = _size(client, root_headers, top=50)
    assert hidden not in [c["category"] for c in body["categories"]]
    assert hidden not in [d["category"] for d in body["top"]]
    assert _size(client, root_headers, category=hidden)["totals"]["chars"] == 50_000


def test_user_does_not_see_the_size_of_other_peoples_documents(client, root_headers):
    dsn = get_settings().database_url
    cat = _make_category(client, root_headers)
    owner, owner_id = _make_user_token(dsn, access_level="user", scopes=["read", "write"], allowed_modules=["docs"])
    stranger, _ = _make_user_token(dsn, access_level="user", scopes=["read"], allowed_modules=["docs"])
    doc = _make_document(client, _bearer(owner), cat, title="Private title", content="p" * 30)
    resp = client.patch(
        f"/documents/{doc['id']}", json={"title": "Private title", "content": "p" * 40, "category": cat},
        headers=_bearer(owner),
    )
    assert resp.status_code == 200, resp.text

    mine = _size(client, _bearer(owner), category=cat)["totals"]
    assert (mine["chars"], mine["history_chars"]) == (40, 30)
    empty = {"documents": 0, "chars": 0, "archived_documents": 0, "archived_chars": 0, "history_chars": 0}
    assert _size(client, _bearer(stranger), category=cat) == {"categories": [], "totals": empty, "top": []}
    everything = _size(client, _bearer(stranger), top=50)
    assert everything["totals"] == empty and everything["top"] == []

    # an owner-level groupmate does see it
    group = _make_group(dsn, allowed_modules=["docs"])
    boss, boss_id = _make_user_token(dsn, access_level="owner", scopes=["read"])
    _join_group(dsn, user_id=owner_id, group_id=group)
    _join_group(dsn, user_id=boss_id, group_id=group)
    assert _size(client, _bearer(boss), category=cat)["totals"]["chars"] == 40


def test_needs_auth_and_read_scope(client):
    assert client.get("/size").status_code == 401
    token = _make_service_token(get_settings().database_url, scopes=["write"], access_level="user", allowed_modules=["docs"])
    assert client.get("/size", headers=_bearer(token)).status_code == 403
