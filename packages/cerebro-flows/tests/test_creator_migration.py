"""Migration 005 (category creators) on a database that already has categories."""

from __future__ import annotations

import shutil
import uuid
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from cerebro_flows.config import Settings, get_settings
from cerebro_flows.db import PACKAGE_ROOT, apply_migrations, create_pool


async def test_existing_categories_have_no_creator(tmp_path):
    base = get_settings().database_url
    name = f"cerebro_flows_creator_{uuid.uuid4().hex[:8]}"
    dsn = urlunsplit(urlsplit(base)._replace(path=f"/{name}"))
    try:
        admin = await asyncpg.connect(dsn=base, timeout=8)
    except (OSError, asyncpg.PostgresError):
        pytest.skip("Postgres not reachable at DATABASE_URL")
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        for path in sorted((PACKAGE_ROOT / "db" / "migrations").glob("*.sql")):
            if path.name < "005":
                shutil.copy(path, tmp_path)

        pool = await create_pool(Settings(database_url=dsn))
        try:
            await apply_migrations(pool, Settings(database_url=dsn, migrations_dir=str(tmp_path)))
            await pool.execute("INSERT INTO flow_categories (slug, code, name) VALUES ('a', 'A', 'a')")

            assert "005_category_creator.sql" in await apply_migrations(pool, Settings(database_url=dsn))

            row = await pool.fetchrow("SELECT slug, created_by_user_id FROM flow_categories")
            assert (row["slug"], row["created_by_user_id"]) == ("a", None)
        finally:
            await pool.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()
