"""iCalendar (RFC 5545): reading an imported file and writing the feed."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from icalendar import Alarm, Calendar, vRecur
from icalendar import Event as VEvent
from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON

from cerebro_calendar import recurrence
from cerebro_calendar.events import (
    MAX_DESCRIPTION_CHARS,
    MAX_DURATION_DAYS,
    MAX_LOCATION_CHARS,
    MAX_REMINDER_MINUTES,
    MAX_REMINDERS,
    MAX_TITLE_CHARS,
    Event,
    ZoneError,
    utc_key,
    zone,
)

PRODID = "-//cerebro//cerebro-calendar//EN"
MAX_UID_CHARS = 500
MAX_EXDATES = 1000
MIN_YEAR = 1900
MAX_YEAR = 2200


class IcsError(ValueError):
    """A file that cannot be imported; safe to store and show."""


@dataclass
class Parsed:
    events: list[Event]
    skipped: int = 0  # events that could not be read
    simplified: int = 0  # series kept as their first event only


def _text(component, name: str, limit: int) -> str | None:
    value = component.get(name)
    if value is None:
        return None
    if isinstance(value, list):
        value = value[0]
    text = str(value).replace("\x00", "").strip()
    return text[:limit] or None


def _zone_name(prop, default: str) -> str | None:
    """The IANA zone of a date-time property; None when it only has an offset of its own."""
    tzid = str(prop.params.get("TZID", "")).strip().strip('"')
    if tzid:
        for candidate in (tzid, WINDOWS_TO_OLSON.get(tzid)):
            if candidate:
                try:
                    zone(candidate)
                    return candidate
                except ZoneError:
                    pass
        return None
    if prop.dt.tzinfo is None:
        return default  # floating time
    return "UTC"


def _instant(value: datetime, name: str | None) -> datetime:
    """An aware UTC instant of a parsed date-time read in zone `name`."""
    if name is not None and (value.tzinfo is None or name != "UTC"):
        value = value.replace(tzinfo=zone(name))
    elif value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _check_year(value: date) -> None:
    if not MIN_YEAR <= value.year <= MAX_YEAR:
        raise ValueError("year out of range")


def _key(prop, all_day: bool, default: str) -> str:
    """The occurrence key of an EXDATE or RECURRENCE-ID value."""
    value = prop.dt
    if all_day:
        return (value.date() if isinstance(value, datetime) else value).isoformat()
    if not isinstance(value, datetime):
        raise ValueError("a date where a time was expected")
    return utc_key(_instant(value, _zone_name(prop, default)))


def _reminders(component) -> list[int]:
    found: set[int] = set()
    for alarm in component.walk("VALARM"):
        trigger = alarm.get("TRIGGER")
        delta = getattr(trigger, "dt", None)
        if isinstance(delta, timedelta) and str(trigger.params.get("RELATED", "START")).upper() == "START":
            minutes = int(-delta.total_seconds() // 60)
            if 0 <= minutes <= MAX_REMINDER_MINUTES:
                found.add(minutes)
    return sorted(found)[:MAX_REMINDERS]


def _event(component, default_zone: str) -> tuple[Event, bool]:
    """The event of a VEVENT, and whether its recurrence had to be dropped."""
    start = component["DTSTART"]
    all_day = not isinstance(start.dt, datetime)
    _check_year(start.dt)
    end = component.get("DTEND")
    duration = component.get("DURATION")
    uid = _text(component, "UID", 10_000) or ""
    if not uid or len(uid) > MAX_UID_CHARS:
        uid = hashlib.sha256((uid or component.to_ical().decode("utf-8", "replace")).encode()).hexdigest()
    event = Event(
        uid=uid,
        title=_text(component, "SUMMARY", MAX_TITLE_CHARS) or "(no title)",
        all_day=all_day,
        description=_text(component, "DESCRIPTION", MAX_DESCRIPTION_CHARS),
        location=_text(component, "LOCATION", MAX_LOCATION_CHARS),
        reminder_minutes=_reminders(component),
        cancelled=str(component.get("STATUS", "")).upper() == "CANCELLED",
    )
    name = default_zone
    if all_day:
        event.start_date = start.dt
        if end is not None:
            last = end.dt - timedelta(days=1)  # DTEND is the day after
        elif duration is not None:
            last = start.dt + duration.dt - timedelta(days=1)
        else:
            last = start.dt
        if isinstance(last, datetime):
            raise ValueError("mixed date and time")
        event.end_date = min(max(last, start.dt), start.dt + timedelta(days=MAX_DURATION_DAYS))
    else:
        name = _zone_name(start, default_zone)
        event.start_at = _instant(start.dt, name)
        event.timezone = name or "UTC"
        if end is not None:
            finish = _instant(end.dt, _zone_name(end, default_zone))
        elif duration is not None:
            finish = event.start_at + duration.dt
        else:
            finish = event.start_at
        event.end_at = min(max(finish, event.start_at), event.start_at + timedelta(days=MAX_DURATION_DAYS))

    replaced = component.get("RECURRENCE-ID")
    if replaced is not None:
        event.recurrence_id = _key(replaced, all_day, default_zone)
        return event, False

    rule = component.get("RRULE")
    dropped = component.get("RDATE") is not None
    if rule is not None:
        try:
            text = rule.to_ical().decode("ascii")  # a list of two rules has no to_ical
            recurrence.parse(text)
            event.rrule = text
        except (recurrence.RuleError, AttributeError, UnicodeError):
            return event, True
        found = component.get("EXDATE", [])
        for group in found if isinstance(found, list) else [found]:
            for item in group.dts:
                item.params = group.params  # TZID is on the line, not on each value
                if len(event.exdates) >= MAX_EXDATES:
                    break
                value = item.dt
                if all_day:
                    event.exdates.append((value.date() if isinstance(value, datetime) else value).isoformat())
                elif isinstance(value, datetime):
                    event.exdates.append(utc_key(_instant(value, _zone_name(item, default_zone))))
    return event, dropped


def parse(content: bytes, max_events: int) -> Parsed:
    try:
        root = Calendar.from_ical(content)
        if getattr(root, "name", None) != "VCALENDAR":
            raise ValueError("not a calendar")
        components = root.walk("VEVENT")
        default = str(root.get("X-WR-TIMEZONE", "UTC"))
        zone(default)
    except ZoneError:
        default = "UTC"
    except Exception:  # noqa: BLE001 - untrusted input: any failure means "not a calendar"
        raise IcsError("the file is not a valid iCalendar (.ics) calendar") from None
    if len(components) > max_events:
        raise IcsError(f"the calendar has more than {max_events} events")

    result = Parsed([])
    found: dict[tuple[str, str], Event] = {}
    for component in components:
        try:
            event, dropped = _event(component, default)
        except Exception:  # noqa: BLE001 - one broken event does not stop the rest
            result.skipped += 1
            continue
        result.simplified += dropped
        found[(event.uid, event.recurrence_id)] = event
    result.events = list(found.values())
    return result


# --------------------------------------------------------------------------- the feed


def _moment(value: datetime, timezone: str) -> datetime:
    return value.astimezone(UTC if timezone == "UTC" else zone(timezone))


def _occurrence(key: str, timezone: str) -> date | datetime:
    if len(key) == 10:
        return date.fromisoformat(key)
    return _moment(datetime.strptime(key, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC), timezone)


def vevent(
    event: Event,
    *,
    uid: str,
    stamp: datetime,
    exdates: list[str] | None = None,
    series_zone: str | None = None,
    category: str | None = None,
) -> VEvent:
    item = VEvent()
    item.add("uid", uid)
    item.add("dtstamp", stamp.astimezone(UTC))
    item.add("summary", event.title)
    if event.all_day:
        item.add("dtstart", event.start_date)
        item.add("dtend", event.end_date + timedelta(days=1))
    else:
        item.add("dtstart", _moment(event.start_at, event.timezone))
        item.add("dtend", _moment(event.end_at, event.timezone))
    if event.recurrence_id:
        item.add("recurrence-id", _occurrence(event.recurrence_id, series_zone or event.timezone))
    elif event.rrule:
        item.add("rrule", vRecur.from_ical(event.rrule))
        for key in sorted(set(event.exdates) | set(exdates or [])):
            item.add("exdate", [_occurrence(key, event.timezone)])
    if event.description:
        item.add("description", event.description)
    if event.location:
        item.add("location", event.location)
    if category:
        item.add("categories", [category])
    for minutes in event.reminder_minutes:
        alarm = Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", event.title)
        alarm.add("trigger", timedelta(minutes=-minutes))
        item.add_component(alarm)
    return item


def date_entry(uid: str, title: str, day: date, stamp: datetime, category: str) -> VEvent:
    """An all-day entry for a date of another module."""
    item = VEvent()
    item.add("uid", uid)
    item.add("dtstamp", stamp)
    item.add("summary", re.sub(r"[\x00-\x08\x0b-\x1f]", " ", title))
    item.add("dtstart", day)
    item.add("dtend", day + timedelta(days=1))
    item.add("transp", "TRANSPARENT")
    item.add("categories", [category])
    return item


def block_entry(uid: str, title: str, start: datetime, end: datetime, stamp: datetime, category: str) -> VEvent:
    """A timed date of another module: a task with a due time."""
    item = VEvent()
    item.add("uid", uid)
    item.add("dtstamp", stamp)
    item.add("summary", re.sub(r"[\x00-\x08\x0b-\x1f]", " ", title))
    item.add("dtstart", start.astimezone(UTC))
    item.add("dtend", end.astimezone(UTC))
    item.add("transp", "TRANSPARENT")
    item.add("categories", [category])
    return item


def time_entry(uid: str, title: str, moment: datetime, stamp: datetime, category: str) -> VEvent:
    item = VEvent()
    item.add("uid", uid)
    item.add("dtstamp", stamp)
    item.add("summary", title)
    item.add("dtstart", moment.astimezone(UTC))
    item.add("dtend", moment.astimezone(UTC))
    item.add("transp", "TRANSPARENT")
    item.add("categories", [category])
    return item


def write(entries: list[VEvent], name: str) -> bytes:
    root = Calendar()
    root.add("prodid", PRODID)
    root.add("version", "2.0")
    root.add("x-wr-calname", name)
    for entry in entries:
        root.add_component(entry)
    add_zones = getattr(root, "add_missing_timezones", None)
    if add_zones is not None:
        add_zones()
    return root.to_ical()
