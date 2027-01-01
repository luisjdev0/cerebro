"""FastAPI app: calendars (local ones, imported .ics subscriptions and connected ones), events, the range
query that also brings the dates of other modules, each person's subscription feed, and health. The
endpoints of connected accounts and integrations are in connections.py.

Who can do what:

- Calendars are personal: a calendar and its events are read and written only by the user who owns
  it. Administrators, group `owner` accounts and groups reach nobody else's (404, as if absent).
- Imported calendars are read-only, and read like any other.
- Connected calendars (Google, Microsoft, CalDAV) take changes when they are two-way; some of their
  events stay read-only (`read_only_reason`).
- Dates of other modules follow those modules' own rules.
- A token narrows: its scopes, its modules and `module_scopes.calendar.calendars`.
"""

import hashlib
import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from cerebro_calendar import connections, feed, items, logsafe, providers, recurrence, secretbox, store
from cerebro_calendar.auth import Principal, load_viewer, require_read, require_write
from cerebro_calendar.config import Settings, get_settings, require_api_token
from cerebro_calendar.db import apply_migrations, check_health, create_pool
from cerebro_calendar.events import (
    MAX_DESCRIPTION_CHARS,
    MAX_DURATION_DAYS,
    MAX_LOCATION_CHARS,
    MAX_REMINDER_MINUTES,
    MAX_REMINDERS,
    MAX_TITLE_CHARS,
    Event,
    Window,
    ZoneError,
    zone,
)
from cerebro_calendar.fetcher import MAX_URL_CHARS, FetchError, normalize_url
from cerebro_calendar.remote.base import REASONS, changed
from cerebro_calendar.sync import Busy, Syncer

logger = logging.getLogger("cerebro_calendar.api")

Source = Literal["event", "external", "task", "project", "stage", "hook"]
DEFAULT_NAME = "My events"
DEFAULT_COLOR = "#3b82f6"
IMPORT_COLOR = "#8b5cf6"
MAX_NAME_CHARS = 100
MAX_QUERY_CHARS = 200
MAX_LOCAL_CALENDARS = 50
MAX_IMPORTED_CALENDARS = 30
MAX_SYNCED_CALENDARS = 50
MAX_RANGE_DAYS = 732
DEFAULT_RANGE_DAYS = 30
MIN_YEAR = 1900
MAX_YEAR = 2200
FEED_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,100}$")


# --------------------------------------------------------------------------- models


class StrictIn(BaseModel):
    """Base for INPUT models: an unknown field is a 422, never silently ignored."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _no_nul(cls, values: Any) -> Any:
        if isinstance(values, dict) and any(isinstance(v, str) and "\x00" in v for v in values.values()):
            raise ValueError("text cannot contain NUL characters")
        return values


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_CHARS)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_CHARS)]
Color = Annotated[str, StringConstraints(to_lower=True, pattern=r"^#[0-9a-fA-F]{6}$")]
When = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=40)]
Zone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Url = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_URL_CHARS)]
Description = Annotated[str, StringConstraints(max_length=MAX_DESCRIPTION_CHARS)]
Location = Annotated[str, StringConstraints(max_length=MAX_LOCATION_CHARS)]
Rrule = Annotated[str, StringConstraints(max_length=recurrence.MAX_RULE_CHARS)]
Reminder = Annotated[int, Field(ge=0, le=MAX_REMINDER_MINUTES)]


class CalendarCreate(StrictIn):
    name: Name = Field(description="Display name.")
    color: Color | None = Field(default=None, description="Colour as `#rrggbb`.")


class CalendarImport(StrictIn):
    name: Name = Field(description="Display name.")
    url: Url = Field(description="Address of the .ics file (http, https or webcal). A secret: stored encrypted, never returned.")
    color: Color | None = Field(default=None, description="Colour as `#rrggbb`.")
    refresh_minutes: int = Field(default=60, ge=15, le=1440, description="How often it is read again.")


class CalendarUpdate(StrictIn):
    name: Name | None = Field(default=None, description="New name.")
    color: Color | None = Field(default=None, description="New colour as `#rrggbb`.")
    url: Url | None = Field(default=None, description="Imported calendars: new address. Its events are replaced.")
    refresh_minutes: int | None = Field(default=None, ge=15, le=1440, description="Imported and connected calendars: how often it is read again.")
    sync_mode: Literal["two_way", "read_only"] | None = Field(default=None, description="Connected calendars: whether changes made here are sent to the provider.")
    discard_pending: bool = Field(default=False, description="With `sync_mode` `read_only`: drop the changes not sent yet, instead of refusing.")


class EventCreate(StrictIn):
    calendar_id: UUID | None = Field(default=None, description="Calendar to add it to. The caller's own \"My events\" when missing.")
    title: Title = Field(description="What it is.")
    start: When = Field(description="`YYYY-MM-DD` for an all-day event, else an ISO 8601 date and time; without an offset it is read in `timezone`.")
    end: When | None = Field(default=None, description="Same form as `start`. All-day: the last day, included. One hour after the start (or the same day) when missing.")
    all_day: bool | None = Field(default=None, description="Taken from the form of `start` when missing.")
    timezone: Zone = Field(default="UTC", description="IANA time zone, such as Europe/Madrid. A series keeps its wall-clock time in it.")
    rrule: Rrule | None = Field(default=None, description="RFC 5545 recurrence, such as `FREQ=WEEKLY;BYDAY=MO,WE`. FREQ is DAILY, WEEKLY, MONTHLY or YEARLY.")
    description: Description | None = Field(default=None, description="Details.")
    location: Location | None = Field(default=None, description="Place.")
    reminder_minutes: list[Reminder] = Field(default_factory=list, max_length=MAX_REMINDERS, description="Reminders, in minutes before the start.")
    color: Color | None = Field(default=None, description="Colour of this event; the calendar's when missing.")


class EventUpdate(StrictIn):
    """Only the fields given change. Null or an empty string clears an optional one."""

    calendar_id: UUID | None = Field(default=None, description="Move it to this calendar.")
    title: Title | None = Field(default=None, description="New title.")
    start: When | None = Field(default=None, description="New start. Without `end` the duration is kept.")
    end: When | None = Field(default=None, description="New end.")
    all_day: bool | None = Field(default=None, description="Change between all-day and timed; give `start` too.")
    timezone: Zone | None = Field(default=None, description="New IANA time zone.")
    rrule: Rrule | None = Field(default=None, description="New recurrence; null or empty makes it a single event.")
    description: Description | None = Field(default=None, description="New details.")
    location: Location | None = Field(default=None, description="New place.")
    reminder_minutes: list[Reminder] | None = Field(default=None, max_length=MAX_REMINDERS, description="New reminders, the whole list.")
    color: Color | Literal[""] | None = Field(default=None, description="New colour; null or empty goes back to the calendar's.")


class FeedUpdate(StrictIn):
    sources: list[Source] | None = Field(default=None, max_length=12, description="What the feed includes. `hook` only for administrators.")


class CalendarOut(BaseModel):
    id: UUID
    name: str
    color: str
    kind: Literal["local", "ics", "google", "microsoft", "caldav"]
    is_default: bool
    connection_id: UUID | None
    account: str | None
    sync_mode: Literal["two_way", "read_only"] | None
    remote_writable: bool | None  # connected: the account may write it at the provider
    pending_changes: int
    needs_reconnect: bool
    read_only: bool
    mine: bool
    editable: bool  # the caller may add and change its events
    manageable: bool  # the caller may rename or delete it
    owner_user_id: UUID | None
    owner_name: str | None
    events: int
    source_host: str | None
    refresh_minutes: int | None
    last_sync_at: datetime | None
    last_attempt_at: datetime | None
    sync_error: str | None
    created_at: datetime
    updated_at: datetime


class CalendarList(BaseModel):
    items: list[CalendarOut]
    total: int


class DeleteOut(BaseModel):
    id: UUID
    status: str


class EventOut(BaseModel):
    id: UUID
    source: Literal["event", "external"]
    calendar_id: UUID
    calendar_name: str
    title: str
    all_day: bool
    start: str
    end: str
    timezone: str | None
    rrule: str | None
    exdates: list[str]
    recurrence_id: str | None
    description: str | None
    location: str | None
    reminder_minutes: list[int]
    color: str
    cancelled: bool
    read_only: bool
    editable: bool
    read_only_reason: str | None
    read_only_detail: str | None
    sync_pending: bool
    owner_user_id: UUID | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class Item(BaseModel):
    source: Source
    id: UUID
    title: str
    all_day: bool
    start: str
    end: str
    timezone: str | None
    recurring: bool
    occurrence: str
    editable: bool
    mine: bool
    owner_user_id: UUID | None = None
    calendar_id: UUID | None = None
    calendar_name: str | None = None
    color: str | None = None
    location: str | None = None
    project: str | None = None
    project_name: str | None = None
    status: str | None = None
    read_only_reason: str | None = None
    sync_pending: bool = False


class ItemList(BaseModel):
    items: list[Item]
    total: int
    truncated: bool
    unavailable: list[Source]
    start: date
    end: date
    timezone: str


class FeedOut(BaseModel):
    enabled: bool
    url: str | None  # the whole link, when the deployment has a public address
    path: str | None
    sources: list[Source]
    created_at: datetime | None
    rotated_at: datetime | None


class StatusOut(BaseModel):
    status: str


# --------------------------------------------------------------------------- helpers


def invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def time_zone(name: str):
    try:
        return zone(name)
    except ZoneError as exc:
        raise invalid(str(exc)) from exc


def parse_when(text: str, tz) -> date | datetime:
    try:
        if len(text) == 10:
            value: date | datetime = date.fromisoformat(text)
        else:
            value = datetime.fromisoformat(text)
            if value.tzinfo is None:
                value = value.replace(tzinfo=tz)
    except ValueError as exc:
        raise invalid("dates are YYYY-MM-DD, or ISO 8601 such as 2027-03-01T09:30") from exc
    if not MIN_YEAR <= value.year <= MAX_YEAR:
        raise invalid(f"years must be between {MIN_YEAR} and {MAX_YEAR}")
    return value.astimezone(UTC) if isinstance(value, datetime) else value


def clean_rule(text: str | None, all_day: bool, tz) -> str | None:
    """The rule to store, with `UNTIL` in the form RFC 5545 asks of this kind of event."""
    if not text or not text.strip():
        return None
    try:
        rule = recurrence.parse(text)
    except recurrence.RuleError as exc:
        raise invalid(str(exc)) from exc
    text = text.strip().upper().removeprefix("RRULE:").strip(";")
    if rule.until:
        last = recurrence.parse_until(rule.until, tz)
        value = last.strftime("%Y%m%d") if all_day else last.replace(tzinfo=tz).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        text = re.sub(r"UNTIL=[^;]+", f"UNTIL={value}", text)
    return text


def build_event(
    *, uid: str, title: str, start: str, end: str | None, all_day: bool | None, timezone: str, rrule: str | None,
    description: str | None, location: str | None, reminder_minutes: list[int], color: str | None,
) -> Event:  # fmt: skip
    tz = time_zone(timezone)
    first = parse_when(start, tz)
    if all_day is None:
        all_day = not isinstance(first, datetime)
    if all_day == isinstance(first, datetime):
        raise invalid("an all-day event takes dates (YYYY-MM-DD); a timed one takes a date and time")
    last = parse_when(end, tz) if end else (first if all_day else first + timedelta(hours=1))
    if isinstance(last, datetime) != isinstance(first, datetime):
        raise invalid("`start` and `end` must have the same form")
    if last < first:
        raise invalid("`end` cannot be before `start`")
    if last - first > timedelta(days=MAX_DURATION_DAYS):
        raise invalid(f"an event lasts at most {MAX_DURATION_DAYS} days")
    event = Event(
        uid=uid,
        title=title,
        all_day=all_day,
        timezone=timezone,
        rrule=clean_rule(rrule, all_day, tz),
        description=description or None,
        location=location or None,
        reminder_minutes=sorted(set(reminder_minutes)),
        color=color or None,
    )
    if all_day:
        event.start_date, event.end_date = first, last
    else:
        event.start_at, event.end_at = first, last
    return event


def calendar_out(row: asyncpg.Record, principal: Principal) -> dict[str, Any]:
    local = row["kind"] == providers.LOCAL
    owner = row["created_by_user_id"]
    return {
        "id": row["id"],
        "name": row["name"],
        "color": row["color"],
        "kind": row["kind"],
        "is_default": row["is_default"],
        "read_only": not providers.writable(row),
        "mine": owner == principal.user_id,
        "editable": providers.writable(row) and principal.has_scope("write"),
        "connection_id": row["connection_id"],
        "account": row["account"],
        "sync_mode": row["sync_mode"],
        "remote_writable": row["remote_writable"] if row["kind"] in providers.CONNECTED else None,
        "pending_changes": row["pending_changes"],
        "needs_reconnect": row["connection_status"] == "reauth",
        "manageable": principal.has_scope("write"),
        "owner_user_id": owner,
        "owner_name": row["owner_name"],
        "events": row["events"],
        "source_host": row["source_host"] or row["server_host"],
        "refresh_minutes": None if local else row["refresh_minutes"],
        "last_sync_at": row["last_sync_at"],
        "last_attempt_at": row["last_attempt_at"],
        "sync_error": row["sync_error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


CALENDAR_SELECT = """
    SELECT c.*, u.name AS owner_name, k.account, k.server_host, k.status AS connection_status,
           (SELECT count(*)::int FROM events e WHERE e.calendar_id = c.id) AS events,
           (SELECT count(*)::int FROM events e WHERE e.calendar_id = c.id AND e.dirty)
           + (SELECT count(*)::int FROM deletions d WHERE d.calendar_id = c.id) AS pending_changes
    FROM calendars c LEFT JOIN cerebro_auth.users u ON u.id = c.created_by_user_id
    LEFT JOIN connections k ON k.id = c.connection_id
"""


async def find_calendar(db: asyncpg.Pool | asyncpg.Connection, principal: Principal, calendar_id: UUID) -> asyncpg.Record:
    params: list[Any] = [calendar_id]
    visible = items.visible_condition(principal, params)
    row = await db.fetchrow(f"{CALENDAR_SELECT} WHERE c.id = $1 AND {visible}", *params)
    if row is None:
        raise not_found("calendar")
    return row


async def writable_calendar(db: asyncpg.Pool, principal: Principal, calendar_id: UUID) -> asyncpg.Record:
    """A calendar whose events the caller may change. Every event write goes through here."""
    row = await find_calendar(db, principal, calendar_id)
    if not providers.writable(row):
        detail = "an imported calendar is read-only" if row["kind"] == providers.IMPORT else "this calendar is read-only"
        raise HTTPException(status.HTTP_409_CONFLICT, detail=detail)
    return row


def check_event_writable(row: asyncpg.Record) -> None:
    reason = items.read_only_reason(row)
    if reason:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"this event is read-only: {REASONS[reason]}")


def check_provider_takes(kind: str, event: Event) -> None:
    problem = providers.why_not_writable(kind, event)
    if problem:
        raise invalid(problem)


async def push_soon(db: asyncpg.Pool | asyncpg.Connection, calendar_id: UUID) -> None:
    """The next round of the scheduler sends what changed."""
    await db.execute("UPDATE calendars SET next_sync_at = now() WHERE id = $1", calendar_id)


async def ensure_default(pool: asyncpg.Pool, principal: Principal) -> UUID | None:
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


async def check_may_create(pool: asyncpg.Pool, principal: Principal, kind: str) -> None:
    if principal.allowed_calendars is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="a token limited to some calendars cannot create one")
    if principal.user_id is None and not principal.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="a calendar needs a user, or the root token")
    count = await pool.fetchval(
        "SELECT count(*) FROM calendars WHERE created_by_user_id IS NOT DISTINCT FROM $1 AND kind = ANY($2::text[])",
        principal.user_id,
        list(providers.CONNECTED) if kind in providers.CONNECTED else [kind],
    )
    limit = {providers.LOCAL: MAX_LOCAL_CALENDARS, providers.IMPORT: MAX_IMPORTED_CALENDARS}.get(kind, MAX_SYNCED_CALENDARS)
    if count >= limit:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"you already have {limit} calendars of this kind")


EVENT_SELECT = f"""
    SELECT e.*, c.name AS calendar_name, c.color AS calendar_color, c.kind, c.sync_mode, c.remote_writable,
           c.created_by_user_id AS calendar_owner, {items.HAS_EXCEPTIONS} AS has_exceptions
    FROM events e JOIN calendars c ON c.id = e.calendar_id
"""


async def find_event(db: asyncpg.Pool, principal: Principal, event_id: UUID) -> asyncpg.Record:
    params: list[Any] = [event_id]
    visible = items.visible_condition(principal, params)
    row = await db.fetchrow(f"{EVENT_SELECT} WHERE e.id = $1 AND {visible}", *params)
    if row is None:
        raise not_found("event")
    return row


def event_out(row: asyncpg.Record, principal: Principal) -> dict[str, Any]:
    local = row["kind"] == providers.LOCAL
    if row["all_day"]:
        start, end = row["start_date"].isoformat(), row["end_date"].isoformat()
    else:
        try:
            tz = zone(row["timezone"])
        except ZoneError:
            tz = UTC
        start, end = row["start_at"].astimezone(tz).isoformat(), row["end_at"].astimezone(tz).isoformat()
    reason = items.read_only_reason(row)
    return {
        **{key: row[key] for key in ("id", "calendar_id", "calendar_name", "title", "all_day", "rrule", "description")},
        **{key: row[key] for key in ("location", "cancelled", "created_by", "created_at", "updated_at")},
        "source": "event" if local else "external",
        "start": start,
        "end": end,
        "timezone": None if row["all_day"] else row["timezone"],
        "exdates": list(row["exdates"]),
        "recurrence_id": row["recurrence_id"] or None,
        "reminder_minutes": list(row["reminder_minutes"]),
        "color": row["color"] or row["calendar_color"],
        "read_only": not providers.writable(row) or reason is not None,
        "editable": items.editable(row, principal),
        "read_only_reason": reason,
        "read_only_detail": REASONS.get(reason),
        "sync_pending": row["dirty"],
        "owner_user_id": row["calendar_owner"],
    }


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def feed_user(principal: Principal) -> UUID:
    if principal.user_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="a feed link belongs to a user account: sign in as one")
    if principal.narrowed():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="a token limited to some modules, calendars or projects cannot manage the feed link",
        )
    return principal.user_id


def feed_out(row: asyncpg.Record | None, settings: Settings) -> dict[str, Any]:
    if row is None:
        return {
            "enabled": False, "url": None, "path": None, "sources": [],
            "created_at": None, "rotated_at": None,
        }  # fmt: skip
    try:
        token = secretbox.decrypt(settings.calendar_secret_key, row["token_enc"])
    except secretbox.SecretError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    path = f"/api/calendar/feed/{token}.ics"
    public = settings.cerebro_public_url.rstrip("/")
    return {
        "enabled": True,
        "url": public + path if public else None,
        "path": path,
        "sources": list(row["sources"]),
        "created_at": row["created_at"],
        "rotated_at": row["rotated_at"],
    }


def new_token(settings: Settings) -> tuple[str, str]:
    """The hash and the encrypted form of a fresh feed secret."""
    token = secrets.token_urlsafe(32)
    try:
        return token_hash(token), secretbox.encrypt(settings.calendar_secret_key, token)
    except secretbox.SecretError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


def import_source(settings: Settings, url: str) -> tuple[str, str]:
    """The encrypted address and its host."""
    try:
        url = normalize_url(url)
    except FetchError as exc:
        raise invalid(str(exc)) from exc
    try:
        encrypted = secretbox.encrypt(settings.calendar_secret_key, url)
    except secretbox.SecretError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return encrypted, url.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0][:255]


# --------------------------------------------------------------------------- app


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        logsafe.install()
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)
        app.state.pool = pool
        app.state.settings = settings
        app.state.syncer = Syncer(pool, settings)
        if settings.calendar_scheduler:
            app.state.syncer.start()
        try:
            yield
        finally:
            await app.state.syncer.stop()
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-calendar", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Without the rejected input: it may be a secret address.
        errors = [{key: e[key] for key in ("type", "loc", "msg") if key in e} for e in exc.errors()]
        return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def get_syncer(request: Request) -> Syncer:
        return request.app.state.syncer

    Pool = Annotated[asyncpg.Pool, Depends(get_pool)]
    Sync = Annotated[Syncer, Depends(get_syncer)]
    Reader = Annotated[Principal, Depends(require_read)]
    Writer = Annotated[Principal, Depends(require_write)]
    CalendarId = Annotated[UUID, Path(description="Calendar id.")]
    EventId = Annotated[UUID, Path(description="Event id.")]

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        if not await check_health(request.app.state.pool):
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unreachable")
        return {"status": "ok"}

    # ---------------------------------------------------------------- calendars

    @app.get(
        "/calendars",
        response_model=CalendarList,
        tags=["Calendars"],
        summary="List calendars",
        description="The caller's own calendars, local, imported and connected: calendars are personal. Creates \"My events\" the first time.",
    )
    async def list_calendars(pool: Pool, principal: Reader):
        await ensure_default(pool, principal)
        params: list[Any] = []
        where = items.visible_condition(principal, params)
        rows = await pool.fetch(f"{CALENDAR_SELECT} WHERE {where} ORDER BY NOT c.is_default, lower(c.name), c.id", *params)
        return {"items": [calendar_out(row, principal) for row in rows], "total": len(rows)}

    @app.post(
        "/calendars",
        response_model=CalendarOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Calendars"],
        summary="Create a calendar",
        description="A local calendar of the caller's own.",
    )
    async def create_calendar(body: CalendarCreate, pool: Pool, principal: Writer):
        await check_may_create(pool, principal, providers.LOCAL)
        calendar_id = await pool.fetchval(
            "INSERT INTO calendars (name, color, created_by, created_by_user_id) VALUES ($1, $2, $3, $4) RETURNING id",
            body.name,
            body.color or DEFAULT_COLOR,
            principal.name,
            principal.user_id,
        )
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    @app.post(
        "/calendars/import",
        response_model=CalendarOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Calendars"],
        summary="Import a calendar by address",
        description=(
            "Subscribes to an external .ics calendar, read-only, and reads it once before answering; "
            "`sync_error` says why when that fails. Only public addresses unless the operator allows private ones."
        ),
    )
    async def import_calendar(body: CalendarImport, pool: Pool, syncer: Sync, principal: Writer):
        await check_may_create(pool, principal, providers.IMPORT)
        encrypted, host = import_source(settings, body.url)
        calendar_id = await pool.fetchval(
            "INSERT INTO calendars (name, color, kind, created_by, created_by_user_id, source_url_enc, source_host, "
            "refresh_minutes, next_sync_at) VALUES ($1, $2, 'ics', $3, $4, $5, $6, $7, now()) RETURNING id",
            body.name,
            body.color or IMPORT_COLOR,
            principal.name,
            principal.user_id,
            encrypted,
            host,
            body.refresh_minutes,
        )
        try:
            await syncer.sync(calendar_id)
        except Busy:
            pass  # the scheduler got to it first
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    @app.get(
        "/calendars/{calendar_id}",
        response_model=CalendarOut,
        tags=["Calendars"],
        summary="Read a calendar",
        description="One calendar, with the state of its last refresh when it is imported.",
    )
    async def get_calendar(calendar_id: CalendarId, pool: Pool, principal: Reader):
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    @app.patch(
        "/calendars/{calendar_id}",
        response_model=CalendarOut,
        tags=["Calendars"],
        summary="Change a calendar",
        description=(
            "Name and colour; for an imported one also its address and refresh interval; for a connected one its "
            "refresh interval and `sync_mode`."
        ),
    )
    async def update_calendar(calendar_id: CalendarId, body: CalendarUpdate, pool: Pool, syncer: Sync, principal: Writer):
        row = await find_calendar(pool, principal, calendar_id)
        if body.url is not None and row["kind"] != providers.IMPORT:
            raise invalid("only an imported calendar has an address")
        if row["kind"] == providers.LOCAL and body.refresh_minutes is not None:
            raise invalid("a local calendar has nothing to refresh")
        if body.sync_mode is not None:
            await change_mode(pool, syncer, row, body.sync_mode, body.discard_pending)
        changes: dict[str, Any] = {
            k: v for k, v in body.model_dump(exclude={"url", "sync_mode", "discard_pending"}).items() if v is not None
        }
        source = import_source(settings, body.url) if body.url is not None else None
        if source:
            changes.update(source_url_enc=source[0], source_host=source[1], etag=None, last_modified=None,
                           last_sync_at=None, sync_error=None)  # fmt: skip
        if changes:
            names = ", ".join(f"{key} = ${n}" for n, key in enumerate(changes, start=2))
            async with pool.acquire() as conn, conn.transaction():
                await conn.execute(f"UPDATE calendars SET {names}, updated_at = now() WHERE id = $1", calendar_id, *changes.values())
                if source:
                    await conn.execute("DELETE FROM events WHERE calendar_id = $1", calendar_id)
        if source:
            try:
                await syncer.sync(calendar_id)
            except Busy:
                await pool.execute("UPDATE calendars SET next_sync_at = now() WHERE id = $1", calendar_id)
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    async def change_mode(pool: asyncpg.Pool, syncer: Syncer, row: asyncpg.Record, mode: str, discard: bool) -> None:
        if row["kind"] not in providers.CONNECTED:
            raise invalid("only a connected calendar has a sync mode")
        if mode == row["sync_mode"]:
            return
        if mode == "two_way":
            if not row["remote_writable"]:
                raise invalid("the account cannot write this calendar at the provider")
            await pool.execute("UPDATE calendars SET sync_mode = $2, updated_at = now() WHERE id = $1", row["id"], mode)
            return
        async with pool.acquire() as conn, conn.transaction():
            current = await conn.fetchrow(
                f"{CALENDAR_SELECT} WHERE c.id = $1 FOR UPDATE OF c", row["id"]
            )
            if current["syncing_until"] is not None and current["syncing_until"] > datetime.now(UTC):
                raise HTTPException(status.HTTP_409_CONFLICT, detail="it is being synchronized; try again shortly")
            if current["pending_changes"] and not discard:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    detail=f"{current['pending_changes']} changes are not sent yet: synchronize first, or set discard_pending",
                )
            # The provider's version comes back whole on the next read.
            if current["pending_changes"]:
                await conn.execute("DELETE FROM events WHERE calendar_id = $1 AND dirty AND remote_id IS NULL", row["id"])
                await conn.execute(
                    "UPDATE events SET dirty = false, remote_etag = NULL WHERE calendar_id = $1 AND dirty", row["id"]
                )
                await conn.execute("DELETE FROM deletions WHERE calendar_id = $1", row["id"])
                await conn.execute("UPDATE calendars SET sync_token = NULL WHERE id = $1", row["id"])
            await conn.execute(
                "UPDATE calendars SET sync_mode = $2, next_sync_at = now(), updated_at = now() WHERE id = $1",
                row["id"],
                mode,
            )

    @app.delete(
        "/calendars/{calendar_id}",
        response_model=DeleteOut,
        tags=["Calendars"],
        summary="Delete a calendar",
        description=(
            "Deletes it with all its events. \"My events\" cannot be deleted. A connected calendar stops being "
            "synchronized: only the copy here is removed, nothing at the provider."
        ),
    )
    async def delete_calendar(calendar_id: CalendarId, pool: Pool, principal: Writer):
        row = await find_calendar(pool, principal, calendar_id)
        if row["is_default"]:
            raise HTTPException(status.HTTP_409_CONFLICT, detail='"My events" cannot be deleted')
        await pool.execute("DELETE FROM calendars WHERE id = $1", calendar_id)
        return {"id": calendar_id, "status": "deleted"}

    @app.post(
        "/calendars/{calendar_id}/sync",
        response_model=CalendarOut,
        tags=["Calendars"],
        summary="Refresh an imported or connected calendar now",
        description="Reads the source again, sends the pending changes of a two-way one, and answers with the outcome.",
    )
    async def sync_calendar(calendar_id: CalendarId, pool: Pool, syncer: Sync, principal: Writer):
        row = await find_calendar(pool, principal, calendar_id)
        if row["kind"] == providers.LOCAL:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="a local calendar has nothing to refresh")
        wait = timedelta(seconds=settings.calendar_manual_sync_seconds)
        if row["last_attempt_at"] is not None and datetime.now(UTC) - row["last_attempt_at"] < wait:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="it was refreshed a moment ago; try again shortly")
        try:
            await syncer.sync(calendar_id)
        except Busy:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="it is being refreshed already") from None
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    @app.post(
        "/connections/{connection_id}/calendars",
        response_model=CalendarOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Connections"],
        summary="Synchronize a calendar of an account",
        description="Adds it as a calendar, two-way or read-only, and reads it once before answering.",
    )
    async def add_remote_calendar(
        connection_id: Annotated[UUID, Path(description="Connection id.")],
        body: connections.RemoteCalendarIn,
        pool: Pool,
        syncer: Sync,
        principal: Writer,
    ):
        user_id = connections.owner(principal)
        connection = await pool.fetchrow(
            "SELECT * FROM connections WHERE id = $1 AND user_id = $2", connection_id, user_id
        )
        if connection is None:
            raise not_found("connection")
        await check_may_create(pool, principal, connection["provider"])
        client = providers.client(pool, settings, connection, transport=syncer.transport, dav=syncer.dav)
        remote = next((c for c in await client.calendars() if c.remote_id == body.remote_id), None)
        if remote is None:
            raise not_found("calendar of the account")
        mode = body.sync_mode or ("two_way" if remote.writable else "read_only")
        if mode == "two_way" and not remote.writable:
            raise invalid("the account cannot write this calendar at the provider")
        color = body.color or (remote.color.lower() if remote.color and re.fullmatch(r"#[0-9a-fA-F]{6}", remote.color) else None)
        try:
            calendar_id = await pool.fetchval(
                "INSERT INTO calendars (name, color, kind, created_by, created_by_user_id, connection_id, remote_id, "
                "sync_mode, remote_writable, refresh_minutes, next_sync_at) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 15, now()) RETURNING id",
                body.name or remote.name.strip()[:MAX_NAME_CHARS] or "Calendar",
                color or IMPORT_COLOR,
                connection["provider"],
                principal.name,
                user_id,
                connection_id,
                remote.remote_id,
                mode,
                remote.writable,
            )
        except asyncpg.UniqueViolationError:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="that calendar is synchronized already") from None
        try:
            await syncer.sync(calendar_id)
        except Busy:
            pass
        return calendar_out(await find_calendar(pool, principal, calendar_id), principal)

    connections.register(app, settings)

    # ---------------------------------------------------------------- range query

    @app.get(
        "/items",
        response_model=ItemList,
        tags=["Items"],
        summary="List what falls in a range",
        description=(
            "Events of the caller's own, imported and connected calendars (series expanded), plus the planner task due dates and "
            "project and stage target dates they have access to and, for administrators, scheduled hook runs; each "
            "item says its `source`. "
            "`unavailable` names sources whose module is not deployed."
        ),
    )
    async def list_items(
        pool: Pool,
        principal: Reader,
        start: Annotated[str | None, Query(max_length=40, description="First day or instant. Today when missing.")] = None,
        end: Annotated[str | None, Query(max_length=40, description="Last day (included) or instant. 30 days after `start` when missing.")] = None,
        timezone: Annotated[str, Query(max_length=100, description="IANA time zone of the days and of the times answered.")] = "UTC",
        sources: Annotated[list[Source] | None, Query(description="Only these sources; repeat the parameter.")] = None,
        calendar_id: Annotated[UUID | None, Query(description="Only the events of this calendar.")] = None,
        q: Annotated[str | None, Query(max_length=MAX_QUERY_CHARS, description="Only items containing this text.")] = None,
        mine: Annotated[bool, Query(description="Of the published dates, only the caller's own tasks, projects and stages; no scheduled runs.")] = False,
    ):
        tz = time_zone(timezone)
        first = parse_when(start, tz) if start else datetime.now(tz).date()
        first_at = first if isinstance(first, datetime) else datetime.combine(first, time(), tz).astimezone(UTC)
        if end:
            last = parse_when(end, tz)
        else:
            last = first + timedelta(days=DEFAULT_RANGE_DAYS)
        last_at = last if isinstance(last, datetime) else datetime.combine(last + timedelta(days=1), time(), tz).astimezone(UTC)
        if last_at <= first_at:
            raise invalid("`end` must be after `start`")
        if last_at - first_at > timedelta(days=MAX_RANGE_DAYS + 1):
            raise invalid(f"a range covers at most {MAX_RANGE_DAYS} days")
        window = Window(
            first_at, last_at, first_at.astimezone(tz).date(), (last_at - timedelta(microseconds=1)).astimezone(tz).date()
        )
        if calendar_id is not None:
            await find_calendar(pool, principal, calendar_id)
        else:
            await ensure_default(pool, principal)
        found = await items.collect(
            pool, principal, window, tz,
            sources=set(sources or items.SOURCES), calendar_id=calendar_id, query=q, mine=mine,
        )  # fmt: skip
        return {**found, "start": window.first_day, "end": window.last_day, "timezone": timezone}

    # ---------------------------------------------------------------- events

    @app.post(
        "/events",
        response_model=EventOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Events"],
        summary="Create an event",
        description="In a local or two-way calendar of the caller's own. Connected ones are sent shortly after.",
    )
    async def create_event(body: EventCreate, pool: Pool, principal: Writer):
        calendar_id = body.calendar_id or await ensure_default(pool, principal)
        if calendar_id is None:
            raise invalid("give the calendar_id")
        calendar = await writable_calendar(pool, principal, calendar_id)
        event = build_event(uid=f"{secrets.token_hex(16)}@cerebro", **body.model_dump(exclude={"calendar_id"}))
        synced = calendar["kind"] in providers.CONNECTED
        if synced:
            check_provider_takes(calendar["kind"], event)
        names = ", ".join(store.COLUMNS)
        marks = ", ".join(f"${n}" for n in range(4, len(store.COLUMNS) + 4))
        event_id = await pool.fetchval(
            f"INSERT INTO events (calendar_id, created_by, created_by_user_id, {names}) VALUES ($1, $2, $3, {marks}) RETURNING id",
            calendar_id,
            principal.name,
            principal.user_id,
            *store.values(event),
        )
        if synced:
            await pool.execute("UPDATE events SET dirty = true, local_changed_at = now() WHERE id = $1", event_id)
            await push_soon(pool, calendar_id)
        return event_out(await find_event(pool, principal, event_id), principal)

    @app.get(
        "/events/{event_id}",
        response_model=EventOut,
        tags=["Events"],
        summary="Read an event",
        description="One event or series of any calendar.",
    )
    async def get_event(event_id: EventId, pool: Pool, principal: Reader):
        return event_out(await find_event(pool, principal, event_id), principal)

    @app.patch(
        "/events/{event_id}",
        response_model=EventOut,
        tags=["Events"],
        summary="Change an event",
        description=(
            "A series changes as a whole. Events of imported and read-only calendars, and those with a "
            "`read_only_reason`, cannot change. An event already at a provider cannot move to another calendar."
        ),
    )
    async def update_event(event_id: EventId, body: EventUpdate, pool: Pool, principal: Writer):
        row = await find_event(pool, principal, event_id)
        calendar = await writable_calendar(pool, principal, row["calendar_id"])
        check_event_writable(row)
        given = body.model_dump(exclude_unset=True)
        target = given.pop("calendar_id", None) or row["calendar_id"]
        if target != row["calendar_id"]:
            calendar = await writable_calendar(pool, principal, target)
            if row["remote_id"] is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    detail="an event at a provider cannot move to another calendar: create it there and delete this one",
                )

        old = store.from_row(row)
        current: dict[str, Any] = {
            key: getattr(old, key)
            for key in ("title", "timezone", "rrule", "description", "location", "reminder_minutes", "color", "all_day")
        }
        if old.all_day:
            current["start"], current["end"] = old.start_date.isoformat(), old.end_date.isoformat()
        else:
            current["start"], current["end"] = old.start_at.isoformat(), old.end_at.isoformat()
        for key in ("title", "timezone", "reminder_minutes", "all_day", "start"):
            if given.get(key) is None:
                given.pop(key, None)
        if "start" in given and not given.get("end"):
            # keep the duration
            tz = time_zone(given.get("timezone", old.timezone))
            first = parse_when(given["start"], tz)
            if isinstance(first, datetime) == (not old.all_day):
                length = (old.end_date - old.start_date) if old.all_day else (old.end_at - old.start_at)
                current["end"] = (first + length).isoformat()
            else:
                current["end"] = None
            given.pop("end", None)
        elif "end" in given and not given["end"]:
            given.pop("end")
        event = build_event(uid=old.uid, **{**current, **given})
        moved = (event.start_at, event.start_date, event.rrule, event.all_day) != (
            old.start_at, old.start_date, old.rrule, old.all_day
        )  # fmt: skip
        event.exdates = [] if moved else old.exdates
        synced = calendar["kind"] in providers.CONNECTED
        if synced:
            check_provider_takes(calendar["kind"], event)
        base = row["remote_base"]
        base = json.loads(base) if isinstance(base, str) else base
        # The colour is cerebro's own: changing only it sends nothing.
        pending = synced and bool(changed(base, event))
        names = ", ".join(f"{name} = ${n}" for n, name in enumerate(store.COLUMNS, start=3))
        async with pool.acquire() as conn, conn.transaction():
            updated = await conn.fetchval(
                f"UPDATE events SET calendar_id = $2, {names}, updated_at = now() WHERE id = $1 RETURNING id",
                event_id,
                target,
                *store.values(event),
            )
            if updated is None:
                raise not_found("event")
            if pending:
                await conn.execute("UPDATE events SET dirty = true, local_changed_at = now() WHERE id = $1", event_id)
                await push_soon(conn, target)
            elif not synced:
                await conn.execute("UPDATE events SET dirty = false, remote_ref = NULL WHERE id = $1", event_id)
        return event_out(await find_event(pool, principal, event_id), principal)

    @app.delete(
        "/events/{event_id}",
        response_model=DeleteOut,
        tags=["Events"],
        summary="Delete an event",
        description=(
            "A series is deleted as a whole. In a two-way calendar it is deleted at the provider too. Read-only "
            "events cannot be deleted."
        ),
    )
    async def delete_event(event_id: EventId, pool: Pool, principal: Writer):
        row = await find_event(pool, principal, event_id)
        calendar = await writable_calendar(pool, principal, row["calendar_id"])
        check_event_writable(row)
        async with pool.acquire() as conn, conn.transaction():
            held = await conn.fetchrow("SELECT * FROM events WHERE id = $1 FOR UPDATE", event_id)
            if held is None:
                raise not_found("event")
            await conn.execute("DELETE FROM events WHERE id = $1", event_id)
            if calendar["kind"] in providers.CONNECTED:
                await conn.execute(
                    "DELETE FROM events WHERE calendar_id = $1 AND uid = $2 AND recurrence_id <> ''",
                    held["calendar_id"],
                    held["uid"],
                )
                if held["remote_id"] is not None:
                    # The only place a deletion bound for a provider is written.
                    await conn.execute(
                        "INSERT INTO deletions (calendar_id, remote_id, etag) VALUES ($1, $2, $3) "
                        "ON CONFLICT (calendar_id, remote_id) DO UPDATE SET etag = excluded.etag, deleted_at = now()",
                        held["calendar_id"],
                        held["remote_id"],
                        held["remote_etag"],
                    )
                    await push_soon(conn, held["calendar_id"])
        return {"id": event_id, "status": "deleted"}

    # ---------------------------------------------------------------- feed

    @app.get(
        "/feed",
        response_model=FeedOut,
        tags=["Feed"],
        summary="Read your feed link",
        description="The subscription link of the caller and what it includes. Needs the `write` scope and a token that is not limited: the link is a credential.",
    )
    async def get_feed(pool: Pool, principal: Writer):
        row = await pool.fetchrow("SELECT * FROM feeds WHERE user_id = $1", feed_user(principal))
        return feed_out(row, settings)

    @app.put(
        "/feed",
        response_model=FeedOut,
        tags=["Feed"],
        summary="Turn your feed on or change what it includes",
        description="Creates the link the first time; afterwards the link stays and only the choices change.",
    )
    async def put_feed(body: FeedUpdate, pool: Pool, principal: Writer):
        user_id = feed_user(principal)
        chosen = None if body.sources is None else [s for s in items.SOURCES if s in body.sources]
        if chosen is not None and "hook" in chosen and not principal.is_admin:
            raise invalid("only administrators can include scheduled hooks")
        row = await pool.fetchrow("SELECT * FROM feeds WHERE user_id = $1", user_id)
        if row is None:
            hashed, encrypted = new_token(settings)
            default = [s for s in items.SOURCES if s != "hook"]
            await pool.execute(
                "INSERT INTO feeds (user_id, token_hash, token_enc, sources) VALUES ($1, $2, $3, $4) "
                "ON CONFLICT (user_id) DO NOTHING",
                user_id,
                hashed,
                encrypted,
                default if chosen is None else chosen,
            )
        else:
            await pool.execute(
                "UPDATE feeds SET sources = coalesce($2, sources) WHERE user_id = $1", user_id, chosen
            )
        return feed_out(await pool.fetchrow("SELECT * FROM feeds WHERE user_id = $1", user_id), settings)

    @app.post(
        "/feed/rotate",
        response_model=FeedOut,
        tags=["Feed"],
        summary="Replace your feed link",
        description="A new link; the old one stops working at once.",
    )
    async def rotate_feed(pool: Pool, principal: Writer):
        user_id = feed_user(principal)
        hashed, encrypted = new_token(settings)
        row = await pool.fetchrow(
            "UPDATE feeds SET token_hash = $2, token_enc = $3, rotated_at = now() WHERE user_id = $1 RETURNING *",
            user_id,
            hashed,
            encrypted,
        )
        if row is None:
            raise not_found("feed")
        return feed_out(row, settings)

    @app.delete(
        "/feed",
        response_model=StatusOut,
        tags=["Feed"],
        summary="Turn your feed off",
        description="The link stops working.",
    )
    async def delete_feed(pool: Pool, principal: Writer):
        await pool.execute("DELETE FROM feeds WHERE user_id = $1", feed_user(principal))
        return {"status": "deleted"}

    @app.get(
        "/feed/{token}.ics",
        tags=["Feed"],
        summary="Download a feed",
        description=(
            "The .ics a calendar app subscribes to. The secret in the address is the only credential: no token. "
            "Answers 404 once the link is replaced or turned off, or its owner is revoked."
        ),
        response_class=Response,
        responses={200: {"content": {"text/calendar": {}}}},
    )
    async def read_feed(token: Annotated[str, Path(description="The secret of the feed link.")], pool: Pool):
        gone = not_found("feed")
        if not FEED_TOKEN.match(token):
            raise gone
        hashed = token_hash(token)
        row = await pool.fetchrow("SELECT * FROM feeds WHERE token_hash = $1", hashed)
        if row is None or not secrets.compare_digest(row["token_hash"], hashed):
            raise gone
        viewer = await load_viewer(pool, row["user_id"])
        if viewer is None:
            raise gone
        content = await feed.build(pool, viewer, set(row["sources"]))
        return Response(
            content,
            media_type="text/calendar; charset=utf-8",
            headers={"Cache-Control": "private, no-store", "Content-Disposition": 'inline; filename="cerebro.ics"'},
        )

    return app


app = create_app()
