"""Identities and data for the tests. Users and tokens are inserted straight into `cerebro_auth`:
this service only reads that schema."""

from __future__ import annotations

import asyncio
import uuid

import asyncpg
from cerebro_hooks.auth import hash_token
from cerebro_hooks.config import get_settings

SOON = "0 3 * * *"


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


def person(level: str = "admin", *, scopes=("read", "write"), modules=None, **token) -> dict[str, str]:
    """A user with a token. By default shaped like a password session: no module list."""
    user_id = uuid.uuid4()
    name = unique("person")
    sql("INSERT INTO cerebro_auth.users (id, name, access_level) VALUES ($1, $2, $3)", user_id, name, level)
    value = unique("tok") + uuid.uuid4().hex
    sql(
        "INSERT INTO cerebro_auth.api_tokens (token_hash, name, user_id, scopes, allowed_modules, expires_at) "
        "VALUES ($1, $2, $3, $4, $5, $6)",
        hash_token(value),
        name,
        user_id,
        list(scopes),
        modules,
        token.get("expires_at"),
    )
    return {"Authorization": f"Bearer {value}"}


def service_token(level: str, modules: list[str]) -> dict[str, str]:
    value = unique("tok") + uuid.uuid4().hex
    sql(
        "INSERT INTO cerebro_auth.api_tokens (token_hash, name, access_level, scopes, allowed_modules) "
        "VALUES ($1, $2, $3, '{read,write}', $4)",
        hash_token(value),
        unique("svc"),
        level,
        modules,
    )
    return {"Authorization": f"Bearer {value}"}


def webhook(**fields) -> dict:
    return {"name": unique("hook"), "kind": "webhook", "url": "http://target.test/in", "cron": SOON, **fields}


def command(**fields) -> dict:
    return {"name": unique("hook"), "kind": "command", "command": "echo hi", "cron": SOON, **fields}


def make(client, headers, body: dict) -> dict:
    resp = client.post("/hooks", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()
