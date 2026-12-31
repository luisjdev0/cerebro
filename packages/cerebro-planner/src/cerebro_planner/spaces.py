"""The memory context and document category of a project.

A project either owns them (created with it, archived and deleted with it) or links to existing
ones. The rows belong to cerebro-memory and cerebro-docs: this service never writes their tables,
it calls the SQL functions they publish (their `*_project_spaces.sql` migrations), inside its own
transaction, so that a project and its space are created, archived and deleted together or not at
all.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

import asyncpg
from fastapi import HTTPException, status

from cerebro_planner.auth import Principal


@dataclass(frozen=True)
class Module:
    """One side of a project's space: names of the columns, functions and scopes."""

    name: str  # module of allowed_modules
    scope_key: str  # key of module_scopes.<name>
    schema: str
    access_function: str
    column: str  # column of `projects`
    noun: str

    @property
    def owns(self) -> str:
        return f"owns_{self.column}"


MEMORY = Module("memory", "contexts", "cerebro_memory", "context_access", "memory_context", "memory context")
DOCS = Module("docs", "categories", "cerebro_docs", "category_access", "docs_category", "document category")
MODULES = (MEMORY, DOCS)


async def require_installed(db: asyncpg.Connection, module: Module) -> None:
    if not await db.fetchval(
        "SELECT to_regprocedure($1) IS NOT NULL", f"{module.schema}.project_space_create(text,text,uuid,text)"
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"cerebro-{module.name} is not ready: the project's {module.noun} cannot be handled yet",
        )


async def create(db: asyncpg.Connection, module: Module, slug: str, name: str, creator: UUID | None, agent: str) -> str:
    """A new context or category for the project; returns its slug."""
    await require_installed(db, module)
    return await db.fetchval(f"SELECT {module.schema}.project_space_create($1, $2, $3, $4)", slug, name, creator, agent)


async def archive(db: asyncpg.Connection, project: asyncpg.Record, archived: bool, agent: str) -> None:
    for module in MODULES:
        if project[module.owns]:
            await require_installed(db, module)
            await db.execute(f"SELECT {module.schema}.project_space_archive($1, $2, $3)", project["slug"], archived, agent)


@dataclass(frozen=True)
class Content:
    slug: str | None = None  # of the owned context or category; None when the project owns none
    total: int = 0
    by_others: int = 0


async def count(db: asyncpg.Connection, project: asyncpg.Record, module: Module, user_id: UUID | None) -> Content:
    """What the owned context or category holds. Locks it until the transaction ends."""
    if not project[module.owns]:
        return Content()
    await require_installed(db, module)
    row = await db.fetchrow(f"SELECT * FROM {module.schema}.project_space_count($1, $2)", project["slug"], user_id)
    return Content() if row is None else Content(row["slug"], row["total"], row["by_others"])


async def delete(db: asyncpg.Connection, project: asyncpg.Record, agent: str) -> None:
    for module in MODULES:
        if project[module.owns]:
            await require_installed(db, module)
            await db.execute(f"SELECT {module.schema}.project_space_delete($1, $2)", project["slug"], agent)


def token_reaches(principal: Principal, module: Module, slug: str) -> bool:
    """Whether the limits written on the token itself leave it this context or category. An
    administrator is never limited."""
    if principal.access_level == "admin":
        return True
    if principal.token_modules is not None and module.name not in principal.token_modules:
        return False
    scope = principal.token_scopes.get(module.name)
    named = scope.get(module.scope_key) if isinstance(scope, dict) else None
    return named is None or (isinstance(named, list) and slug in named)


async def _group_grant(db: asyncpg.Connection, principal: Principal, module: Module) -> list[str] | None:
    """What an `owner`'s groups limit them to in that module (None = no limit), merged the way
    the module itself does it."""
    rows = await db.fetch(
        """
        SELECT gs.module_scopes -> $2 AS scope
        FROM cerebro_auth.user_groups ug JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
        WHERE ug.user_id = $1 AND gs.module_scopes ? $2
        """,
        principal.user_id,
        module.name,
    )
    scopes = [json.loads(r["scope"]) for r in rows]
    named = [s.get(module.scope_key) for s in scopes if isinstance(s, dict)]
    # memory: one group without the key lifts the limit; docs: only the lists count
    if not named or (module is MEMORY and any(n is None for n in named)):
        return None
    lists = [n for n in named if isinstance(n, list)]
    return [slug for n in lists for slug in n] if lists else None


async def require_visible(db: asyncpg.Connection, principal: Principal, module: Module, slug: str) -> None:
    """A project can only be linked to a context or category its caller is told about. A missing
    one and a hidden one are the same answer."""
    refusal = HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{module.noun} '{slug}' not found, or this token cannot see it",
    )
    if module.name not in principal.modules or not token_reaches(principal, module, slug):
        raise refusal
    await require_installed(db, module)
    projects = None if principal.allowed_projects is None else list(principal.allowed_projects)
    access = await db.fetchrow(
        f"SELECT * FROM {module.schema}.{module.access_function}($1, $2, $3, $4)",
        slug,
        principal.user_id,
        principal.access_level == "owner",
        projects,
    )
    if access is None:
        raise refusal
    if principal.access_level == "user" and principal.user_id is not None:
        if not (access["listed"] or access["space"]):
            raise refusal
    elif principal.access_level == "owner":
        granted = await _group_grant(db, principal, module)
        if granted is not None and slug not in granted and not access["space"]:
            raise refusal
