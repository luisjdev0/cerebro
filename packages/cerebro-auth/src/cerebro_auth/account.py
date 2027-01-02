"""Self-service "My account": the caller's own profile and sessions.

Everything here is scoped to the identity behind the bearer token -- the `user_id` of that
token, or the master user's name for the master, who has no user row. No route takes a user.
Reading works with any token of the account; changing anything needs a session token (from a
password or OAuth login), so an API token handed to an agent cannot rewrite the account or
close the person's sessions.

What the list calls a session is one of two things: a live session token, or an OAuth
connection (a live refresh token), which stays listed and closable after its access session
has expired.
"""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from cerebro_auth.auth import Principal, get_principal, hash_token
from cerebro_auth.config import Settings
from cerebro_auth.passwords import SESSION_PREFIX, is_master_name, lock_account

MAX_EMAIL_LENGTH = 254
# Deliberately loose: one "@", no spaces, a dot in the domain. Nothing is sent to it.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class MeOut(BaseModel):
    name: str
    email: str | None
    access_level: str
    groups: list[str]
    created_at: datetime | None
    # The master user lives in the server environment: no email, no password change.
    master: bool


class MeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(description="Your email; null or an empty string clears it.")


class SessionOut(BaseModel):
    id: UUID
    origin: str | None
    current: bool
    created_at: datetime
    expires_at: datetime | None


class SessionsClosedOut(BaseModel):
    closed: int


# App passwords let a calendar app reach the person's calendars over CalDAV (served by
# cerebro-calendar). They open nothing else: they are not tokens and no login takes them.
MAX_APP_PASSWORDS = 30
# 32 characters that are hard to mistake for one another: 24 of them are 120 bits.
_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"

DeviceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f]+$")]


class AppPasswordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DeviceName = Field(description="What the device is called, such as `My iPhone`.")
    include_dates: bool = Field(default=True, description="Also show it task due dates and project and stage target dates, read-only.")


class AppPasswordOut(BaseModel):
    id: UUID
    name: str
    include_dates: bool
    created_at: datetime
    last_used_at: datetime | None


class AppPasswordList(BaseModel):
    items: list[AppPasswordOut]
    username: str  # what the app asks for, with the password
    server_url: str | None  # the public address of the deployment, when it is set


class AppPasswordCreated(AppPasswordOut):
    password: str  # shown only here
    username: str
    server_url: str | None


def generate_app_password() -> str:
    text = "".join(secrets.choice(_ALPHABET) for _ in range(24))
    return "-".join(text[i : i + 4] for i in range(0, 24, 4))


def hash_app_password(password: str) -> str:
    """The stored form, as cerebro-calendar computes it from what an app sends. The secret is long
    and random, so a fast hash is enough."""
    return hashlib.sha256(password.replace("-", "").replace(" ", "").lower().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Account:
    user_id: UUID | None  # None for the master
    name: str
    access_level: str
    token_hash: str
    is_session: bool

    @property
    def master(self) -> bool:
        return self.user_id is None


@dataclass(frozen=True)
class _Entry:
    out: SessionOut
    token_hash: str | None  # the access session, if there is still one
    connection_id: UUID | None  # set for an OAuth connection


async def _entries(conn: asyncpg.Connection, account: Account) -> list[_Entry]:
    """The open sessions and connections of one account, the caller's first, then newest."""
    if account.master:
        # Named `session:<master>:<hex>`, with no owning user.
        mine = "t.user_id IS NULL AND t.access_level = 'admin' AND left(t.name, length($1)) = $1 AND strpos(substr(t.name, length($1) + 1), ':') = 0"
        key: Any = f"{SESSION_PREFIX}{account.name}:"
    else:
        mine = f"t.user_id = $1 AND left(t.name, {len(SESSION_PREFIX)}) = '{SESSION_PREFIX}'"
        key = account.user_id
    connections = await conn.fetch(
        """
        SELECT r.connection_id, r.created_at, r.expires_at, r.session_token_hash, s.token_hash
        FROM oauth_refresh_tokens r LEFT JOIN api_tokens s ON s.token_hash = r.session_token_hash
        WHERE r.user_name = $1 AND r.is_master = $2 AND (r.expires_at IS NULL OR r.expires_at > now())
          AND s.revoked_at IS NULL AND s.disabled_at IS NULL
        """,
        account.name,
        account.master,
    )
    linked = [r["session_token_hash"] for r in connections if r["session_token_hash"]]
    sessions = await conn.fetch(
        f"""
        SELECT t.id, t.token_hash, t.origin, t.created_at, t.expires_at
        FROM api_tokens t
        WHERE {mine} AND t.revoked_at IS NULL AND t.disabled_at IS NULL
          AND (t.expires_at IS NULL OR t.expires_at > now())
          AND NOT (t.token_hash = ANY($2::text[]))
        """,
        key,
        linked,
    )
    entries = [
        _Entry(
            SessionOut(
                id=r["connection_id"],
                origin="mcp",
                current=r["token_hash"] == account.token_hash,
                created_at=r["created_at"],
                expires_at=r["expires_at"],
            ),
            r["token_hash"],
            r["connection_id"],
        )
        for r in connections
    ] + [
        _Entry(
            SessionOut(
                id=r["id"],
                origin=r["origin"],
                current=r["token_hash"] == account.token_hash,
                created_at=r["created_at"],
                expires_at=r["expires_at"],
            ),
            r["token_hash"],
            None,
        )
        for r in sessions
    ]
    return sorted(entries, key=lambda e: (e.out.current, e.out.created_at), reverse=True)


def build_router(get_pool: Any, settings: Settings) -> APIRouter:
    router = APIRouter()

    async def current_account(
        request: Request,
        principal: Annotated[Principal, Depends(get_principal)],
        authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
    ) -> Account:
        no_account = HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="this token does not belong to a user account"
        )
        if principal.is_root:
            raise no_account
        token_hash = hash_token((authorization or "")[len("Bearer ") :])
        pool: asyncpg.Pool = get_pool(request)
        row = await pool.fetchrow(
            """
            SELECT t.name AS token_name, t.user_id, u.name, u.access_level
            FROM api_tokens t LEFT JOIN users u ON u.id = t.user_id WHERE t.token_hash = $1
            """,
            token_hash,
        )
        if row is None:
            raise no_account
        is_session = row["token_name"].startswith(SESSION_PREFIX)
        if row["user_id"] is not None:
            return Account(row["user_id"], row["name"], row["access_level"], token_hash, is_session)
        # The master has no user row: the name is embedded in the session's own.
        name = row["token_name"][len(SESSION_PREFIX) :].rsplit(":", 1)[0]
        if not (is_session and principal.is_admin and is_master_name(settings, name)):
            raise no_account
        return Account(None, name, "admin", token_hash, True)

    async def signed_in(account: Annotated[Account, Depends(current_account)]) -> Account:
        if not account.is_session:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="this needs a session token (sign in with your password), not an API token",
            )
        return account

    async def _profile(pool: asyncpg.Pool, account: Account) -> MeOut:
        if account.master:
            return MeOut(
                name=account.name, email=None, access_level="admin", groups=[], created_at=None, master=True
            )
        row = await pool.fetchrow(
            """
            SELECT u.name, u.email, u.access_level, u.created_at,
                   COALESCE((SELECT array_agg(g.name ORDER BY g.name) FROM user_groups ug
                             JOIN groups g ON g.id = ug.group_id WHERE ug.user_id = u.id), '{}') AS groups
            FROM users u WHERE u.id = $1
            """,
            account.user_id,
        )
        return MeOut(**dict(row), master=False)

    @router.get(
        "/me",
        response_model=MeOut,
        tags=["My account"],
        summary="Get my profile",
        description="The profile of whoever owns the token.",
    )
    async def get_me(request: Request, account: Annotated[Account, Depends(current_account)]):
        """The caller's own profile."""
        return await _profile(get_pool(request), account)

    @router.patch(
        "/me",
        response_model=MeOut,
        tags=["My account"],
        summary="Change my email",
        description="Changes your own email. It is contact data only. Needs a session token.",
    )
    async def update_me(request: Request, body: MeUpdate, account: Annotated[Account, Depends(signed_in)]):
        """Change the caller's own email. It is contact data only: it is not used to sign in."""
        if account.master:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="the master user is configured in the server environment and has no email",
            )
        email = (body.email or "").strip() or None
        if email and (len(email) > MAX_EMAIL_LENGTH or not _EMAIL.fullmatch(email)):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="not a valid email address")
        pool: asyncpg.Pool = get_pool(request)
        async with pool.acquire() as conn, conn.transaction():
            if email:
                # There is no unique index (existing data may repeat): the lock closes the race.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended('cerebro-auth:email:' || lower($1), 0))", email
                )
                if await conn.fetchval(
                    "SELECT 1 FROM users WHERE lower(email) = lower($1) AND id <> $2", email, account.user_id
                ):
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="that email is already in use")
            await conn.execute("UPDATE users SET email = $1 WHERE id = $2", email, account.user_id)
        return await _profile(pool, account)

    @router.get(
        "/me/sessions",
        response_model=list[SessionOut],
        tags=["My account"],
        summary="List my sessions",
        description="Your open sessions and connector connections.",
    )
    async def list_my_sessions(request: Request, account: Annotated[Account, Depends(current_account)]):
        """The caller's open sessions and OAuth connections, the one in use marked `current`."""
        async with get_pool(request).acquire() as conn:
            return [e.out for e in await _entries(conn, account)]

    @router.delete(
        "/me/sessions/{session_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["My account"],
        summary="Close one of my sessions",
        description=(
            "Closes another session or connection of yours. The current one is closed by signing "
            "out. Needs a session token."
        ),
    )
    async def close_my_session(request: Request, session_id: Annotated[UUID, Path(description="Id of the session, from the session list.")], account: Annotated[Account, Depends(signed_in)]):
        """Close one of the caller's sessions; an OAuth connection loses its refresh token too.
        The current one is closed with `POST /logout`. Anything else is a 404."""
        async with get_pool(request).acquire() as conn, conn.transaction():
            await lock_account(conn, account.name, account.master)
            entry = next((e for e in await _entries(conn, account) if e.out.id == session_id), None)
            if entry is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such session")
            if entry.out.current:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="this is the session in use: sign out instead"
                )
            if entry.connection_id is not None:
                await conn.execute("DELETE FROM oauth_refresh_tokens WHERE connection_id = $1", entry.connection_id)
            if entry.token_hash is not None:
                await conn.execute(
                    "UPDATE api_tokens SET revoked_at = now() WHERE token_hash = $1 AND revoked_at IS NULL",
                    entry.token_hash,
                )

    @router.delete(
        "/me/sessions",
        response_model=SessionsClosedOut,
        tags=["My account"],
        summary="Close all my other sessions",
        description="Closes every session and connection of yours except the one in use. Needs a session token.",
    )
    async def close_my_other_sessions(request: Request, account: Annotated[Account, Depends(signed_in)]):
        """Close every session and OAuth connection of the caller except the one in use."""
        async with get_pool(request).acquire() as conn, conn.transaction():
            await lock_account(conn, account.name, account.master)
            entries = await _entries(conn, account)
            if account.master:
                mine = "user_id IS NULL AND access_level = 'admin' AND left(name, length($1)) = $1 AND strpos(substr(name, length($1) + 1), ':') = 0"
                key: Any = f"{SESSION_PREFIX}{account.name}:"
            else:
                mine = f"user_id = $1 AND left(name, {len(SESSION_PREFIX)}) = '{SESSION_PREFIX}'"
                key = account.user_id
            # Expired and switched-off sessions included: none of them may come back.
            await conn.execute(
                f"UPDATE api_tokens SET revoked_at = now() WHERE {mine} AND revoked_at IS NULL AND token_hash <> $2",
                key,
                account.token_hash,
            )
            await conn.execute(
                "DELETE FROM oauth_refresh_tokens WHERE user_name = $1 AND is_master = $2 "
                "AND session_token_hash IS DISTINCT FROM $3",
                account.name,
                account.master,
                account.token_hash,
            )
            await conn.execute(
                "DELETE FROM oauth_codes WHERE user_name = $1 AND is_master = $2", account.name, account.master
            )
            return SessionsClosedOut(closed=sum(not e.out.current for e in entries))

    # ---------------------------------------------------------------- app passwords

    async def owner(account: Account) -> UUID:
        if account.user_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="app passwords belong to user accounts: the master user has no calendars",
            )
        return account.user_id

    def server_url() -> str | None:
        return settings.public_url.rstrip("/") or None

    @router.get(
        "/me/app-passwords",
        response_model=AppPasswordList,
        tags=["My account"],
        summary="List my app passwords",
        description="The devices that can reach your calendars over CalDAV. The passwords themselves are never shown again.",
    )
    async def list_app_passwords(request: Request, account: Annotated[Account, Depends(current_account)]):
        """The caller's app passwords that are not revoked."""
        user_id = await owner(account)
        rows = await get_pool(request).fetch(
            "SELECT id, name, include_dates, created_at, last_used_at FROM app_passwords "
            "WHERE user_id = $1 AND revoked_at IS NULL ORDER BY created_at DESC",
            user_id,
        )
        return AppPasswordList(items=[AppPasswordOut(**dict(r)) for r in rows], username=account.name, server_url=server_url())

    @router.post(
        "/me/app-passwords",
        status_code=status.HTTP_201_CREATED,
        response_model=AppPasswordCreated,
        tags=["My account"],
        summary="Create an app password",
        description=(
            "A password for one device to reach your calendars over CalDAV. It is random, shown only in this "
            "answer, and works for nothing else. Needs a session token from the portal or the CLI."
        ),
    )
    async def create_app_password(request: Request, body: AppPasswordCreate, account: Annotated[Account, Depends(signed_in)]):
        """The secret is returned once and only its hash is stored."""
        user_id = await owner(account)
        password = generate_app_password()
        async with get_pool(request).acquire() as conn, conn.transaction():
            await lock_account(conn, account.name, False)
            session = await conn.fetchrow(
                "SELECT origin FROM api_tokens WHERE token_hash = $1 AND revoked_at IS NULL", account.token_hash
            )
            if session is None:  # closed meanwhile, by a password change for one
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="the session was closed")
            # A connector must not leave a credential behind that outlives it.
            if session["origin"] == "mcp":
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="a connector cannot create app passwords")
            count = await conn.fetchval(
                "SELECT count(*) FROM app_passwords WHERE user_id = $1 AND revoked_at IS NULL", user_id
            )
            if count >= MAX_APP_PASSWORDS:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"you already have {MAX_APP_PASSWORDS} app passwords: revoke one first",
                )
            row = await conn.fetchrow(
                "INSERT INTO app_passwords (user_id, name, password_hash, include_dates) VALUES ($1, $2, $3, $4) "
                "RETURNING id, name, include_dates, created_at, last_used_at",
                user_id,
                body.name,
                hash_app_password(password),
                body.include_dates,
            )
        return AppPasswordCreated(**dict(row), password=password, username=account.name, server_url=server_url())

    @router.delete(
        "/me/app-passwords/{password_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["My account"],
        summary="Revoke an app password",
        description="The device using it stops reaching your calendars. Needs a session token.",
    )
    async def revoke_app_password(
        request: Request,
        password_id: Annotated[UUID, Path(description="Id of the app password, from the list.")],
        account: Annotated[Account, Depends(signed_in)],
    ):
        """Anything that is not a live app password of the caller is a 404."""
        user_id = await owner(account)
        done = await get_pool(request).fetchval(
            "UPDATE app_passwords SET revoked_at = now() WHERE id = $1 AND user_id = $2 AND revoked_at IS NULL RETURNING id",
            password_id,
            user_id,
        )
        if done is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such app password")

    return router
