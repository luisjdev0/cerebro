"""The data model pages of the documentation site must match the migrations.

Every migration is applied to a database of its own, the way the services do it, and each table and
column (name, type, nullability and default) is compared with the pages
`content/docs/<language>/architecture/data-{access,memory,documents,flows}.md`. A table is a heading
`### `schema.table``, followed by its column table.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

PACKAGES = Path(__file__).resolve().parents[2]
DOCS = PACKAGES / "cerebro-portal" / "content" / "docs"
PAGES = {
    "cerebro_auth": "data-access",
    "cerebro_memory": "data-memory",
    "cerebro_docs": "data-documents",
    "cerebro_flows": "data-flows",
    "cerebro_planner": "data-planner",
    "cerebro_hooks": "data-hooks",
    "cerebro_calendar": "data-calendar",
}
# The order matters only to read the schema, not to apply it: no migration crosses schemas.
SERVICES = ("cerebro_auth", "cerebro_memory", "cerebro_docs", "cerebro_flows", "cerebro_planner", "cerebro_hooks", "cerebro_calendar")
DATABASE = "cerebro_schema_docs_test"
WORDS = {
    "en": {"yes": True, "no": False, "none": "none", "generated": "generated", "sequence": "sequence"},
    "es": {"s\u00ed": True, "no": False, "ninguno": "none", "generada": "generated", "secuencia": "sequence"},
}
HEADING = re.compile(r"^### `(cerebro_\w+)\.(\w+)`")

Column = tuple[str, bool, str]  # type, nullable, default
Schema = dict[str, dict[str, Column]]


def _with_database(dsn: str, database: str) -> str:
    return urlunsplit(urlsplit(dsn)._replace(path=f"/{database}"))


async def _read_migrated_schema(dsn: str) -> Schema:
    admin = await asyncpg.connect(dsn=_with_database(dsn, "postgres"), timeout=8)
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)')
        await admin.execute(f'CREATE DATABASE "{DATABASE}"')
        target = _with_database(dsn, DATABASE)
        for service in SERVICES:
            settings = importlib.import_module(f"{service}.config").Settings(database_url=target)
            db = importlib.import_module(f"{service}.db")
            pool = await db.create_pool(settings)
            try:
                await db.apply_migrations(pool, settings)
            finally:
                await pool.close()
        conn = await asyncpg.connect(dsn=target)
        try:
            rows = await conn.fetch(
                """
                SELECT n.nspname || '.' || c.relname AS name, a.attname, a.attnotnull,
                       format_type(a.atttypid, a.atttypmod) AS type,
                       pg_get_expr(d.adbin, d.adrelid) AS expression, a.attgenerated::text AS generated
                FROM pg_attribute a
                JOIN pg_class c ON c.oid = a.attrelid AND c.relkind IN ('r', 'p', 'v', 'm')
                JOIN pg_namespace n ON n.oid = c.relnamespace
                LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                WHERE a.attnum > 0 AND NOT a.attisdropped
                  AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_toast%'
                """
            )
        finally:
            await conn.close()
        await admin.execute(f'DROP DATABASE "{DATABASE}" WITH (FORCE)')
    finally:
        await admin.close()

    schema: Schema = {}
    for row in rows:
        if row["generated"] not in ("", "\x00"):
            default = "generated"
        elif row["expression"] is None:
            default = "none"
        elif row["expression"].startswith("nextval("):
            default = "sequence"
        else:
            default = re.sub(r"::[a-z_ ]+(\[\])?", "", row["expression"])
        kind = row["type"].replace("timestamp with time zone", "timestamptz")
        schema.setdefault(row["name"], {})[row["attname"]] = (kind, not row["attnotnull"], default)
    return schema


def _documented_schema(language: str) -> Schema:
    words = WORDS[language]
    documented: Schema = {}
    for page in PAGES.values():
        table: str | None = None
        for line in (DOCS / language / "architecture" / f"{page}.md").read_text(encoding="utf-8").splitlines():
            heading = HEADING.match(line)
            if heading:
                table = f"{heading[1]}.{heading[2]}"
                assert table not in documented, f"{language}: {table} is documented twice"
                documented[table] = {}
            elif line.startswith("#"):
                table = None
            elif table and line.startswith("| `"):
                cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)[1:-1]]
                name, kind, nullable, default, meaning = cells
                assert meaning, f"{language}: {table}.{name} has no meaning"
                documented[table][name.strip("`")] = (
                    kind.strip("`"),
                    words[nullable],
                    words.get(default, default.strip("`")),
                )
    return documented


@pytest.fixture(scope="module")
def migrated() -> Schema:
    for service in SERVICES:
        pytest.importorskip(service)
    dsn = os.environ.get("DATABASE_URL", "postgresql://knowledgeos:knowledgeos@localhost:5432/knowledgeos")
    try:
        return asyncio.run(_read_migrated_schema(dsn))
    except (OSError, asyncpg.CannotConnectNowError, asyncpg.InvalidPasswordError, TimeoutError) as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"PostgreSQL is not reachable: {exc}")


@pytest.mark.parametrize("language", ["en", "es"])
def test_every_table_and_column_is_documented_and_nothing_else(migrated: Schema, language: str) -> None:
    documented = _documented_schema(language)
    assert sorted(documented) == sorted(migrated), f"{language}: the tables differ from the migrations"
    for table, columns in migrated.items():
        assert documented[table] == columns, f"{language}: {table} differs from the migrations"


def test_every_schema_of_the_migrations_has_a_page(migrated: Schema) -> None:
    assert {table.split(".")[0] for table in migrated} == set(PAGES)
