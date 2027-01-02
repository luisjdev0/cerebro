"""The writes of events, shared by the API and CalDAV: what marks a change to be sent to a provider,
and what a deletion takes with it. Callers check that the calendar and the event can be written."""

from __future__ import annotations

import json
import uuid
from typing import Any

import asyncpg

from cerebro_calendar import providers, store
from cerebro_calendar.auth import Principal
from cerebro_calendar.events import Event
from cerebro_calendar.remote.base import changed


DEFAULT_NAME = "My events"
DEFAULT_COLOR = "#3b82f6"


async def ensure_default(pool: asyncpg.Pool, principal: Principal) -> uuid.UUID | None:
    """The caller's "My events", created the first time it is needed. None for a caller who cannot
    own one (no write scope, a token limited to some calendars, no identity of their own)."""
    if not principal.has_scope("write") or principal.allowed_calendars is not None:
        return None
    if principal.user_id is None and not principal.is_admin:
        return None
    await pool.execute(
        "INSERT INTO calendars (name, color, is_default, created_by, created_by_user_id) "
        "VALUES ($1, $2, true, $3, $4) ON CONFLICT (created_by_user_id) WHERE is_default DO NOTHING",
        DEFAULT_NAME,
        DEFAULT_COLOR,
        principal.name,
        principal.user_id,
    )
    return await pool.fetchval(
        "SELECT id FROM calendars WHERE is_default AND created_by_user_id IS NOT DISTINCT FROM $1", principal.user_id
    )


async def push_soon(db: asyncpg.Pool | asyncpg.Connection, calendar_id: uuid.UUID) -> None:
    """The next round of the scheduler sends what changed."""
    await db.execute("UPDATE calendars SET next_sync_at = now() WHERE id = $1", calendar_id)


async def insert_event(
    conn: asyncpg.Connection, calendar: Any, event: Event, name: str, user_id: uuid.UUID | None
) -> uuid.UUID:
    names = ", ".join(store.COLUMNS)
    marks = ", ".join(f"${n}" for n in range(4, len(store.COLUMNS) + 4))
    event_id = await conn.fetchval(
        f"INSERT INTO events (calendar_id, created_by, created_by_user_id, {names}) VALUES ($1, $2, $3, {marks}) RETURNING id",
        calendar["id"],
        name,
        user_id,
        *store.values(event),
    )
    if calendar["kind"] in providers.CONNECTED:
        await conn.execute("UPDATE events SET dirty = true, local_changed_at = now() WHERE id = $1", event_id)
        await push_soon(conn, calendar["id"])
    return event_id


async def save_event(conn: asyncpg.Connection, calendar: Any, row: asyncpg.Record, event: Event) -> bool:
    """Makes `row` hold `event`, in `calendar` (another one than its own moves it). False when the row
    is gone."""
    synced = calendar["kind"] in providers.CONNECTED
    base = row["remote_base"]
    base = json.loads(base) if isinstance(base, str) else base
    # The colour is cerebro's own: changing only it sends nothing.
    pending = synced and bool(changed(base, event))
    names = ", ".join(f"{name} = ${n}" for n, name in enumerate(store.COLUMNS, start=3))
    updated = await conn.fetchval(
        f"UPDATE events SET calendar_id = $2, {names}, updated_at = now() WHERE id = $1 RETURNING id",
        row["id"],
        calendar["id"],
        *store.values(event),
    )
    if updated is None:
        return False
    if pending:
        await conn.execute("UPDATE events SET dirty = true, local_changed_at = now() WHERE id = $1", row["id"])
        await push_soon(conn, calendar["id"])
    elif not synced:
        await conn.execute("UPDATE events SET dirty = false, remote_ref = NULL WHERE id = $1", row["id"])
    return True


async def remove_series(conn: asyncpg.Connection, calendar: Any, uid: str) -> None:
    """Deletes an event, or a series with its changed occurrences. In a connected calendar the
    deletion is also sent to the provider: this is the only place such a deletion is written."""
    rows = await conn.fetch(
        "DELETE FROM events WHERE calendar_id = $1 AND uid = $2 RETURNING recurrence_id, remote_id, remote_etag",
        calendar["id"],
        uid,
    )
    if calendar["kind"] not in providers.CONNECTED:
        return
    for row in rows:
        if row["recurrence_id"] == "" and row["remote_id"] is not None:
            await conn.execute(
                "INSERT INTO deletions (calendar_id, remote_id, etag) VALUES ($1, $2, $3) "
                "ON CONFLICT (calendar_id, remote_id) DO UPDATE SET etag = excluded.etag, deleted_at = now()",
                calendar["id"],
                row["remote_id"],
                row["remote_etag"],
            )
            await push_soon(conn, calendar["id"])
