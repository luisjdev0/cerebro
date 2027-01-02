"""Who a CalDAV request is: a user name and an app password (HTTP Basic), nothing else. Not a token,
not the account's password, not the root token.

Failed attempts are limited like sign-ins, in memory: 5 per user and client address, 20 per user from
addresses that never succeeded, 30 per public address. What counts is each *different* wrong
password, so a device that keeps retrying a revoked one does not lock the other devices behind the
same address out."""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import time
from collections.abc import Hashable
from dataclasses import dataclass, field, replace

import asyncpg
from fastapi import Request

from cerebro_calendar.auth import Principal, load_viewer
from cerebro_calendar.config import Settings

MAX_TRACKED = 20_000
PER_CLIENT, PER_ACCOUNT, PER_ADDRESS = 5, 20, 30
BLOCK_SECONDS = 900
MAX_HEADER = 1024
_PRIVATE = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")


class Rejected(Exception):
    def __init__(self, status: int, retry_after: int = 0) -> None:
        super().__init__(status)
        self.status, self.retry_after = status, retry_after


@dataclass(frozen=True)
class Device:
    principal: Principal
    user_name: str
    include_dates: bool


def hash_password(password: str) -> str:
    """The stored form. Hyphens and spaces only make it readable."""
    return hashlib.sha256(password.replace("-", "").replace(" ", "").lower().encode("utf-8")).hexdigest()


@dataclass
class _Entry:
    failed: set[str] = field(default_factory=set)
    blocked_until: float = 0.0
    expires: float = 0.0


class Throttle:
    def __init__(self) -> None:
        self.entries: dict[Hashable, _Entry] = {}
        self.known: dict[tuple[str, str], None] = {}

    def wait(self, key: Hashable) -> int:
        entry = self.entries.get(key)
        left = entry.blocked_until - time.monotonic() if entry else 0
        return int(left) + 1 if left > 0 else 0

    def add(self, key: Hashable, secret: str, limit: int) -> None:
        now = time.monotonic()
        entry = self.entries.pop(key, None)
        if entry is None or entry.expires <= now:
            entry = _Entry()
        entry.failed.add(secret)
        entry.expires = now + BLOCK_SECONDS
        if len(entry.failed) >= limit:
            entry.failed, entry.blocked_until = set(), now + BLOCK_SECONDS
        while len(self.entries) >= MAX_TRACKED:
            del self.entries[next(iter(self.entries))]
        self.entries[key] = entry

    def succeeded(self, user: str, client: str) -> None:
        self.entries.pop(("client", user, client), None)
        while len(self.known) >= MAX_TRACKED:
            del self.known[next(iter(self.known))]
        self.known[(user, client)] = None

    def keys(self, user: str, client: str) -> list[tuple[tuple, int]]:
        found: list[tuple[tuple, int]] = [(("client", user, client), PER_CLIENT)]
        if (user, client) not in self.known:
            found.append((("account", user), PER_ACCOUNT))
        address = _address(client)
        if address is not None and address.is_global:
            found.append((("address", client), PER_ADDRESS))
        return found

    def clear(self) -> None:
        self.entries.clear()
        self.known.clear()


throttle = Throttle()


def _address(value: str):
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def client_address(request: Request, trusted_proxies: str) -> str:
    """The closest address in the forwarding chain that is not a trusted proxy (as cerebro-auth)."""
    peer = request.client.host if request.client else ""
    current = _address(peer)
    if current is None:
        return peer
    trusted = []
    for item in trusted_proxies.split(","):
        for cidr in _PRIVATE if item.strip() == "private_ranges" else [item.strip()] if item.strip() else []:
            trusted.append(ipaddress.ip_network(cidr, strict=False))
    forwarded = ",".join(request.headers.getlist("x-forwarded-for")).split(",")
    while forwarded and any(current in net for net in trusted):
        previous = _address(forwarded.pop())
        if previous is None:
            break
        current = previous
    return str(current)


def _basic(header: str | None) -> tuple[str, str] | None:
    if not header or len(header) > MAX_HEADER or header[:6].lower() != "basic ":
        return None
    try:
        user, colon, password = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeError, ValueError):
        return None
    return (user, password) if colon and user and password and "\x00" not in user else None


async def authenticate(request: Request, pool: asyncpg.Pool, settings: Settings) -> Device:
    credentials = _basic(request.headers.get("authorization"))
    if credentials is None:
        raise Rejected(401)
    user, password = credentials
    client = client_address(request, settings.trusted_proxies)
    keys = throttle.keys(user, client)
    wait = max(throttle.wait(key) for key, _ in keys)
    if wait:
        raise Rejected(429, wait)
    hashed = hash_password(password)
    row = await pool.fetchrow("SELECT * FROM cerebro_auth.app_password_check($1, $2)", user, hashed)
    if row is None:
        for key, limit in keys:
            throttle.add(key, hashed, limit)
        raise Rejected(401)
    throttle.succeeded(user, client)
    viewer = await load_viewer(pool, row["user_id"])
    if viewer is None:  # no `calendar` module
        raise Rejected(403)
    return Device(replace(viewer, scopes=frozenset({"read", "write"})), user, row["include_dates"])
