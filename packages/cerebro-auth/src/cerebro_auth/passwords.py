"""Password hashing and password login for cerebro-auth (Phase 1A).

Hashing is argon2id (`argon2-cffi` defaults, which follow the RFC 9106 low-memory
profile). Plaintext passwords exist only inside the functions of this module for
the time it takes to hash or verify them: they are never logged, never stored,
never returned.

Login mints a *session token*: an ordinary row in `api_tokens` (so memory/docs/
flows validate it exactly like any other token, with no change to their request
path other than the `expires_at` check) that belongs to the user, inherits the
user's access level and scopes, and expires
(except a "remembered" login, which lasts until it is revoked). Session tokens are recognisable by
their name prefix `session:` -- that is how logout and password changes find
them without a schema change.

Brute-force protection (in memory, see throttle.py): an attempt is counted before the
password is checked, and 429 is answered *before* any check.

- `max_failed_attempts` failures for one name from one client address block that pair for
  `lockout_minutes`. Other addresses are not affected.
- `max_failed_attempts_per_account` failures for one name from any address block the name for
  addresses that have not signed in to it since the service started.
- `max_failed_attempts_per_address` failures from one public address block it for every name.

Unknown users, revoked users and users with no password all take the same code path as a wrong
password (a dummy hash is verified to equalise timing, and the same limits apply) so the login
endpoint does not reveal which usernames exist. argon2 runs in a small thread pool, outside the
event loop.
"""

from __future__ import annotations

import asyncio
import hmac
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from cerebro_auth.auth import ALL_MODULES, create_api_token, hash_token, resolve_effective_scope
from cerebro_auth.config import Settings
from cerebro_auth.throttle import Counters, is_public

SESSION_PREFIX = "session:"
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 256

_hasher = PasswordHasher()
# Verified against when the user does not exist / has no password, so the response
# time does not depend on whether the username is real.
_DUMMY_HASH = _hasher.hash("cerebro-dummy-password-for-timing-equalisation")

# argon2 takes tens of milliseconds and 64 MiB per call: a few threads bound both, and the event
# loop keeps answering meanwhile.
_hashing = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")

_failures = Counters()
# (name, address) pairs that have signed in: exempt from the per-account ceiling.
_known_clients: dict[tuple[str, str], None] = {}
_MAX_KNOWN_CLIENTS = 10_000


class InvalidCredentialsError(Exception):
    """Wrong username or password (deliberately indistinguishable)."""


class AccountLockedError(Exception):
    """Too many consecutive failures; `retry_after` is the seconds left."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"account locked, retry in {retry_after}s")
        self.retry_after = retry_after


class UserNotFoundError(LookupError):
    """Raised when setting the password of a user that does not exist."""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-shape verification: always performs one argon2 verification, even
    when there is no hash to check against."""
    target = password_hash or _DUMMY_HASH
    try:
        ok = _hasher.verify(target, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False
    return ok and password_hash is not None


async def hash_password_async(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_hashing, hash_password, password)


async def verify_password_async(password_hash: str | None, password: str) -> bool:
    return await asyncio.get_running_loop().run_in_executor(_hashing, verify_password, password_hash, password)


def _needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def reset_throttle() -> None:
    _failures.clear()
    _known_clients.clear()


def _unlock(name: str) -> None:
    """Forget the failures recorded against one account (a new password was set)."""
    _failures.forget_where(lambda key: key[0] != "address" and key[1] == name)


def _start_attempt(settings: Settings, name: str, client: str) -> None:
    """Refuse (429) or count one attempt. Nothing is awaited between the two, so parallel
    requests cannot all pass the check."""
    keys = [(("client", name, client), settings.max_failed_attempts)]
    if (name, client) not in _known_clients:
        keys.append((("account", name), settings.max_failed_attempts_per_account))
    if is_public(client):
        keys.append((("address", client), settings.max_failed_attempts_per_address))
    wait = max(_failures.wait(key) for key, _ in keys)
    if wait:
        raise AccountLockedError(wait)
    for key, limit in keys:
        _failures.add(key, limit, settings.lockout_minutes * 60)


def _attempt_succeeded(settings: Settings, name: str, client: str) -> None:
    _failures.forget(("client", name, client))
    if (name, client) not in _known_clients:
        _failures.refund(("account", name), settings.max_failed_attempts_per_account)
        if len(_known_clients) >= _MAX_KNOWN_CLIENTS:
            del _known_clients[next(iter(_known_clients))]
        _known_clients[(name, client)] = None
    _failures.refund(("address", client), settings.max_failed_attempts_per_address)


async def check_user_password(
    pool: asyncpg.Pool, settings: Settings, name: str, password: str, client: str = ""
) -> asyncpg.Record:
    """Verify `name`'s password applying the attempt limits. Returns the user row on
    success; raises `AccountLockedError` / `InvalidCredentialsError` otherwise."""
    _start_attempt(settings, name, client)
    row = await pool.fetchrow(
        "SELECT id, name, access_level, password_hash, revoked_at FROM users WHERE name = $1", name
    )
    usable = row is not None and row["revoked_at"] is None and row["password_hash"] is not None
    if not await verify_password_async(row["password_hash"] if usable else None, password):
        raise InvalidCredentialsError
    _attempt_succeeded(settings, name, client)

    if _needs_rehash(row["password_hash"]):
        await pool.execute(
            "UPDATE users SET password_hash = $2 WHERE id = $1", row["id"], await hash_password_async(password)
        )
    return row


# --------------------------------------------------------------------------- master user
#
# The deployment's master user (`ADMIN_USER` / `ADMIN_PASSWORD`) is checked against the
# environment, never stored (only an argon2 hash, to notice a change): the same model as the
# root token. It signs in with the normal password login and gets a regular admin session token
# (no owning user row). The attempt limits are those of any other account.


def master_configured(settings: Settings) -> bool:
    return bool(settings.admin_user.strip()) and len(settings.admin_password.get_secret_value()) >= MIN_PASSWORD_LENGTH


def is_master_name(settings: Settings, name: str) -> bool:
    return master_configured(settings) and name == settings.admin_user.strip()


def _check_master_password(settings: Settings, name: str, password: str, client: str) -> None:
    _start_attempt(settings, name, client)
    expected = settings.admin_password.get_secret_value().encode()
    if not hmac.compare_digest(password.encode(), expected):
        raise InvalidCredentialsError
    _attempt_succeeded(settings, name, client)


async def authenticate_password(
    pool: asyncpg.Pool, settings: Settings, name: str, password: str, client: str = ""
) -> tuple[Any, bool]:
    """Check username + password (attempt limits included) without minting anything.
    Returns `(user_row, is_master)`; the master has no database row."""
    if is_master_name(settings, name):
        _check_master_password(settings, name, password, client)
        return {"id": None, "name": name, "access_level": "admin"}, True
    return await check_user_password(pool, settings, name, password, client), False


async def sync_master_credentials(pool: asyncpg.Pool, settings: Settings) -> bool:
    """Run at startup: if `ADMIN_USER` / `ADMIN_PASSWORD` changed (or were removed) since the
    last start, close every session and connection of the master. Returns whether it did.
    The first start only records them: there is nothing to compare with."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('cerebro-auth:master-credentials', 0))")
        stored = await conn.fetchrow("SELECT name, password_hash FROM master_credentials")
        configured = master_configured(settings)
        name = settings.admin_user.strip()
        password = settings.admin_password.get_secret_value()
        if stored is not None:
            if configured and stored["name"] == name and await verify_password_async(stored["password_hash"], password):
                return False
            await lock_account(conn, stored["name"], True)
            await conn.execute(
                """
                UPDATE api_tokens SET revoked_at = now()
                WHERE user_id IS NULL AND access_level = 'admin' AND left(name, length($1)) = $1
                  AND revoked_at IS NULL
                """,
                f"{SESSION_PREFIX}{stored['name']}:",
            )
            await conn.execute("DELETE FROM oauth_refresh_tokens WHERE is_master")
            await conn.execute("DELETE FROM oauth_codes WHERE is_master")
            await conn.execute("DELETE FROM master_credentials")
        if configured:
            await conn.execute(
                "INSERT INTO master_credentials (name, password_hash) VALUES ($1, $2)",
                name,
                await hash_password_async(password),
            )
        return stored is not None


async def lock_account(conn: asyncpg.Connection, name: str, master: bool) -> None:
    """Serialise, until the transaction ends, what opens and what closes the sessions of one
    account: without it a refresh in flight could outlive the close that should have ended it."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
        f"cerebro-auth:account:{'master' if master else 'user'}:{name}",
    )


async def mint_session(
    pool: asyncpg.Pool,
    settings: Settings,
    row: Any,
    master: bool,
    remember: bool = False,
    origin: str | None = None,
) -> dict[str, Any]:
    """Mint a session token for an already authenticated user (see `authenticate_password`)."""
    # Opportunistic housekeeping: drop sessions that expired more than a week ago. A session an
    # OAuth refresh token still points to is kept: its `revoked_at` is how a password change or a
    # revocation ends that connection.
    await pool.execute(
        """
        DELETE FROM api_tokens t
        WHERE t.expires_at IS NOT NULL AND t.expires_at < now() - interval '7 days'
          AND NOT EXISTS (SELECT 1 FROM oauth_refresh_tokens r WHERE r.session_token_hash = t.token_hash)
        """
    )

    # `remember` (the CLI) = no expiry: it ends only when it is revoked.
    expires_at = None if remember else datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    created = await create_api_token(
        pool,
        name=f"{SESSION_PREFIX}{row['name']}:{secrets.token_hex(4)}",
        scopes=["read", "write"],
        user_id=row["id"],
        # The master has no user row, so the token carries its own level and modules.
        access_level="admin" if master else None,
        allowed_modules=sorted(ALL_MODULES) if master else None,
        module_scopes=None,
        expires_at=expires_at,
        origin=origin,
    )
    resolved = await resolve_effective_scope(pool, hash_token(created["token"]))
    return {
        "name": row["name"],
        "access_level": row["access_level"],
        "allowed_modules": sorted(resolved.allowed_modules)
        if resolved is not None and resolved.allowed_modules is not None
        else None,
        "token": created["token"],
        "expires_at": expires_at,
    }


async def password_login(
    pool: asyncpg.Pool,
    settings: Settings,
    name: str,
    password: str,
    remember: bool = False,
    origin: str | None = None,
    client: str = "",
) -> dict[str, Any]:
    """Authenticate with username + password and mint a session token. A CLI that predates
    `origin` is recognised by asking for a session without expiry, which only the CLI does."""
    row, master = await authenticate_password(pool, settings, name, password, client)
    return await mint_session(pool, settings, row, master, remember, origin or ("cli" if remember else None))


async def revoke_app_passwords(conn: asyncpg.Connection, user_id: Any) -> None:
    """On a password change and on deactivation: every device has to be set up again."""
    await conn.execute(
        "UPDATE app_passwords SET revoked_at = now() WHERE user_id = $1 AND revoked_at IS NULL", user_id
    )


async def set_user_password(pool: asyncpg.Pool, name: str, new_password: str) -> None:
    """Set (or replace) a user's password, clear any lockout and close every
    session of that user, OAuth connections included. Authorisation is the caller's job."""
    new_hash = await hash_password_async(new_password)
    async with pool.acquire() as conn:
        async with conn.transaction():
            await lock_account(conn, name, False)
            row = await conn.fetchrow(
                """
                UPDATE users SET password_hash = $2
                WHERE name = $1 RETURNING id
                """,
                name,
                new_hash,
            )
            if row is None:
                raise UserNotFoundError(name)
            await conn.execute(
                """
                UPDATE api_tokens SET revoked_at = now()
                WHERE user_id = $1 AND name LIKE $2 AND revoked_at IS NULL
                """,
                row["id"],
                f"{SESSION_PREFIX}%",
            )
            # Refresh tokens and unused authorization codes would open new sessions.
            await conn.execute("DELETE FROM oauth_refresh_tokens WHERE user_name = $1 AND NOT is_master", name)
            await conn.execute("DELETE FROM oauth_codes WHERE user_name = $1 AND NOT is_master", name)
            await revoke_app_passwords(conn, row["id"])
    _unlock(name)


async def revoke_session(pool: asyncpg.Pool, token: str) -> bool:
    """Revoke the given token if (and only if) it is a session token."""
    row = await pool.fetchrow(
        """
        UPDATE api_tokens SET revoked_at = now()
        WHERE token_hash = $1 AND name LIKE $2 AND revoked_at IS NULL
        RETURNING id
        """,
        hash_token(token),
        f"{SESSION_PREFIX}%",
    )
    return row is not None
