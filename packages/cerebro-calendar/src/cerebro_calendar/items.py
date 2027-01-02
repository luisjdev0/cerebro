"""What a range holds for one viewer: events of the calendars they can read (their own and imported
ones alike), and the dates other modules publish for them."""

from __future__ import annotations

import asyncio
import itertools
import json
import time
import unicodedata
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg

from cerebro_calendar import cron, providers, store
from cerebro_calendar.auth import Principal
from cerebro_calendar.events import Event, Window, ZoneError, instances, zone
from cerebro_calendar.recurrence import RuleError

SOURCES = ("event", "external", "task", "project", "stage", "hook")
MAX_ITEMS = 5000
MAX_ROWS = 20_000
MAX_HOOK_RUNS = 100  # per scheduled hook and range
EXPAND_SECONDS = 5.0
# How long the block of a task that only has the moment it is due lasts.
DUE_BLOCK = timedelta(minutes=30)
# No two zones are further apart: how much wider than the days asked for the dates are read.
ZONE_MARGIN = timedelta(days=2)

# The functions the other modules publish (their own migrations); absent when they are not deployed.
PLANNER_DATES = "cerebro_planner.calendar_dates(uuid,text,text[],jsonb,date,date)"
HOOK_SCHEDULES = "cerebro_hooks.calendar_schedules(uuid,text,text[])"


# Search ignores case and accents. The two tables give SQL what `fold` does here, without an extension.
ACCENTED = "\u00e1\u00e0\u00e4\u00e2\u00e3\u00e5\u00e9\u00e8\u00eb\u00ea\u00ed\u00ec\u00ef\u00ee\u00f3\u00f2\u00f6\u00f4\u00f5\u00fa\u00f9\u00fc\u00fb\u00f1\u00e7"
PLAIN = "aaaaaaeeeeiiiiooooouuuunc"


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def visible_condition(principal: Principal, params: list[Any]) -> str:
    """Which calendars (`c`) the caller may read and write: their own, among the token's. A caller
    who is no user has the ownerless ones if they are an administrator, and nothing otherwise."""
    conditions = []
    if principal.allowed_calendars is not None:
        params.append(sorted(principal.allowed_calendars))
        conditions.append(f"c.id::text = ANY(${len(params)}::text[])")
    if principal.user_id is not None:
        params.append(principal.user_id)
        conditions.append(f"c.created_by_user_id = ${len(params)}")
    else:
        conditions.append("c.created_by_user_id IS NULL" if principal.is_admin else "false")
    return " AND ".join(conditions)


# A series with occurrences changed on their own is not rewritten from here.
HAS_EXCEPTIONS = (
    "(e.rrule IS NOT NULL AND EXISTS (SELECT 1 FROM events o WHERE o.calendar_id = e.calendar_id "
    "AND o.uid = e.uid AND o.recurrence_id <> '' AND NOT o.cancelled))"
)


def read_only_reason(row: asyncpg.Record) -> str | None:
    """Why this event of a writable calendar cannot be changed (a code of remote/base.py REASONS)."""
    if row["kind"] == providers.IMPORT:
        return None
    if row["read_only_reason"]:
        return row["read_only_reason"]
    return "exceptions" if row["has_exceptions"] or row["recurrence_id"] else None


def editable(row: asyncpg.Record, principal: Principal) -> bool:
    return providers.writable(row) and read_only_reason(row) is None and principal.has_scope("write")


async def event_rows(
    pool: asyncpg.Pool,
    principal: Principal,
    *,
    since: datetime,
    until: datetime | None,
    calendar_id: uuid.UUID | None = None,
    query: str | None = None,
) -> tuple[list[asyncpg.Record], dict[tuple[uuid.UUID, str], frozenset[str]]]:
    """The stored events that may reach the range, with their calendar, and for each series the
    instances that other rows replace."""
    params: list[Any] = []
    where = [visible_condition(principal, params)]
    if calendar_id is not None:
        params.append(calendar_id)
        where.append(f"c.id = ${len(params)}")
    params.append(since)
    where.append(f"(e.span_end IS NULL OR e.span_end > ${len(params)})")
    if until is not None:
        params.append(until)
        where.append(f"e.span_start < ${len(params)}")
    if query:
        params.append("%" + fold(query).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        n = len(params)
        columns = ("e.title", "e.description", "e.location")
        where.append("(" + " OR ".join(f"translate(lower({c}), '{ACCENTED}', '{PLAIN}') LIKE ${n}" for c in columns) + ")")
    params.append(MAX_ROWS)
    rows = await pool.fetch(
        f"""
        SELECT e.*, c.name AS calendar_name, c.color AS calendar_color, c.kind, c.sync_mode, c.remote_writable,
               c.created_by_user_id AS calendar_owner, {HAS_EXCEPTIONS} AS has_exceptions
        FROM events e JOIN calendars c ON c.id = e.calendar_id
        WHERE {" AND ".join(where)}
        ORDER BY e.span_start, e.id LIMIT ${len(params)}
        """,
        *params,
    )
    replaced = await pool.fetch(
        """
        SELECT calendar_id, uid, array_agg(recurrence_id) AS keys FROM events
        WHERE calendar_id = ANY($1::uuid[]) AND recurrence_id <> ''
        GROUP BY calendar_id, uid
        """,
        list({row["calendar_id"] for row in rows}),
    )
    return rows, {(r["calendar_id"], r["uid"]): frozenset(r["keys"]) for r in replaced}


def _expand(
    rows: list[asyncpg.Record],
    replaced: dict[tuple[uuid.UUID, str], frozenset[str]],
    window: Window,
    tz,
    principal: Principal,
) -> tuple[list[dict[str, Any]], bool]:
    found: list[dict[str, Any]] = []
    deadline = time.monotonic() + EXPAND_SECONDS
    for row in rows:
        if len(found) >= MAX_ITEMS or time.monotonic() > deadline:
            return found, True
        if row["cancelled"]:
            continue
        event: Event = store.from_row(row)
        skip = frozenset() if event.recurrence_id else replaced.get((row["calendar_id"], event.uid), frozenset())
        writable = editable(row, principal)
        try:
            for key, start, end in itertools.islice(instances(event, window, skip), MAX_ITEMS - len(found)):
                found.append(
                    {
                        "source": "event" if row["kind"] == "local" else "external",
                        "id": row["id"],
                        "title": event.title,
                        "all_day": event.all_day,
                        "start": start.isoformat() if event.all_day else start.astimezone(tz).isoformat(),
                        "end": end.isoformat() if event.all_day else end.astimezone(tz).isoformat(),
                        "timezone": None if event.all_day else event.timezone,
                        "recurring": bool(event.rrule or event.recurrence_id),
                        "occurrence": key,
                        "calendar_id": row["calendar_id"],
                        "calendar_name": row["calendar_name"],
                        "color": event.color or row["calendar_color"],
                        "location": event.location,
                        "owner_user_id": row["calendar_owner"],
                        "mine": True,  # calendars are personal
                        "editable": writable,
                        "read_only_reason": read_only_reason(row),
                        "sync_pending": row["dirty"],
                    }
                )
        except (RuleError, ZoneError, OverflowError, ValueError):
            continue  # a row that cannot be expanded does not hide the rest
    return found, len(rows) >= MAX_ROWS


async def _published(pool: asyncpg.Pool, signature: str) -> bool:
    return await pool.fetchval("SELECT to_regprocedure($1) IS NOT NULL", signature)


async def planner_dates(pool: asyncpg.Pool, viewer: Principal, first: date, last: date) -> list[asyncpg.Record] | None:
    """Task due dates and project and stage target dates the viewer may read; None when planner is
    not available."""
    if not await _published(pool, PLANNER_DATES):
        return None
    try:
        return await pool.fetch(
            "SELECT * FROM cerebro_planner.calendar_dates($1, $2, $3, $4::jsonb, $5, $6)",
            viewer.user_id,
            viewer.access_level,
            None if viewer.token_modules is None else list(viewer.token_modules),
            json.dumps(viewer.token_scopes),
            first,
            last,
        )
    except (asyncpg.UndefinedTableError, asyncpg.UndefinedColumnError, asyncpg.UndefinedFunctionError):
        return None


def task_block(row: asyncpg.Record) -> tuple[datetime, datetime, str] | None:
    """`(start, end, zone)` of a task with a due time, in UTC; None when it is all day (no due time,
    or a planner that has no times yet). From its start time when it starts that same day, otherwise
    the half hour that begins when it is due."""
    if row.get("due_time") is None:
        return None
    try:
        tz = zone(row["timezone"] or "")
    except ZoneError:
        return None
    day = row["day"]
    due = datetime.combine(day, row["due_time"], tz).astimezone(UTC)
    if row["start_time"] is not None and row["start_date"] == day:
        start = datetime.combine(day, row["start_time"], tz).astimezone(UTC)
        if start < due:
            return start, due, row["timezone"]
    return due, due + DUE_BLOCK, row["timezone"]


async def hook_runs(
    pool: asyncpg.Pool, viewer: Principal, start: datetime, end: datetime
) -> tuple[list[tuple[uuid.UUID, str, datetime]], bool] | None:
    """The scheduled runs to come of the enabled hooks, for an administrator; None when hooks is not
    available."""
    if not viewer.is_admin:
        return [], False
    if not await _published(pool, HOOK_SCHEDULES):
        return None
    try:
        rows = await pool.fetch(
            "SELECT * FROM cerebro_hooks.calendar_schedules($1, $2, $3)",
            viewer.user_id,
            viewer.access_level,
            None if viewer.token_modules is None else list(viewer.token_modules),
        )
    except (asyncpg.UndefinedTableError, asyncpg.UndefinedColumnError, asyncpg.UndefinedFunctionError):
        return None
    return await asyncio.to_thread(_runs, rows, start, end)


def _runs(rows: list[asyncpg.Record], start: datetime, end: datetime) -> tuple[list, bool]:
    found: list[tuple[uuid.UUID, str, datetime]] = []
    truncated = False
    for row in rows:
        try:
            schedule = cron.parse(row["cron"]) if row["cron"] else None
            moment = row["next_run_at"]
            if moment < start:
                if schedule is None:
                    continue
                moment = schedule.next_after(start - timedelta(seconds=1), row["timezone"])
            count = 0
            while moment < end:
                if count >= MAX_HOOK_RUNS or len(found) >= MAX_ITEMS:
                    truncated = True
                    break
                found.append((row["id"], row["name"], moment.astimezone(UTC)))
                count += 1
                if schedule is None:
                    break
                moment = schedule.next_after(moment, row["timezone"])
        except cron.CronError:
            continue
    return found, truncated


async def collect(
    pool: asyncpg.Pool,
    viewer: Principal,
    window: Window,
    tz,
    *,
    sources: set[str],
    calendar_id: uuid.UUID | None = None,
    query: str | None = None,
    mine: bool = False,
) -> dict[str, Any]:
    found: list[dict[str, Any]] = []
    unavailable: list[str] = []
    truncated = False
    wanted_events = sources & {"event", "external"}
    if wanted_events:
        rows, replaced = await event_rows(
            pool, viewer, since=window.start - timedelta(days=1), until=window.end + timedelta(days=1),
            calendar_id=calendar_id, query=query,
        )  # fmt: skip
        rows = [r for r in rows if ("event" if r["kind"] == "local" else "external") in wanted_events]
        expanded, truncated = await asyncio.to_thread(_expand, rows, replaced, window, tz, viewer)
        found.extend(expanded)

    # A calendar filter asks for that calendar's events only.
    if calendar_id is None:
        needle = fold(query) if query else None
        planner = sources & {"task", "project", "stage"}
        if planner:
            # wider: a timed task may fall on another day in the zone asked for
            dates = await planner_dates(pool, viewer, window.first_day - ZONE_MARGIN, window.last_day + ZONE_MARGIN)
            if dates is None:
                unavailable.extend(s for s in SOURCES if s in planner)
            for row in dates or []:
                if row["source"] not in planner or (mine and not row["mine"]):
                    continue
                if needle and needle not in fold(row["title"]):
                    continue
                block = task_block(row)
                if block is None:
                    if not window.first_day <= row["day"] <= window.last_day:
                        continue
                    start = end = row["day"].isoformat()
                else:
                    if not (block[0] < window.end and block[1] > window.start):
                        continue
                    start, end = block[0].astimezone(tz).isoformat(), block[1].astimezone(tz).isoformat()
                item = _date_item(
                    row["source"], row["id"], row["title"], start, all_day=block is None,
                    status=row["status"], project=row["project_slug"], project_name=row["project_name"],
                    owner_user_id=row["owner_user_id"], mine=row["mine"],
                )  # fmt: skip
                if block is not None:
                    item.update(end=end, timezone=block[2])
                found.append(item)
        if "hook" in sources and not mine:  # a scheduled run is nobody's
            runs = await hook_runs(pool, viewer, window.start, window.end)
            if runs is None:
                unavailable.append("hook")
            else:
                truncated = truncated or runs[1]
                for hook_id, name, moment in runs[0]:
                    if needle and needle not in fold(name):
                        continue
                    when = moment.astimezone(tz).isoformat()
                    found.append(_date_item("hook", hook_id, name, when, all_day=False, mine=False))

    found.sort(key=_order)
    if len(found) > MAX_ITEMS:
        found, truncated = found[:MAX_ITEMS], True
    return {"items": found, "total": len(found), "truncated": truncated, "unavailable": unavailable}


def _date_item(source: str, item_id: uuid.UUID, title: str, when: str, *, all_day: bool, **extra: Any) -> dict[str, Any]:
    return {
        "source": source, "id": item_id, "title": title, "all_day": all_day, "start": when, "end": when,
        "timezone": None, "recurring": False, "occurrence": when, "editable": False, **extra,
    }  # fmt: skip


def _order(item: dict[str, Any]) -> tuple:
    start = item["start"]
    if item["all_day"]:
        return (start, 0, "", item["title"])
    return (start[:10], 1, datetime.fromisoformat(start).astimezone(UTC).isoformat(), item["title"])
