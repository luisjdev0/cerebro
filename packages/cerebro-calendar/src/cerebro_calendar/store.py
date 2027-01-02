"""SQL shared by the API and the refresh of imported calendars."""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg

from cerebro_calendar.events import Event

COLUMNS = (
    "uid", "recurrence_id", "title", "description", "location", "all_day", "start_at", "end_at",
    "start_date", "end_date", "timezone", "rrule", "exdates", "reminder_minutes", "color", "cancelled",
    "span_start", "span_end",
)  # fmt: skip


def values(event: Event) -> list[Any]:
    span_start, span_end = event.span()
    return [getattr(event, name) for name in COLUMNS[:-2]] + [span_start, span_end]


def from_row(row: asyncpg.Record) -> Event:
    fields = {name: row[name] for name in COLUMNS[:-2]}
    fields["exdates"] = list(fields["exdates"])
    fields["reminder_minutes"] = list(fields["reminder_minutes"])
    return Event(**fields)


async def replace_events(conn: asyncpg.Connection, calendar_id: uuid.UUID, events: list[Event]) -> None:
    """Makes the calendar hold exactly these events. An event keeps its id from one refresh to the
    next, found by its UID."""
    await conn.execute(
        """
        DELETE FROM events e WHERE e.calendar_id = $1 AND NOT EXISTS (
            SELECT 1 FROM unnest($2::text[], $3::text[]) AS k(uid, recurrence_id)
            WHERE k.uid = e.uid AND k.recurrence_id = e.recurrence_id)
        """,
        calendar_id,
        [e.uid for e in events],
        [e.recurrence_id for e in events],
    )
    names = ", ".join(COLUMNS)
    marks = ", ".join(f"${n}" for n in range(2, len(COLUMNS) + 2))
    changed = ", ".join(COLUMNS[2:])
    excluded = ", ".join(f"EXCLUDED.{name}" for name in COLUMNS[2:])
    old = ", ".join(f"events.{name}" for name in COLUMNS[2:])
    await conn.executemany(
        f"""
        INSERT INTO events (calendar_id, {names}) VALUES ($1, {marks})
        ON CONFLICT (calendar_id, uid, recurrence_id) DO UPDATE
        SET ({changed}, updated_at) = ({excluded}, now())
        WHERE ({old}) IS DISTINCT FROM ({excluded})
        """,
        [[calendar_id, *values(event)] for event in events],
    )
