"""FastAPI app: users, groups (+ group module scopes/membership), and API
tokens -- cerebro-auth is the ecosystem's source of truth for identity
(ecosistema-cerebro, step 5).

Auth: every endpoint except `/login` and `/health` requires `Authorization:
Bearer <token>` AND that the resolved principal have `access_level == 'admin'`
(see `cerebro_auth.auth.require_admin`) -- unlike the other three services,
cerebro-auth has no read/write/admin *scope* gate of its own to enforce here;
the `scopes` (read/write) carried by a token are data this service manages on
behalf of the other services, not something that gates cerebro-auth's own
routes.
"""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from cerebro_auth.account import build_router as build_account_router
from cerebro_auth.auth import (
    ALL_MODULES,
    DuplicateTokenNameError,
    InvalidScopesError,
    TokenNotFoundError,
    Principal,
    create_api_token,
    get_principal,
    list_api_tokens,
    require_admin,
    require_write,
    resolve_login,
    revoke_api_token,
)
from cerebro_auth.config import Settings, get_settings, require_api_token
from cerebro_auth.db import apply_migrations, check_health, create_pool
from cerebro_auth.grants import unknown_new_grants
from cerebro_auth.oauth import build_router as build_oauth_router
from cerebro_auth.throttle import client_address
from cerebro_auth.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    AccountLockedError,
    InvalidCredentialsError,
    UserNotFoundError,
    check_user_password,
    is_master_name,
    SESSION_PREFIX,
    hash_password_async,
    password_login,
    revoke_session,
    revoke_app_passwords,
    set_user_password,
    sync_master_credentials,
)

logger = logging.getLogger("cerebro_auth.api")

Module = Literal["memory", "docs", "flows", "planner", "hooks", "calendar"]


# --------------------------------------------------------------------------- models


class StrictIn(BaseModel):
    """Same criterion as the other three services: an unknown field is a 422, it
    is never silently ignored."""

    model_config = ConfigDict(extra="forbid")


class UserCreate(StrictIn):
    name: str = Field(min_length=1, max_length=100, description="User name. It cannot be changed later.")
    email: str | None = Field(default=None, description="Contact email.")
    access_level: Literal["user", "owner", "admin"] = Field(
        default="user",
        description="`user` sees their own data, `owner` their groups', `admin` everything.",
    )
    # Optional: when given, the user can log in with username + password.
    password: SecretStr | None = Field(
        default=None,
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
        description="Lets the user sign in with name and password.",
    )


class UserOut(BaseModel):
    id: UUID
    name: str
    email: str | None
    access_level: str
    created_at: datetime
    revoked_at: datetime | None
    has_password: bool = False
    groups: list[str] = []


class UserUpdate(StrictIn):
    """The name is the user's identity (tokens, audit trail) and never changes. `active=false`
    deactivates the account (every token it owns stops working); `true` reactivates it."""

    email: str | None = Field(default=None, description="New email; an empty string clears it.")
    access_level: Literal["user", "owner", "admin"] | None = Field(default=None, description="New access level.")
    active: bool | None = Field(
        default=None,
        description="`false` deactivates the account and all its tokens; `true` reactivates it.",
    )


class GroupCreate(StrictIn):
    slug: str = Field(min_length=1, max_length=100, description="Unique identifier of the group.")
    name: str = Field(min_length=1, description="Display name.")


class GroupOut(BaseModel):
    id: UUID
    slug: str
    name: str
    created_at: datetime


class GroupUpdate(StrictIn):
    name: str = Field(min_length=1, description="New display name.")


class GroupDetailOut(GroupOut):
    members: list[str]
    allowed_modules: list[str] | None
    module_scopes: dict[str, Any]


class GroupScopesIn(StrictIn):
    allowed_modules: list[Module] = Field(min_length=1, description="Modules the group can use.")
    module_scopes: dict[str, Any] | None = Field(
        default=None,
        description="Narrows access within a module, for example `{\"memory\": {\"contexts\": [\"my-project\"]}}`.",
    )


class GroupScopesOut(BaseModel):
    group_id: UUID
    allowed_modules: list[str]
    module_scopes: dict[str, Any]


class GroupMemberIn(StrictIn):
    user: str = Field(min_length=1, description="Name of the user.")


class TokenCreate(StrictIn):
    name: str = Field(
        min_length=1,
        max_length=100,
        description=(
            "Name of the token, unique among active tokens. It is recorded as the author. Names "
            "starting with `session:` are reserved for sign-ins."
        ),
    )
    scopes: list[Literal["read", "write"]] = Field(
        min_length=1,
        description="What the token may do: `read`, `write` or both.",
    )
    allowed_modules: list[Module] | None = Field(
        default=None,
        description=(
            "Modules the token can use. Required for a service token that is not `admin`. An "
            "administrator is never limited: leave it out, or name every module."
        ),
    )
    module_scopes: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Narrows access within a module, for example `{\"memory\": {\"contexts\": [\"my-project\"]}}`. "
            "Not allowed for an administrator."
        ),
    )
    user: str | None = Field(default=None, description="User who owns the token. Leave it out for a service token.")
    access_level: Literal["user", "owner", "admin"] | None = Field(
        default=None,
        description=(
            "Only for service tokens, and required there: `owner` or `admin` (a new service token "
            "cannot be `user`). A user's token takes the user's level."
        ),
    )
    value: str | None = Field(default=None, min_length=1, description="Secret to use instead of a generated one.")


class TokenOut(BaseModel):
    id: UUID
    name: str
    user_id: UUID | None
    scopes: list[str]
    access_level: str | None
    allowed_modules: list[str] | None
    module_scopes: dict[str, Any]
    created_at: datetime
    revoked_at: datetime | None
    expires_at: datetime | None = None
    disabled_at: datetime | None = None


class TokenToggle(StrictIn):
    active: bool = Field(description="`true` enables the token, `false` disables it.")


class TokenCreateOut(TokenOut):
    token: str


class LoginIn(StrictIn):
    token: str = Field(min_length=1, description="The token to check.")


class LoginOut(BaseModel):
    name: str
    access_level: str
    allowed_modules: list[str] | None


class PasswordLoginIn(StrictIn):
    name: str = Field(min_length=1, max_length=100, description="User name.")
    password: SecretStr = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, description="Password of the user.")
    # True for the CLI: a session with no expiry, ended only by revoking it.
    remember: bool = Field(default=False, description="Make a session that does not expire, ended only by revoking it.")
    # Where the session is opened from. Only "portal" sessions can confirm an OAuth connection.
    origin: Literal["portal", "cli"] | None = Field(
        default=None,
        description="Where the session is opened from, shown in the session list. Only a `portal` session can confirm an MCP connection.",
    )


class PasswordLoginOut(LoginOut):
    token: str
    expires_at: datetime | None


class PasswordSetIn(StrictIn):
    password: SecretStr = Field(
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
        description="New password.",
    )
    # Required when a non-admin user changes their own password; checked whenever it is
    # given for the caller's own.
    current_password: SecretStr | None = Field(
        default=None,
        max_length=MAX_PASSWORD_LENGTH,
        description="Your current password. Required to change your own unless you are an admin.",
    )


# --------------------------------------------------------------------------- backup


def pg_dump_target(dsn: str) -> tuple[str, dict[str, str]]:
    """The connection string and environment for `pg_dump`: the password travels in `PGPASSWORD`,
    never on the command line, which every process of the host can read."""
    parts = urlsplit(dsn)
    userinfo, at, hosts = parts.netloc.rpartition("@")
    user, colon, secret = userinfo.partition(":")
    password = unquote(secret) if colon else None
    query = parse_qsl(parts.query, keep_blank_values=True)
    for key, value in query:
        if key == "password":
            password = value
    query = [(key, value) for key, value in query if key != "password"]
    clean = parts._replace(netloc=f"{user}{at}{hosts}", query=urlencode(query, quote_via=quote))
    env = dict(os.environ)
    if password is not None:
        env["PGPASSWORD"] = password
    return urlunsplit(clean), env


# --------------------------------------------------------------------------- app wiring


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)

        if await sync_master_credentials(pool, settings):
            logger.warning("the master credentials changed: its sessions and connections were closed")

        app.state.pool = pool
        app.state.settings = settings
        try:
            yield
        finally:
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-auth", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default 422 body echoes the rejected `input` back. On this service
        # that can be a password, so the echo is dropped (`input`/`ctx`/`url`).
        errors = [{k: v for k, v in e.items() if k not in ("input", "ctx", "url")} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})

    # ---------------------------------------------------------------- dependencies

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    # ---------------------------------------------------------------- health

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        ok = await check_health(request.app.state.pool)
        if not ok:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unreachable")
        return {"status": "ok"}

    # ---------------------------------------------------------------- OAuth (MCP connectors)

    app.include_router(build_oauth_router(get_pool, settings))

    # ---------------------------------------------------------------- login

    @app.post(
        "/login",
        response_model=LoginOut,
        tags=["Sessions"],
        summary="Check a token",
        description="Says who a token belongs to and what it can access. Needs no `Authorization` header.",
    )
    async def login(body: LoginIn, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        resolved = await resolve_login(pool, settings, body.token)
        if resolved is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or revoked token")
        return LoginOut(
            name=resolved.name,
            access_level=resolved.access_level,
            allowed_modules=sorted(resolved.allowed_modules) if resolved.allowed_modules is not None else None,
        )

    @app.post(
        "/login/password",
        response_model=PasswordLoginOut,
        tags=["Sessions"],
        summary="Sign in with a password",
        description=(
            "Returns a session token. After too many failed attempts further ones are refused for a "
            "while (429)."
        ),
    )
    async def login_password(body: PasswordLoginIn, request: Request, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        """Username + password login. Returns a session token that expires after
        `session_ttl_hours`, or, with `remember`, one that does not expire
        (`expires_at` is null). Any failure (unknown user, wrong password, revoked
        user, user with no password) answers the same 401; too many failures
        answer 429 with `Retry-After`."""
        try:
            result = await password_login(
                pool,
                settings,
                body.name,
                body.password.get_secret_value(),
                body.remember,
                body.origin,
                client_address(request, settings),
            )
        except AccountLockedError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"too many failed attempts, try again in {exc.retry_after} seconds",
                headers={"Retry-After": str(exc.retry_after)},
            ) from exc
        except InvalidCredentialsError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid username or password"
            ) from exc
        return PasswordLoginOut(**result)

    @app.post(
        "/logout",
        tags=["Sessions"],
        summary="Sign out",
        description="Revokes the session token used for this request. Other tokens are revoked by name.",
    )
    async def logout(
        principal: Annotated[Principal, Depends(get_principal)],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
    ):
        """Revoke the session token used for this request. Only session tokens
        (minted by a password login) can be logged out; any other token is
        revoked by name with `DELETE /tokens/{name}`."""
        token = (authorization or "")[len("Bearer ") :]
        if principal.is_root or not await revoke_session(pool, token):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="this token is not a session token; revoke it by name with DELETE /tokens/{name}",
            )
        return {"status": "logged_out"}

    # ---------------------------------------------------------------- my account

    app.include_router(build_account_router(get_pool, settings))

    # ---------------------------------------------------------------- users

    @app.post(
        "/users",
        status_code=status.HTTP_201_CREATED,
        response_model=UserOut,
        dependencies=[Depends(require_admin)],
        tags=["Users"],
        summary="Create a user",
        description="Creates a user. With a password, the user can sign in. Admins only.",
    )
    async def create_user(body: UserCreate, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        if is_master_name(settings, body.name):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"'{body.name}' is the master user defined in the server environment",
            )
        try:
            row = await pool.fetchrow(
                """
                INSERT INTO users (name, email, access_level, password_hash)
                VALUES ($1, $2, $3, $4)
                RETURNING id, name, email, access_level, created_at, revoked_at,
                          (password_hash IS NOT NULL) AS has_password
                """,
                body.name,
                body.email,
                body.access_level,
                await hash_password_async(body.password.get_secret_value()) if body.password is not None else None,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"a user named '{body.name}' already exists",
            ) from exc
        return dict(row)

    @app.get(
        "/users",
        response_model=list[UserOut],
        dependencies=[Depends(require_admin)],
        tags=["Users"],
        summary="List users",
        description="Every user with their groups. Admins only.",
    )
    async def list_users(pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        rows = await pool.fetch(
            """
            SELECT u.id, u.name, u.email, u.access_level, u.created_at, u.revoked_at,
                   (u.password_hash IS NOT NULL) AS has_password,
                   COALESCE((SELECT array_agg(g.slug ORDER BY g.slug) FROM user_groups ug
                             JOIN groups g ON g.id = ug.group_id WHERE ug.user_id = u.id), '{}') AS groups
            FROM users u ORDER BY u.created_at
            """
        )
        return [dict(r) for r in rows]

    @app.patch(
        "/users/{name}",
        response_model=UserOut,
        dependencies=[Depends(require_admin)],
        tags=["Users"],
        summary="Edit a user",
        description=(
            "Changes email or access level, or deactivates the account. The last active admin cannot "
            "be removed. Admins only."
        ),
    )
    async def update_user(name: Annotated[str, Path(description="Name of the user.")], body: UserUpdate, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        """Portal-only (no client/MCP/CLI mirror). Refuses to leave the system without an
        active admin: demoting or deactivating the last one is a 409."""
        if body.email is None and body.access_level is None and body.active is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="nothing to update")
        async with pool.acquire() as conn:
            async with conn.transaction():
                user = await conn.fetchrow(
                    "SELECT id, access_level, revoked_at FROM users WHERE name = $1 FOR UPDATE", name
                )
                if user is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no user named '{name}'")
                is_active_admin = user["access_level"] == "admin" and user["revoked_at"] is None
                stays_active_admin = (
                    (body.access_level or user["access_level"]) == "admin"
                    and (body.active if body.active is not None else user["revoked_at"] is None)
                )
                if is_active_admin and not stays_active_admin:
                    others = await conn.fetchval(
                        "SELECT count(*) FROM users WHERE access_level = 'admin' AND revoked_at IS NULL AND id <> $1",
                        user["id"],
                    )
                    if others == 0:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="this is the last active admin - promote another user first",
                        )
                sets: list[str] = []
                params: list[Any] = []
                if body.email is not None:
                    params.append(body.email.strip() or None)
                    sets.append(f"email = ${len(params)}")
                if body.access_level is not None:
                    params.append(body.access_level)
                    sets.append(f"access_level = ${len(params)}")
                if body.active is not None:
                    sets.append("revoked_at = NULL" if body.active else "revoked_at = COALESCE(revoked_at, now())")
                params.append(user["id"])
                await conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ${len(params)}", *params)
                if body.active is False:
                    # For good: reactivating the account does not bring its devices back.
                    await revoke_app_passwords(conn, user["id"])
                row = await conn.fetchrow(
                    """
                    SELECT u.id, u.name, u.email, u.access_level, u.created_at, u.revoked_at,
                           (u.password_hash IS NOT NULL) AS has_password,
                           COALESCE((SELECT array_agg(g.slug ORDER BY g.slug) FROM user_groups ug
                                     JOIN groups g ON g.id = ug.group_id WHERE ug.user_id = u.id), '{}') AS groups
                    FROM users u WHERE u.id = $1
                    """,
                    user["id"],
                )
        return dict(row)

    @app.post(
        "/users/{name}/password",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["Users"],
        summary="Set a password",
        description=(
            "Sets the password of a user. You can change your own with the current one; only admins "
            "can change other people's."
        ),
    )
    async def set_password(
        name: Annotated[str, Path(description="Name of the user.")],
        body: PasswordSetIn,
        request: Request,
        principal: Annotated[Principal, Depends(get_principal)],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    ):
        """Set a user's password. An admin may set anyone's. A non-admin may only
        change their own, and must prove the current one (which counts toward the
        same lockout as a login); an admin changing their own has it checked too when
        they send it. Every session of the user is closed, OAuth connections included."""
        require_write(principal)
        own = not principal.is_root and principal.name == name
        if not principal.is_admin:
            if not own:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail="only an admin can set another user's password"
                )
            if body.current_password is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="current_password is required to change your own password",
                )
        if own and body.current_password is not None:
            try:
                await check_user_password(
                    pool,
                    settings,
                    name,
                    body.current_password.get_secret_value(),
                    client_address(request, settings),
                )
            except AccountLockedError as exc:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"too many failed attempts, try again in {exc.retry_after} seconds",
                    headers={"Retry-After": str(exc.retry_after)},
                ) from exc
            except InvalidCredentialsError as exc:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail="current password is incorrect"
                ) from exc
        try:
            await set_user_password(pool, name, body.password.get_secret_value())
        except UserNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no user named '{name}'") from exc

    # ---------------------------------------------------------------- groups

    @app.post(
        "/groups",
        status_code=status.HTTP_201_CREATED,
        response_model=GroupOut,
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Create a group",
        description="Creates a group of users. Admins only.",
    )
    async def create_group(body: GroupCreate, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        try:
            row = await pool.fetchrow(
                "INSERT INTO groups (slug, name) VALUES ($1, $2) RETURNING id, slug, name, created_at",
                body.slug,
                body.name,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"a group with slug '{body.slug}' already exists",
            ) from exc
        return dict(row)

    async def _get_group_id(pool: asyncpg.Pool, slug: str) -> UUID:
        group = await pool.fetchrow("SELECT id FROM groups WHERE slug = $1", slug)
        if group is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no group with slug '{slug}'")
        return group["id"]

    @app.get(
        "/groups",
        response_model=list[GroupDetailOut],
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="List groups",
        description="Every group with its members and the access it grants. Admins only.",
    )
    async def list_groups(pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        """Portal-only: every group with its members and the modules/scopes it grants."""
        rows = await pool.fetch(
            """
            SELECT g.id, g.slug, g.name, g.created_at, gs.allowed_modules, gs.module_scopes,
                   COALESCE((SELECT array_agg(u.name ORDER BY u.name) FROM user_groups ug
                             JOIN users u ON u.id = ug.user_id WHERE ug.group_id = g.id), '{}') AS members
            FROM groups g LEFT JOIN group_scopes gs ON gs.group_id = g.id
            ORDER BY g.created_at
            """
        )
        out = []
        for r in rows:
            d = dict(r)
            ms = d["module_scopes"]
            d["module_scopes"] = (json.loads(ms) if isinstance(ms, str) else ms) or {}
            out.append(d)
        return out

    @app.patch(
        "/groups/{slug}",
        response_model=GroupOut,
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Rename a group",
        description="Changes the name of a group. Admins only.",
    )
    async def update_group(slug: Annotated[str, Path(description="Slug of the group.")], body: GroupUpdate, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        row = await pool.fetchrow(
            "UPDATE groups SET name = $1 WHERE slug = $2 RETURNING id, slug, name, created_at", body.name, slug
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no group with slug '{slug}'")
        return dict(row)

    @app.delete(
        "/groups/{slug}",
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Delete a group",
        description="Deletes a group, its memberships and its access. The users stay. Admins only.",
    )
    async def delete_group(slug: Annotated[str, Path(description="Slug of the group.")], pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        """Memberships and the group's scopes go with it (FK cascade); the users stay."""
        deleted = await pool.fetchval("DELETE FROM groups WHERE slug = $1 RETURNING id", slug)
        if deleted is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no group with slug '{slug}'")
        return {"slug": slug, "status": "deleted"}

    @app.delete(
        "/groups/{slug}/members/{user}",
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Remove a member",
        description="Takes a user out of a group. Admins only.",
    )
    async def remove_group_member(slug: Annotated[str, Path(description="Slug of the group.")], user: Annotated[str, Path(description="Name of the user.")], pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        group_id = await _get_group_id(pool, slug)
        removed = await pool.fetchval(
            "DELETE FROM user_groups WHERE group_id = $1 AND user_id = (SELECT id FROM users WHERE name = $2) "
            "RETURNING user_id",
            group_id,
            user,
        )
        if removed is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"'{user}' is not a member of '{slug}'")
        return {"group": slug, "user": user, "status": "removed"}

    @app.post(
        "/groups/{slug}/scopes",
        response_model=GroupScopesOut,
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Set the access of a group",
        description="Replaces the modules and scopes the group grants. Admins only.",
    )
    async def set_group_scopes(
        slug: Annotated[str, Path(description="Slug of the group.")],
        body: GroupScopesIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    ):
        group_id = await _get_group_id(pool, slug)
        if "calendar" in (body.module_scopes or {}):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="calendars are personal: a group grants the calendar module, never calendars",
            )
        unknown = await unknown_new_grants(pool, group_id, body.module_scopes or {})
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"cannot grant what does not exist: {', '.join(unknown)} - create it first",
            )
        row = await pool.fetchrow(
            """
            INSERT INTO group_scopes (group_id, allowed_modules, module_scopes)
            VALUES ($1, $2, $3)
            ON CONFLICT (group_id) DO UPDATE
                SET allowed_modules = EXCLUDED.allowed_modules,
                    module_scopes = EXCLUDED.module_scopes
            RETURNING group_id, allowed_modules, module_scopes
            """,
            group_id,
            list(body.allowed_modules),
            json.dumps(body.module_scopes or {}),
        )
        data = dict(row)
        data["module_scopes"] = json.loads(data["module_scopes"]) if isinstance(data["module_scopes"], str) else data["module_scopes"]
        return data

    @app.post(
        "/groups/{slug}/members",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_admin)],
        tags=["Groups"],
        summary="Add a member",
        description="Adds a user to a group. Admins only.",
    )
    async def add_group_member(
        slug: Annotated[str, Path(description="Slug of the group.")],
        body: GroupMemberIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    ):
        group_id = await _get_group_id(pool, slug)
        user = await pool.fetchrow("SELECT id FROM users WHERE name = $1", body.user)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no user named '{body.user}'")

        await pool.execute(
            """
            INSERT INTO user_groups (user_id, group_id) VALUES ($1, $2)
            ON CONFLICT (user_id, group_id) DO NOTHING
            """,
            user["id"],
            group_id,
        )
        return {"group": slug, "user": body.user, "status": "member"}

    # ---------------------------------------------------------------- tokens

    @app.post(
        "/tokens",
        status_code=status.HTTP_201_CREATED,
        response_model=TokenCreateOut,
        dependencies=[Depends(require_admin)],
        tags=["Tokens"],
        summary="Create a token",
        description=(
            "Creates an API token, for a user or for a service. The secret is returned only once. "
            "An administrator's token cannot be limited to some modules or scopes, and a service "
            "token cannot have the `user` level. Admins only."
        ),
    )
    async def create_token(body: TokenCreate, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        def refuse(detail: str) -> HTTPException:
            return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)

        if body.name.startswith(SESSION_PREFIX):
            raise refuse(f"token names starting with '{SESSION_PREFIX}' are reserved for sign-ins")
        allowed_modules = body.allowed_modules
        if body.user is not None:
            if body.access_level is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"access_level is inherited from user '{body.user}' and must not be set on the "
                        "token itself - omit it, or omit 'user' to create a service/root-adjacent token "
                        "whose access_level is set directly"
                    ),
                )
            user_row = await pool.fetchrow("SELECT id, access_level FROM users WHERE name = $1", body.user)
            if user_row is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no user named '{body.user}'")
            user_id = user_row["id"]
            access_level = None
            level = user_row["access_level"]
        else:
            if body.access_level is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "access_level is required when creating a token with no 'user' - a "
                        "service/root-adjacent token has no user to inherit it from"
                    ),
                )
            if body.access_level == "user":
                raise refuse(
                    "a service token (no 'user') cannot have access_level 'user': create it for a user "
                    "instead (pass 'user'), or choose 'owner' or 'admin'"
                )
            if body.allowed_modules is None and body.access_level != "admin":
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "allowed_modules is required when creating a token with no 'user' - a "
                        "service/root-adjacent token is the sole source of its own module scope"
                    ),
                )
            user_id = None
            access_level = level = body.access_level

        if level == "admin":
            if body.module_scopes or (allowed_modules is not None and set(allowed_modules) != ALL_MODULES):
                raise refuse(
                    "administrators are never limited by module, context or category: leave out "
                    "'module_scopes' and 'allowed_modules' (or name every module)"
                )
            if body.user is None:
                allowed_modules = sorted(ALL_MODULES)  # a token with no user stores its modules

        try:
            created = await create_api_token(
                pool,
                name=body.name,
                scopes=body.scopes,
                user_id=user_id,
                access_level=access_level,
                allowed_modules=allowed_modules,
                module_scopes=body.module_scopes,
                value=body.value,
            )
        except InvalidScopesError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        except DuplicateTokenNameError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"an active token named '{exc}' already exists - revoke it first",
            ) from exc
        return TokenCreateOut(**created)

    @app.get(
        "/tokens",
        response_model=list[TokenOut],
        dependencies=[Depends(require_admin)],
        tags=["Tokens"],
        summary="List tokens",
        description="Every token, without its secret. Admins only.",
    )
    async def list_tokens(pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        return await list_api_tokens(pool)

    @app.patch(
        "/tokens/{token_id}",
        response_model=TokenOut,
        dependencies=[Depends(require_admin)],
        tags=["Tokens"],
        summary="Turn a token on or off",
        description=(
            "Disables or enables a token without changing its secret. A revoked token cannot be "
            "turned on again. Admins only."
        ),
    )
    async def set_token_active(token_id: Annotated[UUID, Path(description="Id of the token.")], body: TokenToggle, pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        """Portal-only (no client/MCP/CLI mirror): switch a token off (`disabled_at = now()`) or back
        on (`disabled_at = NULL`); the secret never changes. Different from revoking, which is
        permanent: a revoked token cannot be switched (409)."""
        row = await pool.fetchrow(
            f"""
            UPDATE api_tokens SET disabled_at = {"NULL" if body.active else "COALESCE(disabled_at, now())"}
            WHERE id = $1 AND revoked_at IS NULL
            RETURNING id, name, user_id, scopes, access_level, allowed_modules, module_scopes,
                      created_at, revoked_at, expires_at, disabled_at
            """,
            token_id,
        )
        if row is None:
            exists = await pool.fetchval("SELECT 1 FROM api_tokens WHERE id = $1", token_id)
            if exists:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this token is revoked for good and cannot be switched")
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such token")
        data = dict(row)
        ms = data["module_scopes"]
        data["module_scopes"] = (json.loads(ms) if isinstance(ms, str) else ms) or {}
        return data

    @app.delete(
        "/tokens/{name}",
        response_model=TokenOut,
        dependencies=[Depends(require_admin)],
        tags=["Tokens"],
        summary="Revoke a token",
        description="Revokes the active token with this name, for good. Admins only.",
    )
    async def revoke_token(name: Annotated[str, Path(description="Name of the token.")], pool: Annotated[asyncpg.Pool, Depends(get_pool)]):
        try:
            return await revoke_api_token(pool, name)
        except TokenNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"no active token named '{exc}'") from exc

    # ---------------------------------------------------------------- backup

    @app.post(
        "/backup",
        dependencies=[Depends(require_admin)],
        tags=["Backup"],
        summary="Download a database backup",
        description="Streams a SQL dump of the whole database as a file download. Admins only.",
    )
    async def backup(request: Request) -> StreamingResponse:
        dsn, env = pg_dump_target(request.app.state.settings.database_url)
        try:
            proc = await asyncio.create_subprocess_exec(
                "pg_dump",
                dsn,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="pg_dump is not available in this deployment",
            ) from exc

        assert proc.stdout is not None and proc.stderr is not None
        # Read while dumping: a full stderr pipe would stall pg_dump.
        errors = asyncio.create_task(proc.stderr.read())

        async def failure() -> str | None:
            """What went wrong, once pg_dump is over; None when the dump is complete."""
            if await proc.wait() == 0:
                await errors
                return None
            message = (await errors).decode(errors="replace")
            logger.error("pg_dump exited with status %s: %s", proc.returncode, message)
            return message

        # Fail with a status while one can still be sent: before the first byte.
        first = await proc.stdout.read(65536)
        if not first and await failure() is not None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="the backup failed; see the service log",
            )

        async def stream() -> AsyncIterator[bytes]:
            assert proc.stdout is not None
            chunk = first
            try:
                while chunk:
                    yield chunk
                    chunk = await proc.stdout.read(65536)
                if await failure() is not None:
                    # Break the response: ending it normally would pass a truncated file as a backup.
                    raise RuntimeError("the backup failed after it started")
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()

        filename = f"cerebro-backup-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.sql"
        return StreamingResponse(
            stream(),
            media_type="application/sql",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    return app


app = create_app()
