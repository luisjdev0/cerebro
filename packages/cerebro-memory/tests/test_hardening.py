"""Scope narrowing, connection use of metadata edits, credential filter cost and write limits."""

from __future__ import annotations

import asyncio
import time

import asyncpg
import httpx
import pytest

from cerebro_memory.api import create_app
from cerebro_memory.auth import _narrow_module_scopes
from cerebro_memory.config import get_settings
from cerebro_memory.security import find_credential_leak

from .test_auth import (  # noqa: F401
    _create_user_token,
    _do_create_group,
    _do_set_group_scopes,
    _make_context,
    _run_sql,
    client,
    root_headers,
)

# --------------------------------------------------------------------------- token narrowing


@pytest.mark.parametrize(
    "base,token,expected",
    [
        ({}, {"memory": {"contexts": ["a"]}}, ["a"]),  # the group grants the whole module
        ({"memory": {"contexts": ["a", "b"]}}, {"memory": {"contexts": ["b", "c"]}}, ["b"]),
        ({"memory": {"contexts": ["a"]}}, {"memory": {"contexts": None}}, ["a"]),
        ({"memory": {"contexts": ["a"]}}, {}, ["a"]),
    ],
)
def test_narrowing_never_widens_and_is_never_dropped(base, token, expected):
    assert _narrow_module_scopes(base, token)["memory"]["contexts"] == expected


def test_owner_token_is_narrowed_when_the_group_grants_the_whole_module(client, root_headers):
    inside, outside = _make_context(client, root_headers), _make_context(client, root_headers)
    group_id = _run_sql(_do_create_group)
    _run_sql(_do_set_group_scopes, group_id, allowed_modules=["memory"], module_scopes=None)
    token, _ = _create_user_token(access_level="owner", scopes=["read", "write"], group_id=group_id, contexts=[inside])
    headers = {"Authorization": f"Bearer {token}"}

    assert [c["slug"] for c in client.get("/contexts", headers=headers).json()] == [inside]
    r = client.post("/memories", headers=headers, json={"content": "x", "context": outside, "type": "semantic"})
    assert r.status_code == 403, r.text


# --------------------------------------------------------------------------- connection pool


def test_metadata_edit_needs_a_single_pool_connection(client, root_headers):
    slug = _make_context(client, root_headers)
    memory = client.post(
        "/memories", headers=root_headers, json={"content": "pool check", "context": slug, "type": "semantic"}
    ).json()

    async def run() -> int:
        app = create_app(get_settings())
        async with app.router.lifespan_context(app):
            pool = app.state.pool
            held = [await pool.acquire() for _ in range(pool.get_max_size() - 1)]
            try:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                    request = http.patch(f"/memories/{memory['id']}", headers=root_headers, json={"importance": 0.9})
                    return (await asyncio.wait_for(request, 10)).status_code
            finally:
                for conn in held:
                    await pool.release(conn)

    assert asyncio.run(run()) == 200


# --------------------------------------------------------------------------- credential filter


@pytest.mark.parametrize(
    "text",
    [
        "postgresql://user:hunter2@db.internal:5432/app",
        "see amqp+ssl://svc:p4ss@rabbit/vhost please",
        "(redis://u:p@host)",
        "x" * 80 + "://user:pw@host",
    ],
)
def test_connection_strings_are_still_detected(text):
    assert find_credential_leak(text).name == "connection_string_with_password"


@pytest.mark.parametrize("unit", ["a.", "a-", "a://b:", "://a:b", "http://", "password ", "sk-"])
def test_credential_filter_is_fast_on_repetitive_text(unit):
    text = unit * (80_000 // len(unit))
    start = time.perf_counter()
    find_credential_leak(text)
    assert time.perf_counter() - start < 1.0


# --------------------------------------------------------------------------- write limits


def test_content_and_title_are_limited_on_create_and_update(client, root_headers):
    slug = _make_context(client, root_headers)
    base = {"context": slug, "type": "semantic"}
    at_limit = client.post("/memories", headers=root_headers, json={**base, "content": "a" * 20_000, "title": "t" * 500})
    assert at_limit.status_code == 201, at_limit.text
    url = f"/memories/{at_limit.json()['id']}"

    for too_long in ({"content": "a" * 20_001}, {"content": "ok", "title": "t" * 501}):
        assert client.post("/memories", headers=root_headers, json={**base, **too_long}).status_code == 422
    for change in ({"content": "a" * 20_001}, {"title": "t" * 501}):
        assert client.patch(url, headers=root_headers, json=change).status_code == 422


def test_an_existing_memory_over_the_limit_stays_readable(client, root_headers):
    slug = _make_context(client, root_headers)
    memory = client.post("/memories", headers=root_headers, json={"content": "small", "context": slug, "type": "semantic"}).json()

    async def grow() -> None:
        conn = await asyncpg.connect(dsn=get_settings().database_url)
        try:
            await conn.execute(
                "UPDATE cerebro_memory.memories SET content = $2 WHERE id = $1", memory["id"], "b" * 30_000
            )
        finally:
            await conn.close()

    asyncio.run(grow())
    listed = client.get(f"/memories?context={slug}", headers=root_headers)
    assert listed.status_code == 200 and len(listed.json()["items"][0]["content"]) == 30_000
    assert client.patch(f"/memories/{memory['id']}", headers=root_headers, json={"importance": 0.2}).status_code == 200
