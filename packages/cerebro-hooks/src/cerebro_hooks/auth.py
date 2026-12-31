"""Token auth for cerebro-hooks, read from the shared `cerebro_auth` schema.

The whole module is for administrators, reads included: the root token, or a token whose level is
`admin` (the user's level when the token has a user). Administrators are never scoped elsewhere,
but a token narrows: one that carries its own module list without `hooks` is refused here.
Anything that changes something, or runs a hook, also needs the `write` scope.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated

import asyncpg
from fastapi import Depends, Header, HTTPException, Request, status

THIS_MODULE = "hooks"
VALID_SCOPES = ("read", "write")
ROOT_TOKEN_NAME = "root"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Principal:
    name: str
    scopes: frozenset[str]
    user_id: uuid.UUID | None
    is_root: bool = False


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header(description="`Bearer <token>`: an API token or a session token.")] = None,
) -> Principal:
    """401 for a missing or dead token, 403 for one that is not an administrator's or that leaves
    the `hooks` module out."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="missing or invalid Authorization: Bearer <token>",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized
    token = authorization[len("Bearer ") :]
    if secrets.compare_digest(token.encode("utf-8"), request.app.state.settings.api_token.encode("utf-8")):
        return Principal(ROOT_TOKEN_NAME, frozenset(VALID_SCOPES), None, is_root=True)

    pool: asyncpg.Pool = request.app.state.pool
    row = await pool.fetchrow(
        """
        SELECT t.name AS token_name, t.user_id, t.scopes, t.access_level AS token_access_level,
               t.allowed_modules, u.name AS user_name, u.access_level AS user_access_level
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
    name = row["user_name"] if has_user else row["token_name"]
    level = row["user_access_level"] if has_user else row["token_access_level"]
    if level != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="hooks are for administrators only")
    if row["allowed_modules"] is not None and THIS_MODULE not in row["allowed_modules"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"token '{name}' is not authorized for the 'hooks' module")
    return Principal(name, frozenset(row["scopes"] or []), row["user_id"])


async def require_write(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    if "write" not in principal.scopes:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"token '{principal.name}' is missing required scope 'write'")
    return principal
