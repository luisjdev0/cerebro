"""Identities and data for the tests. Users, groups and tokens are inserted straight into
`cerebro_auth`: this service only reads that schema."""

from __future__ import annotations

import asyncio
import json
import uuid

import asyncpg
from cerebro_planner.auth import hash_token
from cerebro_planner.config import get_settings


def sql(query: str, *args, fetch: bool = False):
    async def run():
        conn = await asyncpg.connect(dsn=get_settings().database_url, timeout=8)
        try:
            return await (conn.fetch(query, *args) if fetch else conn.execute(query, *args))
        finally:
            await conn.close()

    return asyncio.run(run())


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def person(level: str = "user", *, scopes=("read", "write"), modules=None, projects=None) -> tuple[dict[str, str], uuid.UUID]:
    """A user with a token. By default shaped like a password session: no modules, no scopes."""
    user_id = uuid.uuid4()
    name = unique("person")
    sql("INSERT INTO cerebro_auth.users (id, name, access_level) VALUES ($1, $2, $3)", user_id, name, level)
    token = unique("tok") + uuid.uuid4().hex
    sql(
        "INSERT INTO cerebro_auth.api_tokens (token_hash, name, user_id, scopes, allowed_modules, module_scopes) "
        "VALUES ($1, $2, $3, $4, $5, $6)",
        hash_token(token),
        name,
        user_id,
        list(scopes),
        modules,
        json.dumps({"planner": {"projects": projects}} if projects is not None else {}),
    )
    return {"Authorization": f"Bearer {token}"}, user_id


def group(*user_ids: uuid.UUID, modules=("planner",), projects=None) -> uuid.UUID:
    group_id = uuid.uuid4()
    sql("INSERT INTO cerebro_auth.groups (id, slug, name) VALUES ($1, $2, $2)", group_id, unique("group"))
    sql(
        "INSERT INTO cerebro_auth.group_scopes (group_id, allowed_modules, module_scopes) VALUES ($1, $2, $3)",
        group_id,
        list(modules),
        json.dumps({"planner": {"projects": projects}} if projects is not None else {}),
    )
    for user_id in user_ids:
        sql("INSERT INTO cerebro_auth.user_groups (user_id, group_id) VALUES ($1, $2)", user_id, group_id)
    return group_id


def make_project(client, headers, *, slug: str | None = None, stages=("Design", "Build"), **fields) -> dict:
    resp = client.post(
        "/projects",
        headers=headers,
        json={"slug": slug or unique("p"), "name": "Project", "stages": [{"name": s} for s in stages], **fields},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def make_task(client, headers, slug: str, title: str = "Task", **fields) -> dict:
    resp = client.post(f"/projects/{slug}/tasks", headers=headers, json={"title": title, **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()
