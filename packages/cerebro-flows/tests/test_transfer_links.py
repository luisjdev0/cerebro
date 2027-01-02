"""Temporary export and import links of flow categories (the rules are tested in cerebro-docs;
here, that flows has them too)."""

from __future__ import annotations

import asyncio
import uuid

import asyncpg

from cerebro_flows.config import get_settings

from .test_category_transfer import _category, _code, _slug
from .test_flows import _make_flow, auth_headers, client  # noqa: F401 - fixtures
from .test_ownership import _user


def test_links_are_single_use_and_checked_again(client, auth_headers):
    category, code = _category(client, auth_headers)
    _make_flow(client, auth_headers, category, code=f"{code}-1")
    link = client.post(f"/categories/{category}/export-link", headers=auth_headers).json()["path"]
    data = client.get(link)
    assert data.status_code == 200, data.text
    assert client.get(link).status_code == 404

    target, other = _slug(), _code()
    link = client.post("/categories/import-link", json={"slug": target, "code": other}, headers=auth_headers).json()["path"]
    done = client.put(link, content=data.content)
    assert done.status_code == 200, done.text
    assert done.json()["items"][0]["code"] == f"{other}-1"
    assert client.put(link, content=data.content).status_code == 404


def test_a_revoked_callers_link_is_dead(client, auth_headers):
    category, _ = _category(client, auth_headers)
    headers = _user()
    link = client.post("/categories/import-link", json={"slug": category}, headers=headers).json()["path"]

    async def revoke() -> None:
        conn = await asyncpg.connect(dsn=get_settings().database_url)
        try:
            await conn.execute(
                "UPDATE cerebro_auth.api_tokens SET revoked_at = now() WHERE token_hash = "
                "encode(sha256($1::bytea), 'hex')",
                headers["Authorization"].removeprefix("Bearer ").encode(),
            )
        finally:
            await conn.close()

    asyncio.run(revoke())
    assert client.put(link, content=b"x").status_code == 404
