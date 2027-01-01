"""The two-way synchronization of one connected calendar: read what changed at the provider, apply
it, then send what changed here.

What protects the data:

- Nothing is applied unless the provider answered the whole listing, and only a complete listing
  says that what is missing was deleted.
- A deletion is sent to the provider only for an event a user deleted (`deletions`). A row missing
  here means nothing.
- The most recent change wins. When the provider does not say when something changed or was
  deleted, the change made in cerebro is kept.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime

import asyncpg

from cerebro_calendar import store
from cerebro_calendar.events import Event
from cerebro_calendar.remote.base import (
    AuthError,
    ConflictError,
    ExpiredTokenError,
    GoneError,
    ProviderError,
    Pull,
    RemoteEvent,
    RemoteItem,
    changed,
    snapshot,
)

logger = logging.getLogger("cerebro_calendar.engine")

# What the provider decides of a row; `color` stays the one chosen here.
PULLED = tuple(c for c in store.COLUMNS if c != "color")


def load_base(value) -> dict | None:
    return json.loads(value) if isinstance(value, str) else value


def writes(calendar: asyncpg.Record) -> bool:
    return calendar["sync_mode"] == "two_way" and calendar["remote_writable"]


class Apply:
    def __init__(self, conn: asyncpg.Connection, calendar: asyncpg.Record) -> None:
        self.conn, self.calendar = conn, calendar
        self.id = calendar["id"]

    async def _uid(self, wanted: str, recurrence_id: str, remote_id: str) -> str:
        """Two resources with the same UID are kept apart."""
        taken = await self.conn.fetchval(
            "SELECT 1 FROM events WHERE calendar_id = $1 AND uid = $2 AND recurrence_id = $3 "
            "AND remote_id IS DISTINCT FROM $4",
            self.id,
            wanted,
            recurrence_id,
            remote_id,
        )
        return f"{wanted[:400]}#{remote_id[-90:]}" if taken else wanted

    async def _write(self, row: asyncpg.Record | None, item: RemoteItem, remote: RemoteEvent, primary: bool) -> None:
        """Makes `row` (or a new one) hold what the provider says."""
        event = remote.event
        values = dict(zip(store.COLUMNS, store.values(event), strict=True))
        values["uid"] = await self._uid(event.uid, event.recurrence_id, item.remote_id)
        columns = {name: values[name] for name in PULLED}
        columns.update(
            remote_id=item.remote_id,
            remote_etag=item.etag,
            remote_base=json.dumps(snapshot(event)),
            remote_raw=item.raw if primary else None,
            read_only_reason=remote.read_only,
            dirty=False,
        )
        names = list(columns)
        if row is None:
            marks = ", ".join(f"${n}" for n in range(2, len(names) + 2))
            await self.conn.execute(
                f"INSERT INTO events (calendar_id, {', '.join(names)}) VALUES ($1, {marks})", self.id, *columns.values()
            )
            return
        sets = ", ".join(f"{name} = ${n}" for n, name in enumerate(names, start=2))
        differs = snapshot(store.from_row(row)) != snapshot(event)
        touched = ", updated_at = now()" if differs else ""
        await self.conn.execute(f"UPDATE events SET {sets}{touched} WHERE id = $1", row["id"], *columns.values())

    async def item(self, item: RemoteItem) -> None:
        primary = item.events[0]
        if item.series_remote_id:
            # A single occurrence kept as a resource of its own: it takes the UID of its series.
            uid = await self.conn.fetchval(
                "SELECT uid FROM events WHERE calendar_id = $1 AND remote_id = $2 AND recurrence_id = ''",
                self.id,
                item.series_remote_id,
            )
            if uid is None:
                return
            primary.event.uid = uid
        tombstone = await self.conn.fetchrow(
            "SELECT * FROM deletions WHERE calendar_id = $1 AND remote_id = $2", self.id, item.remote_id
        )
        if tombstone is not None:
            if item.updated is not None and item.updated > tombstone["deleted_at"]:
                await self._forget(item.remote_id)  # changed after it was deleted here: it comes back
            else:
                await self.conn.execute(
                    "UPDATE deletions SET etag = $3 WHERE calendar_id = $1 AND remote_id = $2",
                    self.id,
                    item.remote_id,
                    item.etag,
                )
                return
        if item.ref:
            # Created here and sent, but the answer was lost.
            await self.conn.execute(
                "UPDATE events SET remote_id = $3 WHERE calendar_id = $1 AND remote_id IS NULL AND remote_ref = $2 "
                "AND NOT EXISTS (SELECT 1 FROM events o WHERE o.calendar_id = $1 AND o.remote_id = $3)",
                self.id,
                item.ref,
                item.remote_id,
            )
        rows = {
            r["recurrence_id"]: r
            for r in await self.conn.fetch(
                "SELECT * FROM events WHERE calendar_id = $1 AND remote_id = $2 FOR UPDATE", self.id, item.remote_id
            )
        }
        key = primary.event.recurrence_id
        mine = rows.get(key)
        keep = False
        if mine is not None and mine["dirty"] and writes(self.calendar) and primary.read_only is None:
            base = load_base(mine["remote_base"])
            theirs = base is not None and bool(changed(base, primary.event))
            newer = item.updated is not None and mine["local_changed_at"] is not None and item.updated > mine["local_changed_at"]
            keep = not (theirs and newer)
        if keep:
            # The change made here goes out on top of what the provider has now.
            await self.conn.execute(
                "UPDATE events SET remote_etag = $2, remote_raw = $3, remote_base = $4 WHERE id = $1",
                mine["id"],
                item.etag,
                item.raw,
                json.dumps(snapshot(primary.event)),
            )
        else:
            await self._write(mine, item, primary, True)
        wanted = {key}
        for remote in item.events[1:]:
            wanted.add(remote.event.recurrence_id)
            await self._write(rows.get(remote.event.recurrence_id), item, remote, False)
        gone = [row["id"] for recurrence_id, row in rows.items() if recurrence_id not in wanted]
        if gone:
            await self.conn.execute("DELETE FROM events WHERE id = ANY($1::uuid[])", gone)

    async def _forget(self, remote_id: str) -> None:
        await self.conn.execute("DELETE FROM deletions WHERE calendar_id = $1 AND remote_id = $2", self.id, remote_id)

    async def removed(self, remote_id: str, when: datetime | None) -> None:
        """The provider deleted it."""
        await self._forget(remote_id)
        rows = await self.conn.fetch(
            "SELECT * FROM events WHERE calendar_id = $1 AND remote_id = $2 FOR UPDATE", self.id, remote_id
        )
        for row in rows:
            newer = when is None or (row["local_changed_at"] is not None and row["local_changed_at"] >= when)
            if row["dirty"] and newer and writes(self.calendar) and row["recurrence_id"] == "":
                # Edited here and deleted there: it is created again.
                await self.conn.execute(
                    "UPDATE events SET remote_id = NULL, remote_etag = NULL, remote_base = NULL, remote_raw = NULL, "
                    "remote_ref = NULL WHERE id = $1",
                    row["id"],
                )
                continue
            await self.conn.execute("DELETE FROM events WHERE id = $1", row["id"])
            if row["recurrence_id"] == "":
                await self.conn.execute(
                    "DELETE FROM events WHERE calendar_id = $1 AND uid = $2 AND recurrence_id <> ''", self.id, row["uid"]
                )

    async def pull(self, result: Pull) -> None:
        # Series before the occurrences that are resources of their own.
        for item in sorted(result.items, key=lambda i: bool(i.series_remote_id)):
            await self.item(item)
        for remote_id, when in result.removed.items():
            await self.removed(remote_id, when)
        if result.complete:
            listed = list(result.seen)
            missing = await self.conn.fetch(
                "SELECT DISTINCT remote_id FROM events WHERE calendar_id = $1 AND remote_id IS NOT NULL "
                "AND NOT remote_id = ANY($2::text[])",
                self.id,
                listed,
            )
            for row in missing:
                await self.removed(row["remote_id"], None)
            await self.conn.execute(
                "DELETE FROM deletions WHERE calendar_id = $1 AND NOT remote_id = ANY($2::text[])", self.id, listed
            )


async def pull(pool: asyncpg.Pool, client, calendar: asyncpg.Record, limit: int) -> int:
    """Reads and applies. Returns how many resources could not be read."""
    known = {
        r["remote_id"]: r["remote_etag"]
        for r in await pool.fetch(
            "SELECT remote_id, remote_etag FROM events WHERE calendar_id = $1 AND remote_id IS NOT NULL "
            "AND recurrence_id = ''",
            calendar["id"],
        )
    }
    token = calendar["sync_token"]
    try:
        result = await client.pull(calendar["remote_id"], token, known, limit)
    except ExpiredTokenError:
        result = await client.pull(calendar["remote_id"], None, {}, limit)
    async with pool.acquire() as conn, conn.transaction():
        current = await conn.fetchrow("SELECT * FROM calendars WHERE id = $1 FOR UPDATE", calendar["id"])
        # Removed, or its mode changed, while it was being read.
        if current is None or current["sync_mode"] != calendar["sync_mode"] or current["sync_token"] != token:
            return 0
        await Apply(conn, current).pull(result)
        await conn.execute(
            "UPDATE calendars SET sync_token = $2, last_sync_at = now() WHERE id = $1", calendar["id"], result.token
        )
    return result.skipped


async def _sent(pool: asyncpg.Pool, calendar_id: uuid.UUID, row: asyncpg.Record, written, event: Event) -> None:
    """Records what a create or update left at the provider."""
    updated = await pool.fetchval(
        "UPDATE events SET remote_id = $2, remote_etag = $3, remote_base = $4, remote_raw = coalesce($5, remote_raw), "
        "uid = CASE WHEN remote_id IS NULL AND $6::text IS NOT NULL AND NOT EXISTS ("
        "  SELECT 1 FROM events o WHERE o.calendar_id = events.calendar_id AND o.uid = $6 AND o.id <> events.id"
        ") THEN $6 ELSE uid END, "
        "dirty = (local_changed_at IS DISTINCT FROM $7) WHERE id = $1 RETURNING id",
        row["id"],
        written.remote_id,
        written.etag,
        json.dumps(snapshot(event)),
        written.raw,
        written.uid,
        row["local_changed_at"],
    )
    if updated is None:
        # Deleted here while it was being sent: the deletion has to follow it.
        await pool.execute(
            "INSERT INTO deletions (calendar_id, remote_id, etag) SELECT $1, $2, $3 "
            "WHERE EXISTS (SELECT 1 FROM calendars WHERE id = $1) "
            "ON CONFLICT (calendar_id, remote_id) DO UPDATE SET etag = excluded.etag, deleted_at = now()",
            calendar_id,
            written.remote_id,
            written.etag,
        )


async def push(pool: asyncpg.Pool, client, calendar: asyncpg.Record) -> str | None:
    """Sends the pending changes. Returns what could not be sent, if anything was refused."""
    if not writes(calendar):
        return None
    failures: list[str] = []
    cal, remote = calendar["id"], calendar["remote_id"]
    for row in await pool.fetch("SELECT * FROM deletions WHERE calendar_id = $1 ORDER BY deleted_at", cal):
        try:
            await client.delete(remote, row["remote_id"], row["etag"])
        except GoneError:
            pass
        except ConflictError:
            continue  # the next read decides which change is newer
        except AuthError:
            raise
        except ProviderError as exc:
            failures.append(str(exc))
            continue
        await pool.execute("DELETE FROM deletions WHERE calendar_id = $1 AND remote_id = $2", cal, row["remote_id"])

    for row in await pool.fetch(
        "SELECT * FROM events WHERE calendar_id = $1 AND dirty AND recurrence_id = '' ORDER BY local_changed_at", cal
    ):
        event = store.from_row(row)
        try:
            if row["remote_id"] is None:
                ref = row["remote_ref"] or uuid.uuid4().hex
                if not await pool.fetchval("UPDATE events SET remote_ref = $2 WHERE id = $1 RETURNING id", row["id"], ref):
                    continue
                written = await client.create(remote, event, ref)
            else:
                fields = changed(load_base(row["remote_base"]), event)
                if not fields:
                    await pool.execute("UPDATE events SET dirty = false WHERE id = $1", row["id"])
                    continue
                written = await client.update(
                    remote, row["remote_id"], row["remote_etag"], row["remote_raw"], event, fields
                )
        except (ConflictError, GoneError):
            continue
        except AuthError:
            raise
        except ProviderError as exc:
            failures.append(str(exc))
            continue
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            logger.error("calendar %s: an event could not be sent: %s", cal, type(exc).__name__)
            failures.append("an event could not be written for the provider")
            continue
        await _sent(pool, cal, row, written, event)
    if failures:
        return f"{len(failures)} changes could not be sent: {failures[0]}"
    return None
