"""asyncpg pool + tiny migration runner (the strict runner of cerebro-docs: the
`cerebro_calendar` schema and its `schema_migrations` table are created with qualified names
before any migration runs)."""

from __future__ import annotations

import logging
from pathlib import Path

import asyncpg

from cerebro_calendar.config import Settings

logger = logging.getLogger("cerebro_calendar.db")

# package root, two levels above this file (src/cerebro_calendar/db.py -> packages/cerebro-calendar)
PACKAGE_ROOT = Path(__file__).resolve().parents[2]


async def create_pool(settings: Settings) -> asyncpg.Pool:
    # cerebro_calendar does not exist yet on a fresh database: apply_migrations() creates it first.
    return await asyncpg.create_pool(
        dsn=settings.database_url,
        min_size=1,
        max_size=10,
        server_settings={"search_path": "cerebro_calendar, public"},
    )


async def apply_migrations(pool: asyncpg.Pool, settings: Settings) -> list[str]:
    """Apply any pending .sql migrations. Returns the list of versions just applied."""
    migrations_dir = PACKAGE_ROOT / settings.migrations_dir
    applied: list[str] = []

    async with pool.acquire() as conn:
        # Qualified names: the schema does not exist yet on a fresh install.
        await conn.execute("CREATE SCHEMA IF NOT EXISTS cerebro_calendar")
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cerebro_calendar.schema_migrations (
                version     TEXT PRIMARY KEY,
                applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        already_applied = {
            row["version"]
            for row in await conn.fetch("SELECT version FROM cerebro_calendar.schema_migrations")
        }

        for path in sorted(migrations_dir.glob("*.sql")):
            version = path.name
            if version in already_applied:
                continue

            sql = path.read_text(encoding="utf-8")
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO cerebro_calendar.schema_migrations (version) VALUES ($1)", version
                )
            logger.info("applied migration %s", version)
            applied.append(version)

    return applied


async def check_health(pool: asyncpg.Pool) -> bool:
    try:
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        logger.exception("health check failed")
        return False
