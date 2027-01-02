"""One event, whatever its source: how it is kept and which instances of it fall in a range.

A timed event keeps its instants and the IANA zone it was written in; an all-day one keeps plain
dates, `end_date` included. `recurrence_id` names the instance of a series that a row replaces
(imports only). Occurrence keys are `YYYY-MM-DD` for all-day events and UTC `...Z` for timed ones.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cerebro_calendar import recurrence

MAX_TITLE_CHARS = 500
MAX_DESCRIPTION_CHARS = 20_000
MAX_LOCATION_CHARS = 1000
MAX_REMINDERS = 5
MAX_REMINDER_MINUTES = 40320  # four weeks
MAX_DURATION_DAYS = 366


class ZoneError(ValueError):
    pass


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ZoneError(f"unknown time zone '{name[:100]}' (use an IANA name such as Europe/Madrid)") from exc


def utc_key(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Event:
    """The stored shape of an event: what the API writes and what a provider reads."""

    uid: str
    title: str
    all_day: bool
    timezone: str = "UTC"
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    rrule: str | None = None
    exdates: list[str] = field(default_factory=list)
    recurrence_id: str = ""
    description: str | None = None
    location: str | None = None
    reminder_minutes: list[int] = field(default_factory=list)
    color: str | None = None
    cancelled: bool = False

    def span(self) -> tuple[datetime, datetime | None]:
        """Bounds used to find the rows of a range in SQL: generous by a day on each side, and no
        upper one for a series."""
        if self.all_day:
            first = datetime.combine(self.start_date, time(), UTC)
            last = datetime.combine(self.end_date, time(), UTC) + timedelta(days=1)
        else:
            first, last = self.start_at, self.end_at
        margin = timedelta(days=2)
        return first - margin, None if self.rrule else last + margin


@dataclass(frozen=True)
class Window:
    """The range asked for: instants `[start, end)` and the dates it covers for all-day items."""

    start: datetime
    end: datetime
    first_day: date
    last_day: date


def instances(event: Event, window: Window, skip: frozenset[str] = frozenset()) -> Iterator[tuple]:
    """`(key, start, end)` of every instance that overlaps the window: dates for an all-day event
    (end included), aware instants otherwise. `skip` holds the keys replaced by other rows."""
    excluded = skip | set(event.exdates)
    rule = recurrence.parse(event.rrule) if event.rrule else None
    if event.all_day:
        days = (event.end_date - event.start_date).days
        first = event.start_date
        if rule is None:
            starts = [first]
        else:
            starts = (
                m.date()
                for m in recurrence.occurrences(
                    rule,
                    datetime.combine(first, time()),
                    datetime.combine(window.first_day - timedelta(days=days), time()),
                    datetime.combine(window.last_day, time()),
                    ZoneInfo("UTC"),
                )
            )
        for start in starts:
            end = start + timedelta(days=days)
            if start <= window.last_day and end >= window.first_day and start.isoformat() not in excluded:
                yield start.isoformat(), start, end
        return

    tz = zone(event.timezone)
    duration = event.end_at - event.start_at
    if rule is None:
        starts = [event.start_at]
    else:
        local = event.start_at.astimezone(tz).replace(tzinfo=None)
        margin = duration + timedelta(days=2)
        starts = (
            m.replace(tzinfo=tz).astimezone(UTC)
            for m in recurrence.occurrences(
                rule,
                local,
                window.start.astimezone(tz).replace(tzinfo=None) - margin,
                window.end.astimezone(tz).replace(tzinfo=None) + timedelta(days=2),
                tz,
            )
        )
    for start in starts:
        end = start + duration
        overlaps = start < window.end and (end > window.start or start >= window.start)
        if overlaps and utc_key(start) not in excluded:
            yield utc_key(start), start, end
