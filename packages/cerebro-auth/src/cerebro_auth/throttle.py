"""Attempt limits for the unauthenticated routes, and the address they are counted against.

Everything is in memory and per process: a restart forgets it. The number of tracked keys is
bounded, so unauthenticated requests cannot grow it without limit.

The client address comes from `X-Forwarded-For`, read from the right and only through addresses
listed in `TRUSTED_PROXIES`. A deployment whose proxies do not forward the real address makes
every caller look like one private address, so the limits that span accounts apply to public
addresses only: a shared proxy address must never lock everybody out.
"""

from __future__ import annotations

import ipaddress
import time
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from fastapi import Request

from cerebro_auth.config import Settings

MAX_TRACKED = 20_000
_PRIVATE_RANGES = (
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "::1/128",
    "fc00::/7",
)


def _networks(value: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    out = []
    for item in value.split(","):
        item = item.strip()
        for cidr in _PRIVATE_RANGES if item == "private_ranges" else [item] if item else []:
            out.append(ipaddress.ip_network(cidr, strict=False))
    return out


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def client_address(request: Request, settings: Settings) -> str:
    """The closest address in the forwarding chain that is not a trusted proxy."""
    peer = request.client.host if request.client else ""
    current = _address(peer)
    if current is None:
        return peer
    trusted = _networks(settings.trusted_proxies)
    forwarded = ",".join(request.headers.getlist("x-forwarded-for")).split(",")
    while forwarded and any(current in net for net in trusted):
        previous = _address(forwarded.pop())
        if previous is None:
            break
        current = previous
    return str(current)


def is_public(client: str) -> bool:
    address = _address(client)
    return address is not None and address.is_global


@dataclass
class _Entry:
    count: int = 0
    blocked_until: float = 0.0
    expires: float = 0.0


class Counters:
    """`limit` attempts per key; reaching it blocks the key for `window` seconds. An attempt is
    counted when it starts, so attempts running in parallel cannot exceed the limit."""

    def __init__(self) -> None:
        self._entries: dict[Hashable, _Entry] = {}

    def wait(self, key: Hashable) -> int:
        """Seconds left before `key` may try again; 0 when it may."""
        entry = self._entries.get(key)
        left = entry.blocked_until - time.monotonic() if entry else 0
        return int(left) + 1 if left > 0 else 0

    def add(self, key: Hashable, limit: int, window: float) -> None:
        now = time.monotonic()
        entry = self._entries.pop(key, None)
        if entry is None or entry.expires <= now:
            entry = _Entry()
        entry.count += 1
        entry.expires = now + window
        if entry.count >= limit:
            entry.count, entry.blocked_until = 0, now + window
        if len(self._entries) >= MAX_TRACKED:
            self._trim(now)
        self._entries[key] = entry  # re-inserted last: the dict is in order of last use

    def refund(self, key: Hashable, limit: int) -> None:
        """Take back one attempt (it turned out to be a correct one)."""
        entry = self._entries.get(key)
        if entry is None:
            return
        if entry.blocked_until > time.monotonic():  # it was the attempt that filled the limit
            entry.blocked_until, entry.count = 0.0, limit - 1
        else:
            entry.count = max(0, entry.count - 1)

    def forget(self, key: Hashable) -> None:
        self._entries.pop(key, None)

    def forget_where(self, predicate: Callable[[Hashable], bool]) -> None:
        for key in [k for k in self._entries if predicate(k)]:
            del self._entries[key]

    def clear(self) -> None:
        self._entries.clear()

    def _trim(self, now: float) -> None:
        for key in [k for k, e in self._entries.items() if e.expires <= now]:
            del self._entries[key]
        while len(self._entries) >= MAX_TRACKED:
            del self._entries[next(iter(self._entries))]
