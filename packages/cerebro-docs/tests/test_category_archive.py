"""An archived category and its documents leave listings and search, are still read by path and
by naming the category, take no new or edited documents, and only its creator or an admin can
archive it."""

from __future__ import annotations

import uuid

from .test_auth import _make_category, _make_document, client, root_headers  # noqa: F401 - fixtures
from .test_user_access import WRITES, _paths, _person, _write


def test_archived_category_leaves_current_views_and_can_be_restored(client, root_headers):
    category, other = _make_category(client, root_headers), _make_category(client, root_headers)
    word = f"quokka{uuid.uuid4().hex[:6]}"
    doc = _make_document(client, root_headers, category, content=f"## Part\n\n{word}")
    elsewhere = _make_document(client, root_headers, other, content="## Part\n\nx")

    archived = client.post(f"/categories/{category}/archive", headers=root_headers)
    assert archived.status_code == 200 and archived.json()["archived_at"]

    def slugs(**params):
        return {c["slug"] for c in client.get("/categories", headers=root_headers, params=params).json()}

    assert category not in slugs()
    assert category in slugs(include_archived=True)
    for path, params in (("/documents", {}), ("/documents", {"q": word}), ("/documents/browse", {})):
        assert doc["id"] not in _paths(client, root_headers, path, **params)
        assert doc["id"] in _paths(client, root_headers, path, category=category, **params)
        assert doc["id"] in _paths(client, root_headers, path, include_archived=True, **params)
    stats = client.get("/stats", headers=root_headers).json()
    assert category not in {row["slug"] for row in stats["documents_by_category"]}
    size = client.get("/size", headers=root_headers).json()
    assert category not in {row["category"] for row in size["categories"]}
    assert client.get(f"/documents/{category}/{doc['slug']}", headers=root_headers).status_code == 200

    refused = [
        client.post("/documents", json={"title": "n", "content": "n", "category": category}, headers=root_headers),
        *(_write(client, root_headers, name, doc["id"], category) for name in WRITES if name != "delete"),
        # Moving a document into it is creating inside it.
        _write(client, root_headers, "replace", elsewhere["id"], category),
    ]
    for response in refused:
        assert response.status_code == 409 and "archived" in response.json()["detail"], response.text

    assert client.post(f"/categories/{category}/unarchive", headers=root_headers).json()["archived_at"] is None
    assert doc["id"] in _paths(client, root_headers, "/documents")


def test_only_the_creator_or_an_admin_archives(client, root_headers):
    creator, _ = _person()
    other, _ = _person()
    slug = f"mine-{uuid.uuid4().hex[:8]}"
    created = client.post("/categories", json={"slug": slug, "name": slug}, headers=creator)
    assert created.status_code == 201, created.text
    assert client.post(f"/categories/{slug}/archive", headers=other).status_code == 403
    assert client.post(f"/categories/{slug}/archive", headers=creator).status_code == 200
    assert client.post(f"/categories/{slug}/unarchive", headers=root_headers).status_code == 200
