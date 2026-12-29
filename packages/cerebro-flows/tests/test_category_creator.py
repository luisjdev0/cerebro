"""A flow category is modified only by the user who created it, or by an admin."""

from __future__ import annotations

import asyncio
import uuid

from cerebro_flows.config import get_settings

from .cerebro_auth_helpers import add_user_to_group, insert_group, insert_token, insert_user, set_group_scopes
from .test_flows import (  # noqa: F401 - `client`/`auth_headers` are fixtures
    _make_category,
    _make_flow,
    auth_headers,
    client,
)


def _person(level: str = "user", *, group: uuid.UUID | None = None, categories: list[str] | None = None):
    dsn = get_settings().database_url

    async def setup() -> str:
        user_id = await insert_user(dsn, access_level=level)
        if group is not None:
            await add_user_to_group(dsn, user_id, group)
        return await insert_token(
            dsn,
            name=f"cat-{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            allowed_modules=None if level == "owner" else ["flows"],
            module_scopes={"flows": {"categories": categories}} if categories is not None else None,
        )

    return {"Authorization": f"Bearer {asyncio.run(setup())}"}


def _group() -> uuid.UUID:
    dsn = get_settings().database_url

    async def setup() -> uuid.UUID:
        group_id = await insert_group(dsn)
        await set_group_scopes(dsn, group_id, allowed_modules=["flows"])
        return group_id

    return asyncio.run(setup())


def test_category_is_modified_only_by_its_creator_or_an_admin(client, auth_headers):
    group = _group()
    creator = _person(group=group)
    mate = _person("owner", group=group)
    stranger = _person()
    admin = _person("admin")
    slug = _make_category(client, creator)

    for headers in (mate, stranger):
        assert slug in [c["slug"] for c in client.get("/categories", headers=headers).json()]
        for body in ({"name": "changed"}, {"description": "changed"}, {"description": ""}):
            resp = client.patch(f"/categories/{slug}", json=body, headers=headers)
            assert resp.status_code == 403, resp.text
            assert resp.json()["detail"] == f"only the user who created category '{slug}', or an admin, can modify it"
        _make_flow(client, headers, slug)  # adding content is not modifying the category

    for headers in (creator, admin, auth_headers):
        resp = client.patch(f"/categories/{slug}", json={"name": "changed"}, headers=headers)
        assert resp.status_code == 200, resp.text
    assert client.delete(f"/categories/{slug}?force=true", headers=creator).status_code == 403


def test_category_without_a_creator_is_admin_only(client, auth_headers):
    slug = _make_category(client, auth_headers)
    assert client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person()).status_code == 403
    assert client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person("admin")).status_code == 200


def test_a_category_outside_the_scope_or_missing_keeps_its_answer(client, auth_headers):
    allowed = _make_category(client, auth_headers)
    slug = _make_category(client, auth_headers)
    resp = client.patch(f"/categories/{slug}", json={"name": "x"}, headers=_person(categories=[allowed]))
    assert resp.status_code == 403 and "is not allowed to access category" in resp.json()["detail"]
    assert client.patch("/categories/nope-nope", json={"name": "x"}, headers=_person()).status_code == 404
