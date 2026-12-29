"""Migration 007 (context creators, owners of learned preferences) on a database with data."""

from __future__ import annotations

import shutil
import uuid
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from cerebro_memory.config import Settings, get_settings
from cerebro_memory.db import PACKAGE_ROOT, apply_migrations, create_pool


async def test_existing_rows_stay_ownerless_and_preferences_become_unique_per_owner(tmp_path):
    base = get_settings().database_url
    name = f"cerebro_memory_migration_{uuid.uuid4().hex[:8]}"
    dsn = urlunsplit(urlsplit(base)._replace(path=f"/{name}"))
    try:
        admin = await asyncpg.connect(dsn=base, timeout=8)
    except (OSError, asyncpg.PostgresError):
        pytest.skip("Postgres not reachable at DATABASE_URL")
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        for path in sorted((PACKAGE_ROOT / "db" / "migrations").glob("*.sql")):
            if path.name < "007":
                shutil.copy(path, tmp_path)

        pool = await create_pool(Settings(database_url=dsn))
        try:
            await apply_migrations(pool, Settings(database_url=dsn, migrations_dir=str(tmp_path)))
            context = await pool.fetchval(
                "INSERT INTO contexts (slug, name, kind) VALUES ('a', 'a', 'domain') RETURNING id"
            )
            await pool.execute(
                "INSERT INTO context_preferences (context_id, term, weight) VALUES ($1, 't', 3)", context
            )
            await pool.execute("INSERT INTO disambiguation_log (query, candidates) VALUES ('q', '[]')")

            assert "007_creators_and_learning_owners.sql" in await apply_migrations(pool, Settings(database_url=dsn))

            assert await pool.fetchval("SELECT created_by_user_id FROM contexts") is None
            assert await pool.fetchval("SELECT owner_user_id FROM disambiguation_log") is None
            assert dict(await pool.fetchrow("SELECT weight, owner_user_id FROM context_preferences")) == {
                "weight": 3.0,
                "owner_user_id": None,
            }
            insert = "INSERT INTO context_preferences (context_id, term, owner_user_id) VALUES ($1, 't', $2)"
            user = uuid.uuid4()
            await pool.execute(insert, context, user)  # same term, another owner
            for owner in (user, None):
                with pytest.raises(asyncpg.UniqueViolationError):
                    await pool.execute(insert, context, owner)
        finally:
            await pool.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()
