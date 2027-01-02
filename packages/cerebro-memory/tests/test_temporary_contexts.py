"""Exact expiry dates, and temporary contexts: past its expiry a context counts as archived since
that moment, with nothing deleted and nothing scheduled; restoring it makes it permanent."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from .test_auth import _make_context, _make_memory, _run_sql, client, root_headers  # noqa: F401 - fixtures
from .test_user_access import _person


def _in(**delta) -> str:
    return (datetime.now(timezone.utc) + timedelta(**delta)).replace(microsecond=0).isoformat()


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _expire_context(conn, slug):
    await conn.execute(
        "UPDATE cerebro_memory.contexts SET expires_at = now() - interval '1 minute' WHERE slug = $1", slug
    )


def _temporary(client, headers, **expiry) -> dict:
    slug = f"temp-{uuid.uuid4().hex[:8]}"
    response = client.post("/contexts", json={"slug": slug, "name": slug, "kind": "project", **expiry}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _context(client, headers, slug: str) -> dict:
    listed = client.get("/contexts", headers=headers, params={"include_archived": True}).json()
    return next(c for c in listed if c["slug"] == slug)


def _ids(client, headers, path: str, **params) -> set[str]:
    body = client.get(path, headers=headers, params=params).json()
    return {i["id"] for i in body.get("results", body.get("items"))}


def test_memory_takes_an_exact_expiry(client, root_headers):
    slug = _make_context(client, root_headers)
    at = _in(days=2)
    body = {"content": "until then", "context": slug, "type": "semantic", "expires_at": at}
    created = client.post("/memories", json=body, headers=root_headers)
    assert created.status_code == 201, created.text
    memory = created.json()
    assert _when(memory["expires_at"]) == _when(at)

    # Another offset is the same moment; an edit of the content keeps it.
    later = (datetime.now(timezone(timedelta(hours=-6))) + timedelta(days=5)).replace(microsecond=0).isoformat()
    moved = client.patch(f"/memories/{memory['id']}", json={"expires_at": later}, headers=root_headers).json()
    assert _when(moved["expires_at"]) == _when(later)
    edited = client.patch(f"/memories/{memory['id']}", json={"content": "v2"}, headers=root_headers).json()
    assert edited["expires_at"] == moved["expires_at"]
    both = client.patch(f"/memories/{edited['id']}", json={"content": "v3", "expires_at": at}, headers=root_headers).json()
    assert _when(both["expires_at"]) == _when(at)
    kept = client.patch(f"/memories/{both['id']}", json={"expires_at": None}, headers=root_headers)
    assert kept.status_code == 200 and kept.json()["expires_at"] is None, kept.text


def test_bad_expiries_are_refused(client, root_headers):
    slug = _make_context(client, root_headers)
    memory = _make_memory(client, root_headers, slug, "plain")
    naive = (datetime.now(timezone.utc) + timedelta(days=1)).replace(tzinfo=None).isoformat()
    bad = [
        {"expires_at": _in(minutes=-1)},
        {"expires_at": naive},
        {"expires_at": _in(days=4000)},
        {"expires_at": _in(days=1), "expires_in_days": 1},
    ]
    for extra in bad:
        responses = [
            client.post("/memories", json={"content": "x", "context": slug, "type": "semantic", **extra}, headers=root_headers),
            client.patch(f"/memories/{memory}", json=extra, headers=root_headers),
            client.post("/contexts", json={"slug": f"no-{uuid.uuid4().hex[:8]}", "name": "n", "kind": "k", **extra}, headers=root_headers),
            client.patch(f"/contexts/{slug}", json=extra, headers=root_headers),
        ]
        assert [r.status_code for r in responses] == [422] * 4, (extra, [r.text for r in responses])
    short = {"content": "x", "context": slug, "type": "semantic", "expires_at": _in(days=1), "short_term": True}
    assert client.post("/memories", json=short, headers=root_headers).status_code == 422


def test_expired_context_behaves_as_archived(client, root_headers):
    created = _temporary(client, root_headers, expires_in_days=3)
    slug, other = created["slug"], _make_context(client, root_headers)
    assert created["expires_at"] and created["archived_at"] is None
    word = f"dingo{uuid.uuid4().hex[:6]}"
    memory = _make_memory(client, root_headers, slug, f"{word} decided", "decision")
    linked = _make_memory(client, root_headers, other, "nearby", "semantic")
    edge = client.post(f"/memories/{linked}/edges", json={"to_memory": memory, "relation": "relates_to"}, headers=root_headers)
    assert edge.status_code == 201, edge.text
    today = datetime.now(timezone.utc).date().isoformat()

    def activity() -> int:
        days = client.get("/activity", headers=root_headers).json()["days"]
        return next((d["created"] for d in days if d["date"] == today), 0)

    before = activity()
    _run_sql(_expire_context, slug)

    listed = _context(client, root_headers, slug)
    assert listed["archived_at"] == listed["expires_at"] is not None
    assert slug not in {c["slug"] for c in client.get("/contexts", headers=root_headers).json()}
    for path in ("/memories", "/timeline"):
        assert memory not in _ids(client, root_headers, path, limit=100)
        assert memory in _ids(client, root_headers, path, context=slug)
        assert memory in _ids(client, root_headers, path, include_archived=True, limit=100)
    assert memory not in _ids(client, root_headers, "/memories/search", q=word, scope="all", limit=50)
    assert memory in _ids(client, root_headers, "/memories/search", q=word, context=slug)
    decision = client.get("/memories/search", headers=root_headers, params={"q": f"{slug} {word}"}).json()["scope_decision"]
    assert decision["context"] != slug
    assert slug not in {c["slug"] for c in decision.get("candidates") or []}
    expanded = client.get(
        "/memories/search", headers=root_headers, params={"q": "nearby", "context": other, "expand": True}
    ).json()
    assert memory not in {r["memory"]["id"] for r in expanded["related"]}
    for path, key in (("/stats", "memories_by_context"), ("/size", "contexts")):
        assert slug not in {r["context"] for r in client.get(path, headers=root_headers).json()[key]}
        every = client.get(path, headers=root_headers, params={"include_archived": True}).json()[key]
        assert slug in {r["context"] for r in every}
    assert activity() == before - 1
    assert client.get(f"/memories/{memory}", headers=root_headers).status_code == 200

    summaries = [{"content": "s", "type": "semantic", "replaces": [memory]}]
    refused = [
        client.post("/memories", json={"content": "new", "context": slug, "type": "semantic"}, headers=root_headers),
        client.patch(f"/memories/{memory}", json={"content": "edited"}, headers=root_headers),
        client.patch(f"/memories/{memory}", json={"expires_in_days": 2}, headers=root_headers),
        client.post(f"/memories/{memory}/edges", json={"to_memory": linked, "relation": "follows"}, headers=root_headers),
        client.get(f"/contexts/{slug}/compaction", headers=root_headers),
        client.post(f"/contexts/{slug}/compaction", json={"summaries": summaries}, headers=root_headers),
    ]
    for response in refused:
        assert response.status_code == 409 and "archived" in response.json()["detail"], response.text

    # Archiving what already expired keeps the expiry as its date; restoring makes it permanent.
    again = client.post(f"/contexts/{slug}/archive", headers=root_headers).json()
    assert again["archived_at"] == listed["expires_at"]
    restored = client.post(f"/contexts/{slug}/unarchive", headers=root_headers).json()
    assert restored["archived_at"] is None and restored["expires_at"] is None
    assert memory in _ids(client, root_headers, "/memories", context=slug)
    assert client.patch(f"/memories/{memory}", json={"importance": 0.9}, headers=root_headers).status_code == 200


def test_context_expiry_can_be_changed_and_cleared(client, root_headers):
    at = _in(days=2)
    created = _temporary(client, root_headers, expires_at=at)
    slug = created["slug"]
    assert _when(created["expires_at"]) == _when(at)
    assert client.patch(f"/contexts/{slug}", json={"name": "renamed"}, headers=root_headers).json()["expires_at"] == created["expires_at"]
    longer = client.patch(f"/contexts/{slug}", json={"expires_in_days": 30}, headers=root_headers).json()
    assert _when(longer["expires_at"]) > _when(at)

    # Archived by hand before it expires: restoring keeps the expiry still ahead.
    archived = client.post(f"/contexts/{slug}/archive", headers=root_headers).json()
    assert _when(archived["archived_at"]) <= datetime.now(timezone.utc)
    assert client.post(f"/contexts/{slug}/unarchive", headers=root_headers).json()["expires_at"] == longer["expires_at"]

    # A new expiry, or none, brings an expired context back.
    _run_sql(_expire_context, slug)
    revived = client.patch(f"/contexts/{slug}", json={"expires_at": None}, headers=root_headers).json()
    assert revived["expires_at"] is None and revived["archived_at"] is None


def test_only_the_creator_or_an_admin_sets_a_context_expiry(client, root_headers):
    creator, _ = _person()
    other, _ = _person()
    slug = _temporary(client, creator, expires_in_days=5)["slug"]
    for body in ({"expires_in_days": 9}, {"expires_at": None}, {"expires_at": _in(days=1)}):
        assert client.patch(f"/contexts/{slug}", json=body, headers=other).status_code == 403
    assert client.patch(f"/contexts/{slug}", json={"expires_in_days": 9}, headers=creator).status_code == 200
    _run_sql(_expire_context, slug)
    assert client.patch(f"/contexts/{slug}", json={"expires_at": None}, headers=other).status_code == 403
    assert client.post(f"/contexts/{slug}/unarchive", headers=other).status_code == 403
    assert client.post(f"/contexts/{slug}/unarchive", headers=creator).json()["expires_at"] is None
