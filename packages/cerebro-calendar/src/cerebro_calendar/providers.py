"""Where a calendar's events come from, by `calendars.kind`.

`local` calendars are written through the API. `ics` ones are subscriptions, read-only. The connected
ones (`google`, `microsoft`, `caldav`) are synchronized by engine.py with the client of remote/, and
take changes when the calendar is two-way and the account can write it. Whatever the kind, the events
live in the same table and are read the same way.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import asyncpg
import httpx

from cerebro_calendar import secretbox
from cerebro_calendar.config import Settings
from cerebro_calendar.events import Event
from cerebro_calendar.fetcher import Fetched, Fetcher
from cerebro_calendar.oauth import Api
from cerebro_calendar.remote.caldav import CalDav
from cerebro_calendar.remote.google import Google
from cerebro_calendar.remote.microsoft import Microsoft

LOCAL = "local"
IMPORT = "ics"
CONNECTED = ("google", "microsoft", "caldav")


@dataclass(frozen=True)
class IcsProvider:
    async def pull(self, fetcher: Fetcher, url: str, *, etag: str | None, last_modified: str | None) -> Fetched:
        return await fetcher.fetch(url, etag=etag, last_modified=last_modified)


ICS = IcsProvider()


def writable(calendar: Mapping[str, Any]) -> bool:
    """Whether the events of a calendar (a row with `kind`, `sync_mode`, `remote_writable`) can change."""
    if calendar["kind"] in CONNECTED:
        return calendar["sync_mode"] == "two_way" and bool(calendar["remote_writable"])
    return calendar["kind"] == LOCAL


def why_not_writable(kind: str, event: Event) -> str | None:
    """Why a provider cannot take this event; None when it can."""
    return Microsoft(None).check(event) if kind == "microsoft" else None


def client(
    pool: asyncpg.Pool,
    settings: Settings,
    connection: Mapping[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None,
    dav: Fetcher,
):
    provider = connection["provider"]
    if provider == "caldav":
        held = json.loads(secretbox.decrypt(settings.calendar_secret_key, connection["credentials_enc"]))
        return CalDav(dav, held["url"], held["username"], held["password"])
    api = Api(pool, settings, connection["id"], provider, transport)
    return Google(api) if provider == "google" else Microsoft(api)
