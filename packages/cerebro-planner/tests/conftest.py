"""Isolates this package's tests against an ephemeral `cerebro_test` database, with the shared
`cerebro_auth` schema applied. See packages/cerebro-docs/tests/conftest.py for why this is a
`pytest_configure` hook and not a fixture."""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
from urllib.parse import urlsplit, urlunsplit

import asyncpg

logger = logging.getLogger("cerebro_planner.conftest")

TEST_DB_NAME = "cerebro_test"
_DEFAULT_DSN = "postgresql://knowledgeos:knowledgeos@localhost:5432/knowledgeos"


def _with_database(dsn: str, database: str) -> str:
    return urlunsplit(urlsplit(dsn)._replace(path=f"/{database}"))


async def _recreate_test_database(maintenance_dsn: str) -> None:
    conn = await asyncpg.connect(dsn=maintenance_dsn, timeout=8)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


async def _apply_auth_schema(test_dsn: str) -> None:
    """Applies the shared `cerebro_auth` schema (owned by `packages/cerebro-auth`,
    built in parallel with this change) to the ephemeral test database.

    ASSUMPTION (flag for reconciliation if wrong): `cerebro_auth.db` exposes
    `create_pool(settings) -> asyncpg.Pool` and
    `apply_migrations(pool, settings) -> list[str]`, matching the exact pattern
    used by every other service in this monorepo (see
    `cerebro_flows.db.apply_migrations` and this package's own `db.py`) -- NOT the
    `apply_migrations(dsn: str) -> None` shape floated when this task was
    specified, which doesn't match anything actually in the codebase.
    """
    from cerebro_auth.config import Settings as AuthSettings
    from cerebro_auth.db import apply_migrations as apply_auth_migrations
    from cerebro_auth.db import create_pool as create_auth_pool

    settings = AuthSettings(database_url=test_dsn)
    pool = await create_auth_pool(settings)
    try:
        await apply_auth_migrations(pool, settings)
    finally:
        await pool.close()

    # A project owns a memory context and a document category: their schemas, as deployed.
    for service in ("cerebro_memory", "cerebro_docs"):
        other = importlib.import_module(f"{service}.config").Settings(database_url=test_dsn)
        db = importlib.import_module(f"{service}.db")
        pool = await db.create_pool(other)
        try:
            await db.apply_migrations(pool, other)
        finally:
            await pool.close()


def pytest_configure(config) -> None:  # noqa: ARG001 - pytest hook signature
    # The services refuse to start without a root token of their own.
    os.environ["API_TOKEN"] = "test-root-token-not-a-secret"

    base_dsn = os.environ.get("DATABASE_URL", _DEFAULT_DSN)
    test_dsn = _with_database(base_dsn, TEST_DB_NAME)

    try:
        asyncio.run(_recreate_test_database(_with_database(base_dsn, "postgres")))
    except Exception:
        return

    os.environ["DATABASE_URL"] = test_dsn

    try:
        asyncio.run(_apply_auth_schema(test_dsn))
    except Exception:
        # cerebro-auth not installed/ready yet, or its DB unreachable: don't fail
        # collection over it (same "best effort" spirit as the block above) --
        # tests that actually need cerebro_auth's tables will fail on their own
        # with a clear error instead of silently no-op'ing.
        logger.warning("could not apply the cerebro_auth schema to the test database", exc_info=True)
