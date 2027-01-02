"""What every provider client answers, and what it may raise. No message raised here carries a
token, a password or an address with a secret in it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from cerebro_calendar import recurrence
from cerebro_calendar.events import Event, utc_key

# Why an event of a synced calendar cannot be changed in cerebro.
REASONS = {
    "recurrence": "its repetition rule cannot be represented here",
    "exceptions": "the series has occurrences that were changed on their own",
    "guests": "it has guests: change it at the provider, which tells them",
    "not_organizer": "someone else organises it",
    "online_meeting": "it is an online meeting",
    "special": "the provider does not let it be changed",
    "too_long": "its text is longer than cerebro keeps",
}

TIME_FIELDS = frozenset({"all_day", "start_at", "end_at", "start_date", "end_date", "timezone"})


class ProviderError(Exception):
    """A failure in words that are safe to store and show."""


class AuthError(ProviderError):
    """The credential no longer works: the person has to connect again."""


class ConflictError(ProviderError):
    """It changed at the provider since it was last read."""


class GoneError(ProviderError):
    """It is not at the provider any more."""


class ExpiredTokenError(ProviderError):
    """The incremental position is no longer valid: everything has to be listed again."""


@dataclass(frozen=True)
class RemoteCalendar:
    remote_id: str
    name: str
    color: str | None
    writable: bool


@dataclass
class RemoteEvent:
    event: Event
    read_only: str | None = None


@dataclass
class RemoteItem:
    """One resource at the provider: an event or series, with the occurrences kept with it."""

    remote_id: str
    events: list[RemoteEvent]  # the first one is the event itself
    etag: str | None = None
    updated: datetime | None = None  # when it last changed at the provider
    raw: str | None = None
    ref: str | None = None  # the identifier cerebro sent when creating it
    series_remote_id: str | None = None  # a single occurrence that is a resource of its own


@dataclass
class Pull:
    items: list[RemoteItem] = field(default_factory=list)
    removed: dict[str, datetime | None] = field(default_factory=dict)  # deleted at the provider, and when
    seen: set[str] = field(default_factory=set)  # every resource listed, readable or not
    complete: bool = False  # `seen` is the whole calendar: what is not in it is gone
    token: str | None = None
    skipped: int = 0


@dataclass(frozen=True)
class Written:
    remote_id: str
    etag: str | None
    uid: str | None = None
    raw: str | None = None


def snapshot(event: Event) -> dict[str, Any]:
    """The fields that travel between cerebro and a provider, as JSON."""
    return {
        "title": event.title,
        "description": event.description,
        "location": event.location,
        "all_day": event.all_day,
        "start_at": utc_key(event.start_at) if event.start_at else None,
        "end_at": utc_key(event.end_at) if event.end_at else None,
        "start_date": event.start_date.isoformat() if event.start_date else None,
        "end_date": event.end_date.isoformat() if event.end_date else None,
        "timezone": None if event.all_day else event.timezone,
        "rrule": event.rrule,
        "exdates": sorted(event.exdates),
        "reminder_minutes": sorted(event.reminder_minutes),
        "cancelled": event.cancelled,
    }


def _rule(text: str | None):
    try:
        return recurrence.parse(text) if text else None
    except recurrence.RuleError:
        return text


def changed(base: dict[str, Any] | None, event: Event) -> set[str]:
    """The fields of `event` that differ from `base`; all of them without one."""
    now = snapshot(event)
    if base is None:
        return set(now)
    return {
        key
        for key, value in now.items()
        if (_rule(value) != _rule(base.get(key)) if key == "rrule" else value != base.get(key))
    }


def parse_instant(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
