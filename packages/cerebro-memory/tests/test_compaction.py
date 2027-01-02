"""Compaction: summaries written by the caller replace memories of one context in one step, only
what the caller may write, with a preview and an undo."""

from __future__ import annotations

import uuid

from .test_auth import _make_context, _make_memory, client, root_headers  # noqa: F401 - fixtures
from .test_user_access import _grant, _person


def _batch(client, headers, slug: str, **params) -> dict:
    resp = client.get(f"/contexts/{slug}/compaction", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _compact(client, headers, slug: str, *groups: list[str], **extra):
    summaries = [{"content": f"summary {uuid.uuid4().hex}", "type": "semantic", "replaces": ids} for ids in groups]
    return client.post(f"/contexts/{slug}/compaction", headers=headers, json={"summaries": summaries, **extra})


def _status(client, headers, memory_id: str) -> tuple[str, str | None]:
    body = client.get(f"/memories/{memory_id}", headers=headers).json()
    return body["status"], body["superseded_by"]


def test_preview_apply_and_undo(client, root_headers):
    slug = _make_context(client, root_headers)
    a, b, c = [_make_memory(client, root_headers, slug, f"fact {n}") for n in range(3)]
    batch = _batch(client, root_headers, slug)
    assert batch["total"] == 3 and [i["id"] for i in batch["items"]] == [a, b, c] and batch["next"] is None
    first = _batch(client, root_headers, slug, limit=2)
    assert first["next"] == b
    assert [i["id"] for i in _batch(client, root_headers, slug, limit=2, after=b)["items"]] == [c]

    preview = _compact(client, root_headers, slug, [a, b], dry_run=True).json()
    assert preview["compaction_id"] is None and preview["replaced"] == 2 and preview["summaries"][0]["id"] is None
    assert _status(client, root_headers, a) == ("active", None)

    done = _compact(client, root_headers, slug, [a, b]).json()
    summary = done["summaries"][0]["id"]
    assert _status(client, root_headers, a) == ("superseded", summary)
    assert {i["id"] for i in _batch(client, root_headers, slug)["items"]} == {c, summary}
    assert _batch(client, root_headers, slug)["compactions"][0]["replaced"] == 2
    related = client.get(f"/memories/{summary}/related", headers=root_headers).json()["related"]
    assert {n["memory"]["id"] for n in related} == {a, b}

    url = f"/contexts/{slug}/compaction/{done['compaction_id']}/undo"
    undone = client.post(url, headers=root_headers)
    assert undone.status_code == 200 and undone.json()["restored"] == 2, undone.text
    assert _status(client, root_headers, a) == ("active", None)
    assert _status(client, root_headers, summary)[0] == "archived"
    assert client.post(url, headers=root_headers).status_code == 409


def test_refusals_change_nothing(client, root_headers):
    slug, other = _make_context(client, root_headers), _make_context(client, root_headers)
    a, b = [_make_memory(client, root_headers, slug, f"fact {n}") for n in range(2)]
    outside = _make_memory(client, root_headers, other, "elsewhere")
    assert _compact(client, root_headers, slug, [a], [a]).status_code == 422
    assert _compact(client, root_headers, slug, [a, outside]).status_code == 422
    assert _compact(client, root_headers, slug, [a, str(uuid.uuid4())]).status_code == 404
    assert _status(client, root_headers, a) == ("active", None)

    done = _compact(client, root_headers, slug, [a]).json()
    assert _compact(client, root_headers, slug, [a, b]).status_code == 409
    client.delete(f"/memories/{done['summaries'][0]['id']}", headers=root_headers)
    url = f"/contexts/{slug}/compaction/{done['compaction_id']}/undo"
    assert client.post(url, headers=root_headers).status_code == 409

    client.post(f"/contexts/{slug}/archive", headers=root_headers)
    assert _compact(client, root_headers, slug, [b]).status_code == 409
    assert client.get(f"/contexts/{slug}/compaction", headers=root_headers).status_code == 409


def test_only_what_the_caller_may_write(client, root_headers):
    slug = _make_context(client, root_headers)
    theirs = _make_memory(client, root_headers, slug, "not yours")
    person, user_id = _person()
    mine = _make_memory(client, person, slug, "yours")
    assert [i["id"] for i in _batch(client, person, slug)["items"]] == [mine]
    assert _compact(client, person, slug, [theirs]).status_code == 404
    # Reading it through a shared context does not make it writable.
    _grant(user_id, [slug])
    assert _compact(client, person, slug, [mine, theirs]).status_code == 403
    assert [i["id"] for i in _batch(client, person, slug)["items"]] == [mine]
    # An admin is not scoped, but one summary cannot mix owners.
    assert _compact(client, root_headers, slug, [mine, theirs]).status_code == 422
    done = _compact(client, person, slug, [mine]).json()
    summary = done["summaries"][0]["id"]
    assert client.get(f"/memories/{summary}", headers=person).status_code == 200
    reader, _ = _person()
    url = f"/contexts/{slug}/compaction/{done['compaction_id']}/undo"
    assert client.post(url, headers=reader).status_code == 404
    assert client.post(url, headers=root_headers).status_code == 200


def test_read_what_a_compaction_did(client, root_headers):
    slug, other = _make_context(client, root_headers), _make_context(client, root_headers)
    a, b = [_make_memory(client, root_headers, slug, f"fact {n}") for n in range(2)]
    person, user_id = _person()
    done = _compact(client, root_headers, slug, [a, b]).json()
    url = f"/contexts/{slug}/compaction/{done['compaction_id']}"
    body = client.get(url, headers=root_headers).json()
    [summary] = body["summaries"]
    assert summary["id"] == done["summaries"][0]["id"] and [m["id"] for m in summary["replaces"]] == [a, b]
    assert summary["replaces"][0]["content"].startswith("fact") and summary["replaces"][0]["status"] == "superseded"
    assert client.get(f"/contexts/{other}/compaction/{done['compaction_id']}", headers=root_headers).status_code == 404
    # The read gate: nothing for someone else, and everything once a group names the context.
    assert client.get(url, headers=person).status_code == 404
    _grant(user_id, [slug])
    assert client.get(url, headers=person).status_code == 200
    client.post(f"{url}/undo", headers=root_headers)
    assert client.get(url, headers=root_headers).status_code == 409


def test_sort_by_expiry_leaves_permanent_ones_last(client, root_headers):
    slug = _make_context(client, root_headers)
    permanent = _make_memory(client, root_headers, slug, "stays")
    ids = {}
    for days in (30, 3):
        body = {"content": f"brief {days}", "context": slug, "type": "semantic", "expires_in_days": days}
        ids[days] = client.post("/memories", json=body, headers=root_headers).json()["id"]
    for order, expected in (("asc", [ids[3], ids[30], permanent]), ("desc", [ids[30], ids[3], permanent])):
        params = {"context": slug, "sort": "expires_at", "order": order}
        items = client.get("/memories", params=params, headers=root_headers).json()["items"]
        assert [i["id"] for i in items] == expected
