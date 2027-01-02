"""Token auth with scopes/access-levels, reading from the shared `cerebro_auth`
schema instead of a local `api_tokens` table (ecosistema-cerebro.md SS13, auth
unification).

Two kinds of credential accepted in `Authorization: Bearer <token>`:

- The **root token** (`Settings.api_token`, from `.env`/`API_TOKEN`): compared with
  `secrets.compare_digest`. Full admin access, no DB row - unchanged from before.
- **Shared tokens**, issued and managed exclusively by the `cerebro-auth` service and
  stored in `cerebro_auth.api_tokens` (same Postgres instance, same connection pool -
  a cross-schema query, not a network call). Token management (`POST/GET /tokens`,
  `DELETE /tokens/{name}`) no longer lives in this service at all; see the
  `cerebro-auth` package.

Resolution algorithm (this is the authoritative version - `cerebro-auth` implements
the identical logic for its own use; this module replicates the READ path only):

    1. Look up the token in `cerebro_auth.api_tokens` by `token_hash`; missing or
       `revoked_at IS NOT NULL` -> 401, same as before.
    2. Module gate (specific to this service): the effective `allowed_modules`
       (resolved per steps 3-6 below) must contain 'docs', else 401/403 - this
       token isn't valid for cerebro-docs at all.
    3. `access_level` comes from `cerebro_auth.users.access_level` when the token
       has a `user_id` (the token's own `access_level` column is NULL in that
       case); otherwise from the token's own `access_level` column directly
       (service/root-adjacent token).
    4. `admin`: every module. Administrators are never scoped: neither
       `allowed_modules` nor `module_scopes` is consulted.
    5. `owner`: effective base = the UNION of `allowed_modules`/`module_scopes`
       from `cerebro_auth.group_scopes` across every group in
       `cerebro_auth.user_groups` for this user. If the token has its own
       `allowed_modules`/`module_scopes`, intersect/narrow the base with those
       (never widen). No groups + no token-level scope -> empty effective access
       (a misconfiguration, not a permissive default).
    6. `user` (base case): effective `allowed_modules`/`module_scopes` = the
       token's own values as-is (nothing to inherit at this level).
    7. The docs-specific fine scope is
       `effective_module_scopes.get('docs', {}).get('categories')` - this is the
       direct replacement for the old `allowed_categories` DB column (a list of
       category slugs, or `None`/absent meaning "no restriction within docs").

Enforcement of the service-level `scopes` (`read`/`write`/`admin`) is unchanged:
    - `read`  -> every GET (except /health, which needs no auth).
    - `write` -> POST/PATCH of categories/documents, DELETE /documents/{id}.
    - `admin` -> `DELETE /categories/{slug}` (destructive/cascading). NOTE:
      `cerebro_auth.api_tokens.scopes` only ever holds 'read'/'write' - 'admin' is
      an access_level in the shared schema, not a token scope - so an `admin`
      access_level synthesizes the 'admin' service-scope here to keep this
      enforcement working.

`allowed_categories` (when not None) is applied the same way as before: 403 on
explicit writes/reads outside the list; listings with no explicit category are
silently narrowed to the allowed set, never rejected.

`owner_filter` is a SEPARATE, additional gate - "who owns this document" - kept
apart from the module/category gate above. See `Principal.owner_filter` and its
computation at the bottom of `get_principal`.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated, Any

import asyncpg
from fastapi import Depends, Header, HTTPException, Request, status

TOKEN_PREFIX = "cbrd_"
VALID_SCOPES = ("read", "write", "admin")
ALL_MODULES = ("memory", "docs", "flows", "planner", "hooks", "calendar")
THIS_MODULE = "docs"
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
    (`allowed_categories`, None = all within the 'docs' module), and which
    documents they own (`owner_filter`, None = no ownership restriction)."""

    name: str
    scopes: frozenset[str]
    access_level: str
    user_id: uuid.UUID | None
    allowed_categories: frozenset[str] | None
    owner_filter: dict[str, Any] | None
    is_root: bool = False
    # `user` level only: categories a group names, readable whoever created the content.
    shared_categories: frozenset[str] = frozenset()
    # Categories owned by planner projects this person can use: full access inside them, whoever
    # created the document. Empty for unrestricted callers, who need no exception.
    space_categories: frozenset[str] = frozenset()

    def owns(self, owner_user_id: uuid.UUID | None) -> bool:
        """The ownership gate alone: whether this caller may change a document of
        `owner_user_id` whatever category it is in."""
        if self.owner_filter is None:
            return True
        ids = self.owner_filter.get("user_id_in", [self.owner_filter.get("user_id")])
        return owner_user_id is not None and owner_user_id in ids

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes

    def may_modify(self, created_by_user_id: uuid.UUID | None) -> bool:
        """True if this principal may change a category itself (not its content): an admin
        (root included) or the user who created it. Group `owner` access does not count."""
        if self.is_root or self.access_level == "admin":
            return True
        return self.user_id is not None and self.user_id == created_by_user_id

    def category_allowed(self, slug: str | None) -> bool:
        """True if this principal can touch `slug` (`slug is None` -- used by
        callers for "category not decided yet" cases)."""
        if self.allowed_categories is None or slug is None:
            return True
        return slug in self.allowed_categories

    def filter_slugs(self, slugs: list[str]) -> list[str]:
        """Narrows a list of category slugs down to what this principal can see."""
        if self.allowed_categories is None:
            return slugs
        return [s for s in slugs if s in self.allowed_categories]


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


async def _resolve_shared_categories(pool: asyncpg.Pool, user_id: uuid.UUID) -> frozenset[str]:
    """The categories of 'docs' that the groups of a `user`-level account name one by one: the
    person may READ everything in them. A group that grants the whole module without naming
    any adds nothing."""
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
        if "docs" not in (row["allowed_modules"] or []):
            continue
        scopes = row["module_scopes"]
        if isinstance(scopes, str):
            scopes = json.loads(scopes)
        scope = (scopes or {}).get("docs")
        named = scope.get("categories") if isinstance(scope, dict) else None
        if isinstance(named, list):
            shared.update(s for s in named if isinstance(s, str))
    return frozenset(shared)


def _planner_limit(group_rows: list[Any], token_scopes: dict[str, Any] | None) -> list[str] | None:
    """The projects this token is limited to by the planner's own rules (None = any): the union
    of what the groups of an `owner` name, narrowed by the token."""

    def named(scopes: Any) -> list[str] | None:
        if isinstance(scopes, str):
            scopes = json.loads(scopes)
        scope = scopes.get("planner") if isinstance(scopes, dict) else None
        projects = scope.get("projects") if isinstance(scope, dict) else None
        if projects is None:
            return None
        return [p for p in projects if isinstance(p, str)] if isinstance(projects, list) else []

    union: list[str] | None = None
    for row in group_rows:
        projects = named(row["module_scopes"])
        if projects is not None:
            union = [*(union or []), *projects]
    own = named(token_scopes)
    if own is None:
        return union
    return own if union is None else [p for p in union if p in own]


async def _resolve_project_spaces(
    pool: asyncpg.Pool, user_id: uuid.UUID, access_level: str, modules: set[str] | None,
    token_scopes: dict[str, Any] | None,
) -> frozenset[str]:
    """The categories owned by planner projects that this caller can use, where they have full
    access: the projects they created, those a group of theirs names and, for an `owner`, those
    of the people they share a group with. A token that cannot use the planner, or that project,
    gets none."""
    if modules is not None and "planner" not in modules:
        return frozenset()
    group_rows: list[Any] = []
    if access_level == "owner":
        group_rows = await pool.fetch(
            "SELECT gs.module_scopes FROM cerebro_auth.user_groups ug "
            "JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id WHERE ug.user_id = $1",
            user_id,
        )
    rows = await pool.fetch(
        """
        SELECT c.slug FROM cerebro_docs.categories c
        WHERE c.project_slug IS NOT NULL
          AND ($3::text[] IS NULL OR c.project_slug = ANY($3::text[]))
          AND (c.created_by_user_id = $1
               OR EXISTS (SELECT 1 FROM cerebro_auth.user_groups ug
                          JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
                          WHERE ug.user_id = $1 AND 'planner' = ANY(gs.allowed_modules)
                            AND gs.module_scopes -> 'planner' -> 'projects' ? c.project_slug)
               OR ($2 AND EXISTS (SELECT 1 FROM cerebro_auth.user_groups a
                                  JOIN cerebro_auth.user_groups b ON b.group_id = a.group_id
                                  WHERE a.user_id = $1 AND b.user_id = c.created_by_user_id)))
        """,
        user_id,
        access_level == "owner",
        _planner_limit(group_rows, token_scopes),
    )
    return frozenset(r["slug"] for r in rows)


# --------------------------------------------------------------------------- auth dependency


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="missing or invalid Authorization: Bearer <token>",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
) -> Principal:
    """FastAPI dependency: resolve `Authorization: Bearer <token>` to a `Principal`.

    401 if missing, malformed, or matching neither the root token nor an active row
    in `cerebro_auth.api_tokens`; 403 if the token resolves but doesn't carry
    the 'docs' module. Does not check `scopes` -- see `require_scope`.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise _unauthorized()
    return await principal_for(request, hash_token(authorization[len("Bearer ") :]))


async def principal_for(request: Request, token_hash: str) -> Principal:
    """The caller whose bearer token hashes to `token_hash`, resolved as of now: what
    `get_principal` does with a header, and what a temporary link does with the token that
    made it (links.py)."""
    settings = request.app.state.settings
    unauthorized = _unauthorized()
    if secrets.compare_digest(token_hash, hash_token(settings.api_token)):
        return Principal(
            name=ROOT_TOKEN_NAME,
            scopes=frozenset(VALID_SCOPES),
            access_level="admin",
            user_id=None,
            allowed_categories=None,
            owner_filter=None,
            is_root=True,
        )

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
        token_hash,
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
    spaces: frozenset[str] = frozenset()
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
        spaces = await _resolve_project_spaces(pool, user_id, access_level, allowed_modules, token_module_scopes)
        # A project's category needs no grant of its own: it widens what the groups give, before
        # the token narrows it.
        granted = base_scopes.get(THIS_MODULE)
        if isinstance(granted, dict) and isinstance(granted.get("categories"), list):
            base_scopes[THIS_MODULE] = {**granted, "categories": [*granted["categories"], *sorted(spaces)]}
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
        if access_level == "user" and user_id is not None:
            spaces = await _resolve_project_spaces(pool, user_id, access_level, allowed_modules, token_module_scopes)

    if THIS_MODULE not in allowed_modules:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"token '{name}' is not authorized for the 'docs' module",
        )

    docs_scope = module_scopes.get(THIS_MODULE) if isinstance(module_scopes, dict) else None
    categories = docs_scope.get("categories") if isinstance(docs_scope, dict) else None
    allowed_categories = frozenset(categories) if categories is not None else None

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

    shared_categories: frozenset[str] = frozenset()
    if access_level == "user" and user_id is not None:
        shared_categories = await _resolve_shared_categories(pool, user_id)
        if allowed_categories is not None:  # a narrowed token gains nothing outside its list
            shared_categories &= allowed_categories
    if allowed_categories is not None:
        spaces &= allowed_categories

    return Principal(
        name=name,
        scopes=frozenset(scopes),
        access_level=access_level,
        user_id=user_id,
        allowed_categories=allowed_categories,
        owner_filter=owner_filter,
        shared_categories=shared_categories,
        space_categories=spaces,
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


def require_admin():
    """For destructive endpoints (deleting a category/context with its content). The `admin`
    scope only ever exists on the root token -- user and session tokens carry read/write --
    so a person whose access level is `admin` must pass too, or no portal user could use them.
    A read-only token of an admin may read, but changing also needs `write`."""

    async def _dependency(request: Request, principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        is_admin = principal.has_scope("admin") or principal.access_level == "admin"
        # Changing needs `write` too: an admin's read-only token carries the `admin` scope (added
        # when it is resolved).
        if not is_admin or (request.method not in ("GET", "HEAD") and not principal.has_scope("write")):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"'{principal.name}' needs the 'admin' access level and the 'write' scope for this action",
            )
        return principal

    return _dependency
