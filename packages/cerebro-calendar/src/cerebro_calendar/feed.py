"""The subscription feed of a person: their calendar as an .ics, limited to the sources they chose."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import asyncpg
from icalendar import Event as VEvent

from cerebro_calendar import ics, items, store
from cerebro_calendar.auth import Principal

EVENTS_BACK = timedelta(days=365)
DATES_BACK = timedelta(days=365)
DATES_AHEAD = timedelta(days=730)
HOOKS_BACK = timedelta(days=1)
HOOKS_AHEAD = timedelta(days=60)

CATEGORIES = {"task": "Tasks", "project": "Projects", "stage": "Stages", "hook": "Schedules"}


async def build(pool: asyncpg.Pool, viewer: Principal, sources: set[str]) -> bytes:
    now = datetime.now(UTC).replace(microsecond=0)
    rows: list = []
    wanted = sources & {"event", "external"}
    if wanted:
        rows, _ = await items.event_rows(pool, viewer, since=now - EVENTS_BACK, until=None)
        rows = [r for r in rows if ("event" if r["kind"] == "local" else "external") in wanted]
    dates = []
    if sources & {"task", "project", "stage"}:
        dates = await items.planner_dates(pool, viewer, (now - DATES_BACK).date(), (now + DATES_AHEAD).date()) or []
        dates = [r for r in dates if r["source"] in sources]
    runs: list = []
    if "hook" in sources:
        found = await items.hook_runs(pool, viewer, now - HOOKS_BACK, now + HOOKS_AHEAD)
        runs = found[0] if found else []
    return await asyncio.to_thread(_write, rows, dates, runs, now)


def _write(rows: list, dates: list, runs: list, now: datetime) -> bytes:
    events = [(row, store.from_row(row)) for row in rows]
    series = {(row["calendar_id"], event.uid): (row, event) for row, event in events if not event.recurrence_id}
    cancelled: dict[tuple, list[str]] = {}
    for row, event in events:
        if event.recurrence_id and event.cancelled:
            cancelled.setdefault((row["calendar_id"], event.uid), []).append(event.recurrence_id)

    entries: list[VEvent] = []
    for row, event in events:
        if event.cancelled:
            continue
        key = (row["calendar_id"], event.uid)
        master = series.get(key)
        try:
            entries.append(
                ics.vevent(
                    event,
                    uid=f"{master[0]['id'] if master else row['id']}@cerebro",
                    stamp=row["updated_at"],
                    exdates=cancelled.get(key),
                    series_zone=master[1].timezone if master else None,
                    category=row["calendar_name"],
                )
            )
        except (ValueError, OverflowError, KeyError):
            continue  # a row that cannot be written does not empty the feed
    for row in dates:
        title = row["title"] if row["source"] == "project" else f"{row['title']} ({row['project_name']})"
        uid = f"{row['source']}-{row['id']}@cerebro"
        block = items.task_block(row)
        if block is None:
            entries.append(ics.date_entry(uid, title, row["day"], now, CATEGORIES[row["source"]]))
        else:
            entries.append(ics.block_entry(uid, title, block[0], block[1], now, CATEGORIES[row["source"]]))
    for hook_id, name, moment in runs:
        uid = f"hook-{hook_id}-{moment:%Y%m%dT%H%M%SZ}@cerebro"
        entries.append(ics.time_entry(uid, name, moment, now, CATEGORIES["hook"]))
    return ics.write(entries, "cerebro")
