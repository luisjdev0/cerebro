"""Short-term memories: once expired they leave current views but are not deleted, can be asked
for, and can be made permanent."""

from __future__ import annotations

import uuid

from .test_auth import _make_context, _make_memory, _run_sql, client, root_headers  # noqa: F401 - fixtures


async def _expire(conn, memory_id):
    await conn.execute(
        "UPDATE cerebro_memory.memories SET expires_at = now() - interval '1 minute' WHERE id = $1", uuid.UUID(memory_id)
    )


def _create(client, headers, slug: str, content: str, **extra) -> dict:
    body = {"content": content, "context": slug, "type": "decision", **extra}
    resp = client.post("/memories", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ids(client, headers, path: str, **params) -> set[str]:
    body = client.get(path, headers=headers, params=params).json()
    if "related" in body and "results" not in body:
        return {n["memory"]["id"] for n in body["related"]}
    return {i["id"] for i in body.get("results", body.get("items"))}


def test_expired_memories_are_hidden_not_deleted(client, root_headers):
    slug = _make_context(client, root_headers)
    word = f"numbat{uuid.uuid4().hex[:6]}"
    assert _create(client, root_headers, slug, f"{word} permanent")["expires_at"] is None
    short = _create(client, root_headers, slug, f"{word} brief", short_term=True)
    assert short["expires_at"] > short["created_at"]
    other = _make_memory(client, root_headers, slug, "anchor")
    client.post(f"/memories/{other}/edges", json={"to_memory": short["id"], "relation": "relates_to"}, headers=root_headers)
    _run_sql(_expire, short["id"])

    views = [
        ("/memories", {"context": slug}),
        ("/memories/search", {"q": word, "context": slug}),
        ("/timeline", {"context": slug}),
        (f"/memories/{other}/related", {}),
    ]
    for path, params in views:
        assert short["id"] not in _ids(client, root_headers, path, **params), path
        assert short["id"] in _ids(client, root_headers, path, include_expired=True, **params), path
    assert client.get(f"/memories/{short['id']}", headers=root_headers).status_code == 200

    stats = client.get("/stats", headers=root_headers).json()["memories_by_context"]
    assert {r["status"]: r["count"] for r in stats if r["context"] == slug} == {"active": 2, "expired": 1}
    size = client.get("/size", headers=root_headers, params={"context": slug}).json()["contexts"][0]
    assert size["active_memories"] == 2 and size["inactive_chars"] == len(f"{word} brief")

    kept = client.patch(f"/memories/{short['id']}", json={"expires_in_days": None}, headers=root_headers)
    assert kept.status_code == 200 and kept.json()["expires_at"] is None, kept.text
    assert short["id"] in _ids(client, root_headers, "/memories", context=slug)


def test_new_versions_and_compaction_keep_expiry(client, root_headers):
    slug = _make_context(client, root_headers)
    a = _create(client, root_headers, slug, "brief a", expires_in_days=3)
    b = _create(client, root_headers, slug, "brief b", expires_in_days=30)
    edited = client.patch(f"/memories/{a['id']}", json={"content": "brief a2"}, headers=root_headers).json()
    assert edited["expires_at"] == a["expires_at"]

    def compact(ids):
        summaries = [{"content": f"sum {uuid.uuid4().hex}", "type": "semantic", "replaces": ids}]
        return client.post(f"/contexts/{slug}/compaction", json={"summaries": summaries}, headers=root_headers)

    done = compact([edited["id"], b["id"]]).json()
    summary = client.get(f"/memories/{done['summaries'][0]['id']}", headers=root_headers).json()
    assert summary["expires_at"] == b["expires_at"]
    permanent = _make_memory(client, root_headers, slug, "stays")
    mixed = compact([summary["id"], permanent]).json()
    assert client.get(f"/memories/{mixed['summaries'][0]['id']}", headers=root_headers).json()["expires_at"] is None

    gone = _create(client, root_headers, slug, "gone", short_term=True)
    _run_sql(_expire, gone["id"])
    batch = client.get(f"/contexts/{slug}/compaction", headers=root_headers).json()
    assert gone["id"] not in {i["id"] for i in batch["items"]}
    assert compact([gone["id"]]).status_code == 422
