"""Token auth for cerebro-calendar, read from the shared `cerebro_auth` schema.

The resolution algorithm is the one of the other modules (see
`cerebro_auth.auth.resolve_effective_scope`), with the module `calendar` and its fine scope
`module_scopes.calendar.calendars` (calendar ids):

- `allowed_calendars` (None = every calendar) is the module/scope gate.
- `owner_filter` (None = no restriction) is the "whose calendar is it" gate. Events have no owner
  of their own: they follow their calendar.
- `shared_calendars` widens reads only, for `user`-level accounts: the calendars a group of theirs
  names one by one.
- A calendar itself is changed only by its creator or an administrator (`may_modify`).

The same resolution serves a request (`get_principal`) and a feed, which has no token
(`load_viewer`).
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

VALID_SCOPES = ("read", "write", "admin")
ALL_MODULES = ("memory", "docs", "flows", "planner", "hooks", "calendar")
THIS_MODULE = "calendar"
VALID_ACCESS_LEVELS = ("user", "owner", "admin")
ROOT_TOKEN_NAME = "root"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Principal:
    name: str
    scopes: frozenset[str]
    access_level: str
    user_id: uuid.UUID | None
    allowed_calendars: frozenset[str] | None
    owner_filter: dict[str, Any] | None
    is_root: bool = False
    shared_calendars: frozenset[str] = frozenset()
    modules: frozenset[str] = frozenset(ALL_MODULES)
    # The limits written on the token itself: what the other modules' date functions narrow by.
    token_modules: tuple[str, ...] | None = None
    token_scopes: dict[str, Any] = field(default_factory=dict)

    @property
    def is_admin(self) -> bool:
        return self.is_root or self.access_level == "admin"

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes

    def may_modify(self, created_by_user_id: uuid.UUID | None) -> bool:
        """True if this principal may change a calendar itself: an admin (root included) or the
        user who created it. Group `owner` access does not count."""
        if self.is_admin:
            return True
        return self.user_id is not None and self.user_id == created_by_user_id

    def calendar_allowed(self, calendar_id: uuid.UUID | str) -> bool:
        return self.allowed_calendars is None or str(calendar_id) in self.allowed_calendars

    def narrowed(self) -> bool:
        """True if the token itself reaches less than its owner does. Such a token gets no feed
        link: the link would give back what the token leaves out."""
        needed = {THIS_MODULE, "planner"} | ({"hooks"} if self.is_admin else set())
        if self.token_modules is not None and not needed <= set(self.token_modules):
            return True
        return not self.is_admin and any(self.token_scopes.get(m) for m in (THIS_MODULE, "planner"))


def _json(value: Any) -> Any:
    # asyncpg does not decode jsonb.
    return json.loads(value) if isinstance(value, str) else value


def _named(module_scopes: Any) -> list[str] | None:
    """`module_scopes.calendar.calendars`; None when it names nothing at all. Anything that is not a
    list grants nothing."""
    scope = module_scopes.get(THIS_MODULE) if isinstance(module_scopes, dict) else None
    named = scope.get("calendars") if isinstance(scope, dict) else None
    if named is None:
        return None
    return [s for s in named if isinstance(s, str)] if isinstance(named, list) else []


async def _resolve(
    pool: asyncpg.Pool,
    *,
    name: str,
    user_id: uuid.UUID | None,
    access_level: str,
    scopes: set[str],
    token_modules: list[str] | None,
    token_scopes: dict[str, Any],
) -> Principal:
    groups: list[asyncpg.Record] = []
    if user_id is not None and access_level != "admin":
        groups = await pool.fetch(
            """
            SELECT gs.allowed_modules, gs.module_scopes
            FROM cerebro_auth.user_groups ug
            JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
            WHERE ug.user_id = $1
            """,
            user_id,
        )

    allowed: frozenset[str] | None = None
    shared: set[str] = set()
    if access_level == "admin":
        modules = set(ALL_MODULES)  # administrators are never scoped
    elif access_level == "owner":
        modules = {m for row in groups for m in (row["allowed_modules"] or [])}
        if token_modules is not None:
            modules &= set(token_modules)
        base: set[str] | None = None
        for row in groups:
            named = _named(_json(row["module_scopes"]))
            if named is not None:
                base = (base or set()) | set(named)
        narrow = _named(token_scopes)
        if narrow is not None:
            base = set(narrow) if base is None else base & set(narrow)
        allowed = None if base is None else frozenset(base)
    else:  # user
        if token_modules is not None:
            modules = set(token_modules)
        else:
            modules = set(ALL_MODULES) if user_id is not None else set()
        narrow = _named(token_scopes)
        allowed = None if narrow is None else frozenset(narrow)
        for row in groups:
            if THIS_MODULE in (row["allowed_modules"] or []):
                shared.update(_named(_json(row["module_scopes"])) or [])
        if allowed is not None:
            shared &= allowed

    if THIS_MODULE not in modules:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"token '{name}' is not authorized for the 'calendar' module",
        )

    owner_filter: dict[str, Any] | None = None
    if access_level == "user" and user_id is not None:
        owner_filter = {"user_id": user_id}
    elif access_level == "owner":
        mates = await pool.fetch(
            """
            SELECT DISTINCT ug2.user_id
            FROM cerebro_auth.user_groups ug1
            JOIN cerebro_auth.user_groups ug2 ON ug2.group_id = ug1.group_id
            WHERE ug1.user_id = $1
            """,
            user_id,
        )
        owner_filter = {"user_id_in": [r["user_id"] for r in mates]}

    if access_level == "admin":
        scopes = scopes | {"admin"}
    return Principal(
        name=name,
        scopes=frozenset(scopes),
        access_level=access_level,
        user_id=user_id,
        allowed_calendars=allowed,
        owner_filter=owner_filter,
        shared_calendars=frozenset(shared),
        modules=frozenset(modules),
        token_modules=None if token_modules is None else tuple(token_modules),
        token_scopes=token_scopes,
    )


async def load_viewer(pool: asyncpg.Pool, user_id: uuid.UUID) -> Principal | None:
    """Who a feed speaks for, with the access the user has now. None for a user who was revoked or
    disabled, or who no longer has the `calendar` module."""
    row = await pool.fetchrow(
        "SELECT name, access_level FROM cerebro_auth.users WHERE id = $1 AND revoked_at IS NULL", user_id
    )
    if row is None or row["access_level"] not in VALID_ACCESS_LEVELS:
        return None
    try:
        return await _resolve(
            pool,
            name=row["name"],
            user_id=user_id,
            access_level=row["access_level"],
            scopes={"read"},
            token_modules=None,
            token_scopes={},
        )
    except HTTPException:
        return None


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
) -> Principal:
    """401 for a missing or dead token, 403 for one without the `calendar` module."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="missing or invalid Authorization: Bearer <token>",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized
    token = authorization[len("Bearer ") :]
    if secrets.compare_digest(token.encode("utf-8"), request.app.state.settings.api_token.encode("utf-8")):
        return Principal(ROOT_TOKEN_NAME, frozenset(VALID_SCOPES), "admin", None, None, None, is_root=True)

    pool: asyncpg.Pool = request.app.state.pool
    row = await pool.fetchrow(
        """
        SELECT t.name AS token_name, t.user_id, t.scopes,
               t.access_level AS token_access_level,
               t.allowed_modules, t.module_scopes,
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
    has_user = row["user_id"] is not None
    level = row["user_access_level"] if has_user else row["token_access_level"]
    if level not in VALID_ACCESS_LEVELS:
        raise unauthorized
    return await _resolve(
        pool,
        name=row["user_name"] if has_user else row["token_name"],
        user_id=row["user_id"],
        access_level=level,
        scopes=set(row["scopes"] or []),
        token_modules=row["allowed_modules"],
        token_scopes=_json(row["module_scopes"]) or {},
    )


async def require_read(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    if not principal.has_scope("read"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"token '{principal.name}' is missing required scope 'read'")
    return principal


async def require_write(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    if not principal.has_scope("write"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"token '{principal.name}' is missing required scope 'write'")
    return principal
