"""Ownership gate on by-id document routes and on aggregates: a document the caller does
not own must behave exactly like one that does not exist."""

from __future__ import annotations

import uuid

import pytest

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

CONTENT = "# Title\n\n## Part\n\nsecret text"


def _user(*, categories: list[str] | None = None) -> tuple[dict[str, str], uuid.UUID]:
    token, user_id = _make_user_token(
        get_settings().database_url,
        access_level="user",
        scopes=["read", "write"],
        allowed_modules=["docs"],
        module_scopes={"docs": {"categories": categories}} if categories is not None else None,
    )
    return {"Authorization": f"Bearer {token}"}, user_id


def _requests(category: str) -> dict[str, tuple[str, str, dict]]:
    replace = {"title": "stolen", "content": "## Part\n\nstolen", "category": category}
    section = {"heading": "Part", "operation": "replace", "body": "stolen"}
    missing_section = {"heading": "Nope", "operation": "replace", "body": "x"}
    return {
        "versions": ("GET", "/documents/{id}/versions", {}),
        "one version": ("GET", "/documents/{id}/versions?version=1&view=summary", {}),
        "replace": ("PATCH", "/documents/{id}", {"json": replace}),
        "section": ("PATCH", "/documents/{id}/section", {"json": section}),
        "missing section": ("PATCH", "/documents/{id}/section", {"json": missing_section}),
        "archive": ("POST", "/documents/{id}/archive", {}),
        "unarchive": ("POST", "/documents/{id}/unarchive", {}),
        "delete": ("DELETE", "/documents/{id}", {}),
    }


@pytest.mark.parametrize("name", list(_requests("x")))
@pytest.mark.parametrize("restricted", [False, True], ids=["all-categories", "other-category"])
def test_foreign_document_is_indistinguishable_from_missing(client, root_headers, name, restricted):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    # With `restricted`, the intruder cannot see the category either: the answer must
    # still be "not found", not a 403 naming the category of someone else's document.
    intruder, _ = _user(categories=[_make_category(client, root_headers)] if restricted else None)
    doc = _make_document(client, owner, category, content=CONTENT, slug=f"doc-{uuid.uuid4().hex[:8]}")

    method, path, kwargs = _requests(category)[name]
    foreign = client.request(method, path.format(id=doc["id"]), headers=intruder, **kwargs)
    missing = client.request(method, path.format(id=uuid.uuid4()), headers=intruder, **kwargs)

    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json())
    assert foreign.status_code == 404
    after = client.get(f"/documents/{category}/{doc['slug']}", headers=owner).json()
    assert (after["content"], after["status"]) == (CONTENT, "active")


def test_owner_group_and_root_keep_access(client, root_headers):
    dsn = get_settings().database_url
    category = _make_category(client, root_headers)
    group_id = _make_group(dsn, allowed_modules=["docs"])
    author, author_id = _user()
    _join_group(dsn, user_id=author_id, group_id=group_id)
    lead_token, lead_id = _make_user_token(dsn, access_level="owner", scopes=["read", "write"])
    _join_group(dsn, user_id=lead_id, group_id=group_id)
    lead = {"Authorization": f"Bearer {lead_token}"}

    for headers in (author, lead, root_headers):
        doc = _make_document(client, author, category, content=CONTENT, slug=f"doc-{uuid.uuid4().hex[:8]}")
        for name, (method, path, kwargs) in _requests(category).items():
            if name in ("one version", "missing section"):
                continue
            resp = client.request(method, path.format(id=doc["id"]), headers=headers, **kwargs)
            assert resp.status_code == 200, f"{name}: {resp.text}"


def test_stats_counts_only_visible_documents_and_versions(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user(categories=[category])
    other, _ = _user(categories=[category])
    unrestricted, _ = _user()
    doc = _make_document(client, owner, category, content=CONTENT, slug=f"doc-{uuid.uuid4().hex[:8]}")
    client.post(f"/documents/{doc['id']}/archive", headers=owner)
    body = {"heading": "Part", "operation": "append", "body": "more"}
    assert client.patch(f"/documents/{doc['id']}/section", json=body, headers=owner).status_code == 200

    def counts(headers):
        stats = client.get("/stats", headers=headers).json()
        return stats["documents"], stats["versions"]

    assert counts(owner) == (1, 1)
    assert counts(other) == (0, 0)
    assert counts(unrestricted) == (0, 0)
    assert counts(root_headers)[0] >= 1


def test_search_fallback_only_sees_the_callers_documents(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user()
    foreign = _make_document(client, owner, category, content="alcachofa morada", slug=f"doc-{uuid.uuid4().hex[:8]}")

    def ids(headers, path="/documents"):
        body = client.get(path, params={"category": category, "q": "alcachofa morada"}, headers=headers).json()
        return [d["id"] for d in (body["items"] if "items" in body else body)]

    assert ids(owner) == [foreign["id"]]
    assert ids(intruder) == ids(intruder, "/documents/browse") == []
    # Someone else's complete match must not stop the caller's partial one from showing up.
    own = _make_document(client, intruder, category, content="alcachofa", slug=f"doc-{uuid.uuid4().hex[:8]}")
    assert ids(intruder) == ids(intruder, "/documents/browse") == [own["id"]]
