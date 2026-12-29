"""Migration 004 (accent/plural-insensitive search) on a database that already has documents."""

from __future__ import annotations

import shutil
import uuid
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from cerebro_docs.config import Settings, get_settings
from cerebro_docs.db import PACKAGE_ROOT, apply_migrations, create_pool


async def test_existing_documents_are_reindexed(tmp_path):
    base = get_settings().database_url
    name = f"cerebro_docs_migration_{uuid.uuid4().hex[:8]}"
    dsn = urlunsplit(urlsplit(base)._replace(path=f"/{name}"))
    try:
        admin = await asyncpg.connect(dsn=base, timeout=8)
    except (OSError, asyncpg.PostgresError):
        pytest.skip("Postgres not reachable at DATABASE_URL")
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        for path in sorted((PACKAGE_ROOT / "db" / "migrations").glob("*.sql")):
            if path.name < "004":
                shutil.copy(path, tmp_path)

        pool = await create_pool(Settings(database_url=dsn))
        try:
            await apply_migrations(pool, Settings(database_url=dsn, migrations_dir=str(tmp_path)))
            category = await pool.fetchval("INSERT INTO categories (slug, name) VALUES ('a', 'a') RETURNING id")
            await pool.execute(
                "INSERT INTO documents (category_id, slug, title, content) VALUES ($1, 'b', 'Restauración', 'x')",
                category,
            )

            assert "004_search.sql" in await apply_migrations(pool, Settings(database_url=dsn))

            query = "SELECT slug FROM documents WHERE search_vector @@ websearch_to_tsquery('search', $1)"
            assert await pool.fetchval(query, "restauracion") == "b"
            assert await pool.fetchval("SELECT to_regclass('documents_search_vector_idx')::text") is not None
        finally:
            await pool.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()
