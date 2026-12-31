"""Refreshes imported calendars: on a schedule inside the API process, and when asked."""

from __future__ import annotations

import asyncio
import logging
import uuid

import asyncpg

from cerebro_calendar import ics, providers, secretbox, store
from cerebro_calendar.config import Settings
from cerebro_calendar.fetcher import FetchError, Fetcher

logger = logging.getLogger("cerebro_calendar.sync")

LEASE_SECONDS = 180
BATCH = 20


class Busy(RuntimeError):
    """The calendar is being refreshed already."""


class Syncer:
    def __init__(self, pool: asyncpg.Pool, settings: Settings, fetcher: Fetcher | None = None) -> None:
        self.pool = pool
        self.settings = settings
        self.fetcher = fetcher or Fetcher(
            allow_private=settings.calendar_allow_private_urls,
            max_bytes=settings.calendar_max_bytes,
            timeout=settings.calendar_fetch_timeout,
        )
        # Parsing a file takes memory: two at a time, whoever asks.
        self._slots = asyncio.Semaphore(2)
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001
                # The kind only: a traceback could carry an address.
                logger.error("the refresh of imported calendars failed: %s", type(exc).__name__)
            await asyncio.sleep(self.settings.calendar_tick_seconds)

    async def tick(self) -> int:
        """Refreshes the calendars that are due; those of revoked users are left alone."""
        due = await self.pool.fetch(
            """
            SELECT c.id FROM calendars c
            LEFT JOIN cerebro_auth.users u ON u.id = c.created_by_user_id
            WHERE c.kind <> 'local' AND c.next_sync_at <= now() AND u.revoked_at IS NULL
              AND (c.syncing_until IS NULL OR c.syncing_until < now())
            ORDER BY c.next_sync_at LIMIT $1
            """,
            BATCH,
        )
        for row in due:
            try:
                await self.sync(row["id"])
            except Busy:
                pass
        return len(due)

    async def sync(self, calendar_id: uuid.UUID) -> None:
        """One refresh. A failure is recorded on the calendar and keeps the events it had."""
        calendar = await self.pool.fetchrow(
            """
            UPDATE calendars SET syncing_until = now() + make_interval(secs => $2)
            WHERE id = $1 AND kind <> 'local' AND (syncing_until IS NULL OR syncing_until < now())
            RETURNING *
            """,
            calendar_id,
            float(LEASE_SECONDS),
        )
        if calendar is None:
            raise Busy
        error: str | None = None
        try:
            async with self._slots:
                error = await self._pull(calendar)
        except (FetchError, ics.IcsError, secretbox.SecretError) as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001
            logger.error("calendar %s: refresh failed: %s", calendar_id, type(exc).__name__)
            error = "the refresh failed"
        finally:
            await self.pool.execute(
                """
                UPDATE calendars SET syncing_until = NULL, last_attempt_at = now(), sync_error = $2,
                       next_sync_at = now() + make_interval(mins => refresh_minutes)
                WHERE id = $1
                """,
                calendar_id,
                error,
            )

    async def _pull(self, calendar: asyncpg.Record) -> str | None:
        url = secretbox.decrypt(self.settings.calendar_secret_key, calendar["source_url_enc"])
        fetched = await providers.PROVIDERS[calendar["kind"]].pull(
            self.fetcher, url, etag=calendar["etag"], last_modified=calendar["last_modified"]
        )
        if fetched.content is None:
            await self.pool.execute("UPDATE calendars SET last_sync_at = now() WHERE id = $1", calendar["id"])
            return None
        parsed = await asyncio.to_thread(ics.parse, fetched.content, self.settings.calendar_max_events)
        async with self.pool.acquire() as conn, conn.transaction():
            current = await conn.fetchval(
                "SELECT source_url_enc FROM calendars WHERE id = $1 FOR UPDATE", calendar["id"]
            )
            if current != calendar["source_url_enc"]:
                return None  # deleted, or its address changed meanwhile
            await store.replace_events(conn, calendar["id"], parsed.events)
            await conn.execute(
                "UPDATE calendars SET last_sync_at = now(), etag = $2, last_modified = $3 WHERE id = $1",
                calendar["id"],
                fetched.etag,
                fetched.last_modified,
            )
        notes = []
        if parsed.skipped:
            notes.append(f"{parsed.skipped} events could not be read")
        if parsed.simplified:
            notes.append(f"{parsed.simplified} repeating events use a rule that is not supported and show less")
        # A note, not a failure: last_sync_at moved.
        return "; ".join(notes) or None
