"""Temporary links for an export or an import, for an agent that cannot carry the file itself.

A link is used once, within `TTL`. Only the hash of its secret is stored, with the hash of the
bearer token that asked for it: when the link is used, that token is resolved again, so the link
does what its maker may do at that moment and nothing once the token is revoked or expired.
The secret is part of the path, so it is kept out of the server's logs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg

TTL = timedelta(minutes=10)
_SECRET = re.compile(r"(/transfers/)[A-Za-z0-9_%-]+")


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", errors="replace")).hexdigest()


async def create(
    pool: asyncpg.Pool, caller_hash: str, action: str, params: dict[str, Any]
) -> tuple[str, datetime]:
    """The secret of a new link and when it stops working."""
    secret = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + TTL
    await pool.execute("DELETE FROM transfer_links WHERE expires_at <= now()")
    await pool.execute(
        "INSERT INTO transfer_links (token_hash, caller_hash, action, params, expires_at) "
        "VALUES ($1, $2, $3, $4::jsonb, $5)",
        _hash(secret),
        caller_hash,
        action,
        json.dumps(params),
        expires,
    )
    return secret, expires


async def consume(pool: asyncpg.Pool, secret: str, action: str) -> tuple[str, dict[str, Any]] | None:
    """`(caller_hash, params)` of a live link, which stops working with this call."""
    row = await pool.fetchrow(
        "DELETE FROM transfer_links WHERE token_hash = $1 AND action = $2 AND expires_at > now() "
        "RETURNING caller_hash, params",
        _hash(secret),
        action,
    )
    if row is None:
        return None
    params = row["params"]
    return row["caller_hash"], json.loads(params) if isinstance(params, str) else params


def redact(text: str) -> str:
    return _SECRET.sub(r"\1[redacted]", text)


class RedactLinks(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def install_redaction() -> None:
    for name in ("uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactLinks) for f in logger.filters):
            logger.addFilter(RedactLinks())
