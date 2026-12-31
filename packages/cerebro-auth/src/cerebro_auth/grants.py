"""Checks the slugs a group grants by name. A grant of a category that does not exist would
open whatever is later renamed to it."""

from __future__ import annotations

import json
from typing import Any

import asyncpg

# module -> (key in module_scopes, table of the module that owns those slugs, column that names one)
_SLUG_TABLES = {
    "memory": ("contexts", "cerebro_memory.contexts", "slug"),
    "docs": ("categories", "cerebro_docs.categories", "slug"),
    "flows": ("categories", "cerebro_flows.flow_categories", "slug"),
    "planner": ("projects", "cerebro_planner.projects", "slug"),
    # calendars have no slug: a group names them by id
    "calendar": ("calendars", "cerebro_calendar.calendars", "id::text"),
}


def _named(module_scopes: Any, module: str, key: str) -> set[str]:
    scope = module_scopes.get(module) if isinstance(module_scopes, dict) else None
    named = scope.get(key) if isinstance(scope, dict) else None
    return {s for s in named if isinstance(s, str)} if isinstance(named, list) else set()


async def unknown_new_grants(pool: asyncpg.Pool, group_id: Any, module_scopes: dict[str, Any]) -> list[str]:
    """`module:slug` of every slug that `module_scopes` adds to the group's grants and that
    does not exist. Slugs it already had are kept, and a module that was never deployed is
    not checked."""
    current = await pool.fetchval("SELECT module_scopes FROM group_scopes WHERE group_id = $1", group_id)
    if isinstance(current, str):
        current = json.loads(current)
    unknown: list[str] = []
    for module, (key, table, column) in _SLUG_TABLES.items():
        added = _named(module_scopes, module, key) - _named(current, module, key)
        if not added or await pool.fetchval("SELECT to_regclass($1)", table) is None:
            continue
        found = await pool.fetch(f"SELECT {column} AS slug FROM {table} WHERE {column} = ANY($1::text[])", sorted(added))
        unknown += [f"{module}:{slug}" for slug in sorted(added - {r["slug"] for r in found})]
    return unknown
