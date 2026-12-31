"""Where a calendar's events come from, by `calendars.kind`.

`local` calendars are written through the API. Every other kind is filled by a provider: its events
live in the same table and are read the same way. Today only `.ics` subscriptions, read-only.

The seam for two-way connections (Google, Microsoft, CalDAV): add the kind, give its provider
`writable = True` and the methods that push a create, change or delete to the source, and call
them from the event write paths, which already go through `writable()`.
"""

from __future__ import annotations

from dataclasses import dataclass

from cerebro_calendar.fetcher import Fetched, Fetcher

LOCAL = "local"


@dataclass(frozen=True)
class IcsProvider:
    kind: str = "ics"
    writable: bool = False

    async def pull(self, fetcher: Fetcher, url: str, *, etag: str | None, last_modified: str | None) -> Fetched:
        return await fetcher.fetch(url, etag=etag, last_modified=last_modified)


PROVIDERS = {"ics": IcsProvider()}


def writable(kind: str) -> bool:
    return kind == LOCAL or (kind in PROVIDERS and PROVIDERS[kind].writable)
