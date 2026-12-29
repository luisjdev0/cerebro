"""`GET /size`: character counts of flow YAML per category and the largest flows, with the
same visibility as `GET /flows`."""

from __future__ import annotations

import asyncio
import uuid

from cerebro_flows.config import get_settings

from .cerebro_auth_helpers import insert_token, insert_user
from .test_auth import client, root_headers  # noqa: F401 - fixtures


def _yaml(category: str, name: str, padding: int = 0) -> str:
    return (
        f"metadata:\n  name: {name}\n  category: {category}\nentry: a\nprocedure:\n  - id: a\n    type: task\n"
        f"    description: hi{'x' * padding}\n    terminal: true\n"
    )


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _category(client, headers) -> str:
    slug = f"size-{uuid.uuid4().hex[:8]}"
    body = {"slug": slug, "code": f"S{uuid.uuid4().hex[:6].upper()}", "name": slug}
    resp = client.post("/categories", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return slug


def _flow(client, headers, category: str, yaml_content: str) -> str:
    resp = client.post("/flows", json={"category": category, "yaml_content": yaml_content}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["code"]


def _size(client, headers, **params):
    resp = client.get("/size", params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _token(*, user: bool, scopes=("read", "write"), categories: list[str] | None = None) -> str:
    dsn = get_settings().database_url

    async def setup():
        user_id = await insert_user(dsn, access_level="user") if user else None
        return await insert_token(
            dsn, name=f"size-{uuid.uuid4().hex[:8]}", user_id=user_id, scopes=scopes,
            access_level=None if user else "user", allowed_modules=["flows"],
            module_scopes={"flows": {"categories": categories}} if categories is not None else None,
        )

    return asyncio.run(setup())


def test_counts_current_and_older_versions_and_top(client, root_headers):
    cat = _category(client, root_headers)
    first, second = _yaml(cat, "small"), _yaml(cat, "small", 5)
    big = _yaml(cat, "big", 500)
    small_code = _flow(client, root_headers, cat, first)
    big_code = _flow(client, root_headers, cat, big)
    resp = client.patch(f"/flows/{small_code}", json={"yaml_content": second}, headers=root_headers)
    assert resp.status_code == 200, resp.text

    body = _size(client, root_headers, category=cat)
    totals = {"flows": 2, "chars": len(second) + len(big), "history_chars": len(first)}
    assert body["categories"] == [{"category": cat, **totals}]
    assert body["totals"] == totals
    assert body["top"] == [
        {"code": big_code, "name": "big", "size_chars": len(big)},
        {"code": small_code, "name": "small", "size_chars": len(second)},
    ]
    assert [f["code"] for f in _size(client, root_headers, category=cat, top=1)["top"]] == [big_code]
    assert client.get("/size", params={"top": 51}, headers=root_headers).status_code == 422


def test_restricted_token_sees_only_its_categories(client, root_headers):
    allowed, other = _category(client, root_headers), _category(client, root_headers)
    code = _flow(client, root_headers, allowed, _yaml(allowed, "mine"))
    _flow(client, root_headers, other, _yaml(other, "theirs", 900))
    headers = _bearer(_token(user=False, categories=[allowed]))

    body = _size(client, headers, top=50)
    assert [c["category"] for c in body["categories"]] == [allowed]
    assert [f["code"] for f in body["top"]] == [code]
    assert client.get("/size", params={"category": other}, headers=headers).status_code == 403


def test_user_does_not_see_the_size_of_other_peoples_flows(client, root_headers):
    cat = _category(client, root_headers)
    owner, stranger = _bearer(_token(user=True)), _bearer(_token(user=True))
    _flow(client, owner, cat, _yaml(cat, "private"))

    assert _size(client, owner, category=cat)["totals"]["flows"] == 1
    empty = {"flows": 0, "chars": 0, "history_chars": 0}
    assert _size(client, stranger, category=cat) == {"categories": [], "totals": empty, "top": []}
    everything = _size(client, stranger, top=50)
    assert everything["totals"] == empty and everything["top"] == []


def test_needs_auth_and_read_scope(client):
    assert client.get("/size").status_code == 401
    assert client.get("/size", headers=_bearer(_token(user=False, scopes=["write"]))).status_code == 403
