"""`GET /size`: character counts per context, with the same visibility as `GET /memories`."""

from __future__ import annotations

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _create_service_token,
    _create_user_token,
    _make_context,
    _make_memory,
    client,
    root_headers,
)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _size(client, headers, **params):
    resp = client.get("/size", params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_counts_active_and_inactive_chars(client, root_headers):
    slug = _make_context(client, root_headers)
    _make_memory(client, root_headers, slug, "a" * 10)
    replaced = _make_memory(client, root_headers, slug, "b" * 20)
    forgotten = _make_memory(client, root_headers, slug, "c" * 40)
    resp = client.patch(f"/memories/{replaced}", json={"content": "d" * 5}, headers=root_headers)
    assert resp.status_code == 200, resp.text
    assert client.delete(f"/memories/{forgotten}", headers=root_headers).status_code == 200

    body = _size(client, root_headers, context=slug)
    assert body["contexts"] == [{"context": slug, "active_memories": 2, "active_chars": 15, "inactive_chars": 60}]
    assert body["totals"] == {"active_memories": 2, "active_chars": 15, "inactive_chars": 60}
    assert slug in [c["context"] for c in _size(client, root_headers)["contexts"]]


def test_restricted_token_sees_only_its_contexts(client, root_headers):
    allowed = _make_context(client, root_headers)
    other = _make_context(client, root_headers)
    _make_memory(client, root_headers, allowed, "x" * 7)
    _make_memory(client, root_headers, other, "y" * 900)
    headers = _bearer(_create_service_token(scopes=["read"], contexts=[allowed]))

    body = _size(client, headers)
    assert [c["context"] for c in body["contexts"]] == [allowed]
    assert body["totals"]["active_chars"] == 7
    assert client.get("/size", params={"context": other}, headers=headers).status_code == 403


def test_user_does_not_see_the_size_of_other_peoples_memories(client, root_headers):
    slug = _make_context(client, root_headers)
    owner, _ = _create_user_token(access_level="user", scopes=["read", "write"])
    stranger, _ = _create_user_token(access_level="user", scopes=["read"])
    _make_memory(client, _bearer(owner), slug, "z" * 30)
    _make_memory(client, root_headers, slug, "r" * 100)  # no owner

    assert _size(client, _bearer(owner), context=slug)["totals"]["active_chars"] == 30
    assert _size(client, _bearer(stranger), context=slug) == {
        "contexts": [],
        "totals": {"active_memories": 0, "active_chars": 0, "inactive_chars": 0},
    }
    assert slug not in [c["context"] for c in _size(client, _bearer(stranger))["contexts"]]


def test_needs_auth_module_and_read_scope(client):
    assert client.get("/size").status_code == 401
    assert client.get("/size", headers=_bearer(_create_service_token(scopes=["write"]))).status_code == 403
