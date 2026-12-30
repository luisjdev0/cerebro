"""Archived contexts leave listings, searches and automatic scoping, stay readable by id and by
name, take no new or edited memories, and only their creator or an admin can archive them."""

from __future__ import annotations

import uuid

from .test_auth import _make_context, _make_memory, client, root_headers  # noqa: F401 - fixtures
from .test_user_access import _person


def _slugs(client, headers, **params) -> set[str]:
    return {c["slug"] for c in client.get("/contexts", headers=headers, params=params).json()}


def _ids(client, headers, path: str, **params) -> set[str]:
    body = client.get(path, headers=headers, params=params).json()
    return {i["id"] for i in body.get("results", body.get("items"))}


def test_archived_context_leaves_current_views_and_can_be_restored(client, root_headers):
    slug, other = _make_context(client, root_headers), _make_context(client, root_headers)
    word = f"quokka{uuid.uuid4().hex[:6]}"
    memory = _make_memory(client, root_headers, slug, f"{word} decided", "decision")
    linked = _make_memory(client, root_headers, other, "elsewhere", "semantic")
    edge = client.post(f"/memories/{linked}/edges", json={"to_memory": memory, "relation": "relates_to"}, headers=root_headers)
    assert edge.status_code == 201, edge.text

    archived = client.post(f"/contexts/{slug}/archive", headers=root_headers)
    assert archived.status_code == 200 and archived.json()["archived_at"]
    # Again keeps the date.
    again = client.post(f"/contexts/{slug}/archive", headers=root_headers).json()
    assert again["archived_at"] == archived.json()["archived_at"]

    assert slug not in _slugs(client, root_headers)
    assert slug in _slugs(client, root_headers, include_archived=True)
    for path in ("/memories", "/timeline"):
        assert memory not in _ids(client, root_headers, path, limit=100)
        assert memory in _ids(client, root_headers, path, context=slug)
        assert memory in _ids(client, root_headers, path, include_archived=True, limit=100)
    assert memory not in _ids(client, root_headers, "/memories/search", q=word, scope="all", limit=50)
    assert memory in _ids(client, root_headers, "/memories/search", q=word, context=slug)
    auto = client.get("/memories/search", headers=root_headers, params={"q": f"{slug} {word}"}).json()
    decision = auto["scope_decision"]
    assert decision["context"] != slug
    assert slug not in {c["slug"] for c in decision.get("candidates") or []}
    expanded = client.get(
        "/memories/search", headers=root_headers, params={"q": "elsewhere", "context": other, "expand": True}
    ).json()
    assert memory not in {r["memory"]["id"] for r in expanded["related"]}

    for path in ("/stats", "/size"):
        key = "memories_by_context" if path == "/stats" else "contexts"
        current = client.get(path, headers=root_headers).json()[key]
        assert slug not in {row["context"] for row in current}
        every = client.get(path, headers=root_headers, params={"include_archived": True}).json()[key]
        assert slug in {row["context"] for row in every}

    # Still readable by id, its relations included.
    assert client.get(f"/memories/{memory}", headers=root_headers).status_code == 200
    assert client.get(f"/memories/{memory}/related", headers=root_headers).status_code == 200

    refused = [
        client.post("/memories", json={"content": "new", "context": slug, "type": "semantic"}, headers=root_headers),
        client.patch(f"/memories/{memory}", json={"content": "edited"}, headers=root_headers),
        client.patch(f"/memories/{memory}", json={"importance": 0.9}, headers=root_headers),
        client.post(f"/memories/{memory}/edges", json={"to_memory": linked, "relation": "follows"}, headers=root_headers),
    ]
    for response in refused:
        assert response.status_code == 409 and "archived" in response.json()["detail"], response.text

    assert client.post(f"/contexts/{slug}/unarchive", headers=root_headers).json()["archived_at"] is None
    assert slug in _slugs(client, root_headers)
    assert client.patch(f"/memories/{memory}", json={"importance": 0.9}, headers=root_headers).status_code == 200


def test_only_the_creator_or_an_admin_archives(client, root_headers):
    creator, _ = _person()
    other, _ = _person()
    slug = f"mine-{uuid.uuid4().hex[:8]}"
    created = client.post("/contexts", json={"slug": slug, "name": slug, "kind": "project"}, headers=creator)
    assert created.status_code == 201, created.text
    assert client.post(f"/contexts/{slug}/archive", headers=other).status_code == 403
    assert client.post(f"/contexts/{slug}/archive", headers=creator).status_code == 200
    assert client.post(f"/contexts/{slug}/unarchive", headers=other).status_code == 403
    assert client.post(f"/contexts/{slug}/unarchive", headers=root_headers).status_code == 200
    assert client.post("/contexts/no-such-context/archive", headers=root_headers).status_code == 404
