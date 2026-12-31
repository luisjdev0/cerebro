"""Token auth for cerebro-planner, read from the shared `cerebro_auth` schema.

The resolution algorithm is the one of cerebro-memory/docs/flows (see
`cerebro_auth.auth.resolve_effective_scope`, the authoritative description), with the
module `planner` and its fine scope `module_scopes.planner.projects` (project slugs):

- `allowed_projects` (None = every project) is the module/scope gate.
- `owner_filter` (None = no restriction) is the separate "who owns this task" gate.
- `shared_projects` widens reads only, for `user`-level accounts: the projects a group of
  theirs names one by one.
- Projects themselves are changed only by their creator or an administrator (`may_modify`).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Any

import asyncpg
from fastapi import Depends, Header, HTTPException, Request, status

TOKEN_PREFIX = "cbrd_"
VALID_SCOPES = ("read", "write", "admin")
ALL_MODULES = ("memory", "docs", "flows", "planner", "hooks", "calendar")
THIS_MODULE = "planner"
VALID_ACCESS_LEVELS = ("user", "owner", "admin")

ROOT_TOKEN_NAME = "root"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    """A fresh random bearer token. Never derived from anything guessable. Kept
    here as a small utility (e.g. for tests that need a plausible-looking token
    string) even though issuance itself now lives entirely in `cerebro-auth`."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


@dataclass(frozen=True)
class Principal:
    """The authenticated caller of the current request: who they are (for
    `created_by`), what they can do (`scopes`, `access_level`), where
    (`allowed_projects`, None = all within the 'planner' module), and which
    tasks they own (`owner_filter`, None = no ownership restriction)."""

    name: str
    scopes: frozenset[str]
    access_level: str
    user_id: uuid.UUID | None
    allowed_projects: frozenset[str] | None
    owner_filter: dict[str, Any] | None
    is_root: bool = False
    # `user` level only: projects a group names, readable whoever created the tasks.
    shared_projects: frozenset[str] = frozenset()
    # The modules this caller reaches, and the limits written on the token itself: what decides
    # which memory contexts and document categories a project can be linked to or take along.
    modules: frozenset[str] = frozenset(ALL_MODULES)
    token_modules: frozenset[str] | None = None
    token_scopes: dict[str, Any] = field(default_factory=dict)

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes

    def may_modify(self, created_by_user_id: uuid.UUID | None) -> bool:
        """True if this principal may change a project itself (its fields, stages, archiving, deletion; not its tasks): an admin
        (root included) or the user who created it. Group `owner` access does not count."""
        if self.is_root or self.access_level == "admin":
            return True
        return self.user_id is not None and self.user_id == created_by_user_id

    def project_allowed(self, slug: str | None) -> bool:
        """True if this principal can touch the project `slug`."""
        if self.allowed_projects is None or slug is None:
            return True
        return slug in self.allowed_projects

    def filter_slugs(self, slugs: list[str]) -> list[str]:
        """Narrows a list of project slugs down to what this principal can see."""
        if self.allowed_projects is None:
            return slugs
        return [s for s in slugs if s in self.allowed_projects]


# --------------------------------------------------------------------------- module_scopes merge/narrow helpers


def _union_lists(values: list[list[Any]]) -> list[Any]:
    seen: list[Any] = []
    for value in values:
        for item in value:
            if item not in seen:
                seen.append(item)
    return seen


def _merge_scope_value(a: Any, b: Any) -> Any:
    """Merges two module_scopes leaf values (one per group the user belongs to):
    lists union, dicts merge key-by-key. Anything else keeps `a` - in practice
    every leaf here is a list (e.g. `categories`) or a nested dict."""
    if isinstance(a, list) and isinstance(b, list):
        return _union_lists([a, b])
    if isinstance(a, dict) and isinstance(b, dict):
        return _merge_module_scopes(a, b)
    return a


def _merge_module_scopes(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Union of two `module_scopes` dicts - more permissive per key, never a
    subtraction. Used to combine scopes across every group an 'owner' belongs to."""
    merged = dict(a)
    for key, value in b.items():
        merged[key] = _merge_scope_value(merged[key], value) if key in merged else value
    return merged


def _narrow_scope_value(base: Any, narrow: Any) -> Any:
    if narrow is None:  # "nothing to narrow with", not "unrestricted"
        return base
    if isinstance(base, list):
        # anything but a list here is malformed: grant nothing rather than guess
        return [item for item in base if item in narrow] if isinstance(narrow, list) else []
    if isinstance(base, dict) and isinstance(narrow, dict):
        return _narrow_module_scopes(base, narrow)
    return narrow


def _narrow_module_scopes(base: dict[str, Any], narrow: dict[str, Any] | None) -> dict[str, Any]:
    """Intersects `base` (e.g. the union of a user's group scopes) with a
    token-level override. A key ABSENT from `base` means "no restriction yet" (the
    widest possible state), so `narrow` introducing it is still a narrowing, never
    a widening; a key present in both is intersected."""
    if narrow is None:
        return base
    result = dict(base)
    for key, narrow_value in narrow.items():
        result[key] = _narrow_scope_value(result[key], narrow_value) if key in result else narrow_value
    return result


def _narrow_allowed_modules(base: set[str], narrow: list[str] | None) -> set[str]:
    """Unlike module_scopes, an allowed_modules key ABSENT from `base` means "not
    granted" (the narrowest state) - so `narrow` can only ever remove modules from
    `base`, never introduce ones `base` didn't already have."""
    if narrow is None:
        return base
    return base & set(narrow)


async def _resolve_shared_projects(pool: asyncpg.Pool, user_id: uuid.UUID) -> frozenset[str]:
    """The projects that the groups of a `user`-level account name one by one: the person may
    READ every task in them. A group that grants the whole module without naming any adds
    nothing."""
    rows = await pool.fetch(
        """
        SELECT gs.allowed_modules, gs.module_scopes
        FROM cerebro_auth.user_groups ug
        JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
        WHERE ug.user_id = $1
        """,
        user_id,
    )
    shared: set[str] = set()
    for row in rows:
        if "planner" not in (row["allowed_modules"] or []):
            continue
        scopes = row["module_scopes"]
        if isinstance(scopes, str):
            scopes = json.loads(scopes)
        scope = (scopes or {}).get("planner")
        named = scope.get("projects") if isinstance(scope, dict) else None
        if isinstance(named, list):
            shared.update(s for s in named if isinstance(s, str))
    return frozenset(shared)


# --------------------------------------------------------------------------- auth dependency


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
) -> Principal:
    """FastAPI dependency: resolve `Authorization: Bearer <token>` to a `Principal`.

    401 if missing, malformed, or matching neither the root token nor an active row
    in `cerebro_auth.api_tokens`; 403 if the token resolves but doesn't carry
    the 'planner' module. Does not check `scopes` -- see `require_scope`.
    """
    settings = request.app.state.settings
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="missing or invalid Authorization: Bearer <token>",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized

    root_expected = f"Bearer {settings.api_token}"
    if secrets.compare_digest(authorization, root_expected):
        return Principal(
            name=ROOT_TOKEN_NAME,
            scopes=frozenset(VALID_SCOPES),
            access_level="admin",
            user_id=None,
            allowed_projects=None,
            owner_filter=None,
            is_root=True,
        )

    token = authorization[len("Bearer ") :]
    pool: asyncpg.Pool = request.app.state.pool
    row = await pool.fetchrow(
        """
        SELECT t.name AS token_name, t.user_id, t.scopes,
               t.access_level AS token_access_level,
               t.allowed_modules AS token_allowed_modules,
               t.module_scopes AS token_module_scopes,
               u.name AS user_name, u.access_level AS user_access_level
        FROM cerebro_auth.api_tokens t
        LEFT JOIN cerebro_auth.users u ON u.id = t.user_id
        WHERE t.token_hash = $1 AND t.revoked_at IS NULL AND t.disabled_at IS NULL
          AND u.revoked_at IS NULL
          AND (t.expires_at IS NULL OR t.expires_at > now())
        """,
        hash_token(token),
    )
    if row is None:
        raise unauthorized

    user_id: uuid.UUID | None = row["user_id"]
    access_level: str | None = row["user_access_level"] if user_id is not None else row["token_access_level"]
    if access_level not in VALID_ACCESS_LEVELS:
        # Explicit error, never guessing (same conservative criterion as the rest
        # of this service): a token/user row with no valid access_level is a
        # misconfiguration in `cerebro_auth`, not a case to fall back silently.
        raise unauthorized

    name: str = row["user_name"] if user_id is not None else row["token_name"]
    token_allowed_modules: list[str] | None = row["token_allowed_modules"]
    # asyncpg does NOT auto-decode jsonb to dict -- it comes back as a raw JSON
    # string unless a codec is registered (none is, same as elsewhere in this
    # monorepo, e.g. cerebro_flows.engine's payload handling).
    raw_token_module_scopes = row["token_module_scopes"]
    token_module_scopes: dict[str, Any] | None = (
        json.loads(raw_token_module_scopes) if isinstance(raw_token_module_scopes, str) else raw_token_module_scopes
    )

    module_scopes: dict[str, Any]
    if access_level == "admin":
        allowed_modules = set(ALL_MODULES)  # administrators are never scoped
        module_scopes = {}
    elif access_level == "owner":
        group_rows = await pool.fetch(
            """
            SELECT gs.allowed_modules, gs.module_scopes
            FROM cerebro_auth.user_groups ug
            JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
            WHERE ug.user_id = $1
            """,
            user_id,
        )
        base_modules: set[str] = set()
        base_scopes: dict[str, Any] = {}
        for group_row in group_rows:
            if group_row["allowed_modules"]:
                base_modules |= set(group_row["allowed_modules"])
            raw_group_scopes = group_row["module_scopes"]
            group_scopes = json.loads(raw_group_scopes) if isinstance(raw_group_scopes, str) else raw_group_scopes
            if group_scopes:
                base_scopes = _merge_module_scopes(base_scopes, group_scopes)
        allowed_modules = _narrow_allowed_modules(base_modules, token_allowed_modules)
        module_scopes = _narrow_module_scopes(base_scopes, token_module_scopes)
    else:  # access_level == "user" -- base case, nothing to inherit
        if token_allowed_modules is not None:
            allowed_modules = set(token_allowed_modules)
        else:
            # A person's token that names no modules (a password session) reaches every module;
            # ownership still limits it. Without a user there is no such limit, so NULL grants
            # nothing.
            allowed_modules = set(ALL_MODULES) if user_id is not None else set()
        module_scopes = token_module_scopes or {}

    if THIS_MODULE not in allowed_modules:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"token '{name}' is not authorized for the 'planner' module",
        )

    planner_scope = module_scopes.get(THIS_MODULE) if isinstance(module_scopes, dict) else None
    projects = planner_scope.get("projects") if isinstance(planner_scope, dict) else None
    allowed_projects = frozenset(projects) if projects is not None else None

    scopes = set(row["scopes"] or [])
    if access_level == "admin":
        scopes.add("admin")

    owner_filter: dict[str, Any] | None
    if access_level == "user" and user_id is not None:
        owner_filter = {"user_id": user_id}
    elif access_level == "owner":
        mate_rows = await pool.fetch(
            """
            SELECT DISTINCT ug2.user_id
            FROM cerebro_auth.user_groups ug1
            JOIN cerebro_auth.user_groups ug2 ON ug2.group_id = ug1.group_id
            WHERE ug1.user_id = $1
            """,
            user_id,
        )
        owner_filter = {"user_id_in": [r["user_id"] for r in mate_rows]}
    else:  # admin, or any token with no user_id at all (root-adjacent/service)
        owner_filter = None

    shared_projects: frozenset[str] = frozenset()
    if access_level == "user" and user_id is not None:
        shared_projects = await _resolve_shared_projects(pool, user_id)
        if allowed_projects is not None:  # a narrowed token gains nothing outside its list
            shared_projects &= allowed_projects

    return Principal(
        name=name,
        scopes=frozenset(scopes),
        access_level=access_level,
        user_id=user_id,
        allowed_projects=allowed_projects,
        owner_filter=owner_filter,
        shared_projects=shared_projects,
        modules=frozenset(allowed_modules),
        token_modules=None if token_allowed_modules is None else frozenset(token_allowed_modules),
        token_scopes=token_module_scopes or {},
        is_root=False,
    )


def require_scope(scope: str):
    """Dependency factory: 401 (via get_principal) if unauthenticated, 403 if
    authenticated but missing `scope`."""

    async def _dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.has_scope(scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is missing required scope '{scope}' (has: {sorted(principal.scopes)})",
            )
        return principal

    return _dependency
