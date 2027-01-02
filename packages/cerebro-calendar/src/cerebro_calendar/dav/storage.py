"""The collections of one person and what writing to them does.

Each calendar of theirs is a collection, named by its id; a resource is every row of `events` with one
(calendar_id, uid), and `dav_resources` (kept by triggers, migration 004) gives it its address and
revision. The dates of planner are two more collections, read-only and computed on the spot.

Writes follow the rules of the API (writes.py): what a calendar or an event does not allow there, it
does not allow here."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from cerebro_calendar import items, providers, store, writes
from cerebro_calendar.dav import objects
from cerebro_calendar.dav.auth import Device
from cerebro_calendar.events import Event, Window, instances
from cerebro_calendar.recurrence import RuleError

DATES_BACK = timedelta(days=365)
DATES_AHEAD = timedelta(days=730)
VIRTUAL = {"tasks": ("Tasks", ("task",), "#64748b"), "project-dates": ("Project dates", ("project", "stage"), "#0d9488")}


class Forbidden(Exception):
    def __init__(self, message: str, condition: str | None = None) -> None:
        super().__init__(message)
        self.condition = condition


class PreconditionFailed(Exception):
    pass


class NotFound(Exception):
    pass


class UidConflict(Exception):
    def __init__(self, calendar_id: str, name: str) -> None:
        super().__init__("that UID is in use")
        self.calendar_id, self.name = calendar_id, name


@dataclass
class Collection:
    id: str  # a calendar id, or a key of VIRTUAL
    name: str
    color: str
    writable: bool
    calendar: asyncpg.Record | None = None  # None for the dates of planner
    rev: int = 0
    dates: list[asyncpg.Record] | None = None


@dataclass
class Resource:
    name: str
    etag: str
    uid: str = ""  # events.uid of its rows
    events: list[Event] | None = None
    data: str | None = None


def quoted(value: str | int) -> str:
    return f'"{value}"'


def etag_matches(header: str, etag: str) -> bool:
    return header.strip() == "*" or etag in [part.strip() for part in header.split(",")]


_CALENDARS = """
    SELECT c.*, coalesce(d.rev, 0) AS rev FROM calendars c
    LEFT JOIN dav_collections d ON d.calendar_id = c.id
    WHERE c.created_by_user_id = $1
"""


def _collection(row: asyncpg.Record) -> Collection:
    return Collection(str(row["id"]), row["name"], row["color"], providers.writable(row), row, row["rev"])


async def _dates(pool: asyncpg.Pool, device: Device, key: str) -> Collection | None:
    if not device.include_dates:
        return None
    today = datetime.now(UTC).date()
    rows = await items.planner_dates(pool, device.principal, today - DATES_BACK, today + DATES_AHEAD)
    if rows is None:
        return None
    name, sources, color = VIRTUAL[key]
    return Collection(key, name, color, False, dates=[r for r in rows if r["source"] in sources])


async def collections(pool: asyncpg.Pool, device: Device) -> list[Collection]:
    await writes.ensure_default(pool, device.principal)  # as the API does on the first listing
    rows = await pool.fetch(f"{_CALENDARS} ORDER BY NOT c.is_default, lower(c.name), c.id", device.principal.user_id)
    found = [_collection(row) for row in rows]
    for key in VIRTUAL:
        dates = await _dates(pool, device, key)
        if dates is not None:
            found.append(dates)
    return found


async def collection(pool: asyncpg.Pool, device: Device, collection_id: str) -> Collection:
    if collection_id in VIRTUAL:
        found = await _dates(pool, device, collection_id)
        if found is None:
            raise NotFound
        return found
    try:
        key = uuid.UUID(collection_id)
    except ValueError:
        raise NotFound from None
    row = await pool.fetchrow(f"{_CALENDARS} AND c.id = $2", device.principal.user_id, key)
    if row is None or str(row["id"]) != collection_id:
        raise NotFound
    return _collection(row)


def _date_resources(col: Collection) -> list[Resource]:
    found = []
    for row in col.dates or []:
        title = row["title"] if row["source"] == "project" else f"{row['title']} ({row['project_name']})"
        name = f"{row['source']}-{row['id']}.ics"
        category = {"task": "Tasks", "project": "Projects", "stage": "Stages"}[row["source"]]
        block = items.task_block(row)
        uid = f"{row['source']}-{row['id']}@cerebro"
        data = objects.date_object(uid, title, row["day"], category, block and block[:2])
        if block is None:
            event = Event(uid=name, title=title, all_day=True, start_date=row["day"], end_date=row["day"])
        else:
            event = Event(uid=name, title=title, all_day=False, start_at=block[0], end_at=block[1])
        found.append(Resource(name, quoted(hashlib.sha256(data.encode()).hexdigest()[:32]), name, [event], data))
    return found


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _render(resource: asyncpg.Record, rows: list[asyncpg.Record], kind: str) -> tuple[list[Event], str]:
    rows = sorted(rows, key=lambda r: r["recurrence_id"])
    events = [store.from_row(r) for r in rows]
    raw, base = resource["raw"], _json(resource["base"])
    if raw is None and kind == "caldav":
        raw = next((r["remote_raw"] for r in rows if not r["recurrence_id"]), None)
    stamp = max(r["updated_at"] for r in rows)
    return events, objects.render(events, resource["ics_uid"], stamp, raw, base)


async def resources(
    pool: asyncpg.Pool, col: Collection, *, names: list[str] | None = None, content: bool = False
) -> list[Resource]:
    """The live resources of a collection, with their events and object when `content` is asked."""
    if col.calendar is None:
        found = _date_resources(col)
        return found if names is None else [r for r in found if r.name in set(names)]
    params: list[Any] = [col.calendar["id"]]
    where = "calendar_id = $1 AND NOT deleted"
    if names is not None:
        params.append(names)
        where += " AND name = ANY($2::text[])"
    if not content:
        rows = await pool.fetch(f"SELECT name, uid, rev FROM dav_resources WHERE {where} ORDER BY name", *params)
        return [Resource(r["name"], quoted(r["rev"]), r["uid"]) for r in rows]
    async with pool.acquire() as conn, conn.transaction(isolation="repeatable_read"):
        rows = await conn.fetch(f"SELECT * FROM dav_resources WHERE {where} ORDER BY name", *params)
        events: dict[str, list[asyncpg.Record]] = {}
        for row in await conn.fetch(
            "SELECT * FROM events WHERE calendar_id = $1 AND uid = ANY($2::text[])",
            col.calendar["id"],
            [r["uid"] for r in rows],
        ):
            events.setdefault(row["uid"], []).append(row)
    found = []
    for row in rows:
        if row["uid"] not in events:
            continue
        try:
            held, data = _render(row, events[row["uid"]], col.calendar["kind"])
        except Exception:  # noqa: BLE001 - one event that cannot be written does not empty the calendar
            continue
        found.append(Resource(row["name"], quoted(row["rev"]), row["uid"], held, data))
    return found


def overlaps(events: list[Event], start: datetime, end: datetime) -> bool:
    """Whether any occurrence falls in [start, end) (RFC 4791, 9.9)."""
    window = Window(start, end, start.date(), (end - timedelta(microseconds=1)).date())
    replaced = frozenset(e.recurrence_id for e in events if e.recurrence_id)
    for event in events:
        if event.cancelled and event.recurrence_id:
            continue
        try:
            skip = frozenset() if event.recurrence_id else replaced
            if next(iter(instances(event, window, skip)), None) is not None:
                return True
        except (RuleError, ValueError, OverflowError):
            return True
    return False


async def changes(pool: asyncpg.Pool, col: Collection, since: int, limit: int | None) -> tuple[list, int, bool]:
    """`(name, etag or None when deleted)` of what changed after revision `since`, the revision
    reached, and whether the list was cut at `limit`."""
    current = await pool.fetchval("SELECT rev FROM dav_collections WHERE calendar_id = $1", col.calendar["id"]) or 0
    if since > current:
        raise ValueError("a token of the future")
    rows = await pool.fetch(
        "SELECT name, rev, deleted FROM dav_resources WHERE calendar_id = $1 AND rev > $2 "
        "AND ($2 > 0 OR NOT deleted) ORDER BY rev",
        col.calendar["id"],
        since,
    )
    cut = limit is not None and len(rows) > limit
    if cut:
        rows = rows[:limit]
        current = rows[-1]["rev"] if rows else since
    return [(r["name"], None if r["deleted"] else quoted(r["rev"])) for r in rows], current, cut


# --------------------------------------------------------------------------- writing


def _writable(col: Collection) -> asyncpg.Record:
    if col.calendar is None or not col.writable:
        raise Forbidden("this calendar is read-only", "need-privileges")
    return col.calendar


async def _locked(conn: asyncpg.Connection, calendar_id: uuid.UUID, name: str):
    """The live resource of that name and its rows, locked for this transaction (rows first, the
    order every other writer takes them in)."""
    uid = await conn.fetchval(
        "SELECT uid FROM dav_resources WHERE calendar_id = $1 AND name = $2 AND NOT deleted", calendar_id, name
    )
    if uid is None:
        return None, []
    rows = await conn.fetch(
        "SELECT * FROM events WHERE calendar_id = $1 AND uid = $2 ORDER BY recurrence_id FOR UPDATE", calendar_id, uid
    )
    resource = await conn.fetchrow(
        "SELECT * FROM dav_resources WHERE calendar_id = $1 AND name = $2 AND NOT deleted FOR UPDATE", calendar_id, name
    )
    if resource is None or resource["uid"] != uid or not rows:
        return None, []
    return resource, rows


def _provider_rules(calendar: asyncpg.Record, received: objects.Received, rows: list[asyncpg.Record]) -> None:
    """What the API would not let change in a connected calendar, or could not be sent to it."""
    for row in rows:
        if row["read_only_reason"] or (row["recurrence_id"] and not row["cancelled"]):
            raise Forbidden("this event is read-only: change it at the provider")
    if any(e.recurrence_id for e in received.events):
        raise Forbidden("this calendar is connected: single occurrences of a series cannot be changed here")
    if received.guests:
        raise Forbidden("this calendar is connected: guests are added at the provider, which invites them")
    for event in received.events:
        if event.cancelled:
            raise Forbidden("this calendar is connected: delete the event instead of cancelling it")
        problem = providers.why_not_writable(calendar["kind"], event)
        if problem:
            raise Forbidden(problem)


async def put(
    pool: asyncpg.Pool, device: Device, col: Collection, name: str, text: str, received: objects.Received,
    if_match: str | None, if_none_match: str | None,
) -> tuple[bool, str]:  # fmt: skip
    """Creates or replaces one resource. Returns whether it is new, and its ETag."""
    calendar = _writable(col)
    calendar_id = calendar["id"]
    events = received.events
    try:
        async with pool.acquire() as conn, conn.transaction():
            resource, rows = await _locked(conn, calendar_id, name)
            if if_none_match is not None and resource is not None and etag_matches(if_none_match, quoted(resource["rev"])):
                raise PreconditionFailed
            if if_match is not None and (resource is None or not etag_matches(if_match, quoted(resource["rev"]))):
                raise PreconditionFailed
            if resource is not None and received.uid != resource["ics_uid"]:
                raise UidConflict(col.id, name)
            if calendar["kind"] in providers.CONNECTED:
                _provider_rules(calendar, received, rows)
            if resource is None:
                other = await conn.fetchval(
                    "SELECT name FROM dav_resources WHERE calendar_id = $1 AND NOT deleted AND (ics_uid = $2 OR uid = $2)",
                    calendar_id,
                    received.uid,
                )
                if other is not None:
                    raise UidConflict(col.id, other)
                uid = received.uid
                await conn.execute("DELETE FROM dav_resources WHERE calendar_id = $1 AND name = $2", calendar_id, name)
                await conn.execute(
                    "INSERT INTO dav_resources (calendar_id, name, uid, ics_uid, rev) VALUES ($1, $2, $3, $3, 0)",
                    calendar_id,
                    name,
                    uid,
                )
            else:
                uid = resource["uid"]
            held = {r["recurrence_id"]: r for r in rows}
            # Occurrences kept as cancelled rows are shown as EXDATEs: sent back as such, they stay rows.
            master = next((e for e in events if not e.recurrence_id), None)
            kept = set()
            if master is not None:
                gone = {k for k, r in held.items() if k and r["cancelled"] and k in master.exdates}
                master.exdates = [k for k in master.exdates if k not in gone]
                kept = gone - {e.recurrence_id for e in events}
            for event in events:
                event.uid = uid
                row = held.get(event.recurrence_id)
                if row is None:
                    await writes.insert_event(conn, calendar, event, device.principal.name, device.principal.user_id)
                else:
                    event.color = row["color"]
                    if objects.snapshot(store.from_row(row)) != objects.snapshot(event):
                        await writes.save_event(conn, calendar, row, event)
            wanted = {e.recurrence_id for e in events} | kept
            removed = [r["id"] for key, r in held.items() if key not in wanted]
            if removed:
                await conn.execute("DELETE FROM events WHERE id = ANY($1::uuid[])", removed)
            # The triggers run now, so that the revision read below is the final one.
            await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
            stored = [
                store.from_row(r)
                for r in await conn.fetch(
                    "SELECT * FROM events WHERE calendar_id = $1 AND uid = $2 ORDER BY recurrence_id", calendar_id, uid
                )
            ]
            rev = await conn.fetchval(
                "UPDATE dav_resources SET raw = $3, base = $4, rev = dav_bump($1) "
                "WHERE calendar_id = $1 AND name = $2 AND NOT deleted RETURNING rev",
                calendar_id,
                name,
                text,
                json.dumps(objects.snapshots(stored)),
            )
    except asyncpg.UniqueViolationError:
        raise PreconditionFailed from None
    return resource is None, quoted(rev)


async def delete(pool: asyncpg.Pool, col: Collection, name: str, if_match: str | None) -> None:
    calendar = _writable(col)
    async with pool.acquire() as conn, conn.transaction():
        resource, rows = await _locked(conn, calendar["id"], name)
        if resource is None:
            raise NotFound
        if if_match is not None and not etag_matches(if_match, quoted(resource["rev"])):
            raise PreconditionFailed
        if calendar["kind"] in providers.CONNECTED and any(
            r["read_only_reason"] or (r["recurrence_id"] and not r["cancelled"]) for r in rows
        ):
            raise Forbidden("this event is read-only: delete it at the provider")
        await writes.remove_series(conn, calendar, resource["uid"])
