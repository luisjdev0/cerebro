"""Calendar object resources: reading the one an app sends, and writing the one it is given.

What an app sends is kept as it is, and given back byte for byte while cerebro's own fields are
unchanged. When an event changes on this side, only the changed fields are rewritten in the app's
object, so that what cerebro does not model (guests, attachments, other alarms, extensions) stays.
What cannot be shown faithfully here is refused, never stored in part."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from icalendar import Calendar

from cerebro_calendar import ics, recurrence
from cerebro_calendar.events import (
    MAX_DESCRIPTION_CHARS,
    MAX_DURATION_DAYS,
    MAX_LOCATION_CHARS,
    MAX_REMINDER_MINUTES,
    MAX_REMINDERS,
    MAX_TITLE_CHARS,
    Event,
)
from cerebro_calendar.remote.base import TIME_FIELDS, snapshot

MAX_COMPONENTS = 500
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Properties whose loss in parsing would change what the event is.
_ESSENTIAL = {"DTSTART", "DTEND", "DURATION", "RRULE", "EXDATE", "RECURRENCE-ID", "SUMMARY", "DESCRIPTION", "LOCATION", "UID"}


class Refused(ValueError):
    """An object that cerebro cannot take; the message is shown to the app."""

    def __init__(self, message: str, condition: str = "valid-calendar-object-resource") -> None:
        super().__init__(message)
        self.condition = condition


@dataclass
class Received:
    uid: str
    events: list[Event]  # the series or single event first, then changed occurrences
    guests: bool


def _values(component, name: str) -> list:
    found = component.get(name)
    return [] if found is None else found if isinstance(found, list) else [found]


def _check_time(prop, value, recurring: bool) -> None:
    if not isinstance(value, datetime):
        return
    tzid = str(prop.params.get("TZID", "")).strip().strip('"')
    known = ics._zone_name(prop, "UTC") is not None if tzid else False
    if value.tzinfo is None and not known:
        if tzid:
            raise Refused(f"unknown time zone '{tzid[:100]}'")
        raise Refused("times need a time zone: floating times are not supported")
    if tzid and not known and recurring:
        raise Refused(f"a repeating event needs an IANA time zone, not '{tzid[:100]}'")


def _check(component, recurring: bool) -> None:
    for name, _ in getattr(component, "errors", []) or []:
        if str(name).upper() in _ESSENTIAL:
            raise Refused(f"{name} could not be read")
    if component.get("DTSTART") is None:
        raise Refused("DTSTART is missing")
    start = component["DTSTART"]
    all_day = not isinstance(start.dt, datetime)
    end = component.get("DTEND")
    if end is not None and isinstance(end.dt, datetime) == all_day:
        raise Refused("DTSTART and DTEND must both be dates or both be times")
    for name in ("DTSTART", "DTEND", "RECURRENCE-ID"):
        prop = component.get(name)
        if prop is not None:
            if not ics.MIN_YEAR <= prop.dt.year <= ics.MAX_YEAR:
                raise Refused("the year is out of range")
            _check_time(prop, prop.dt, recurring)
    duration = component.get("DURATION")
    if end is not None:
        _check_time(end, end.dt, recurring)
        first, last = start.dt, end.dt
        if not all_day:
            first = ics._instant(first, ics._zone_name(start, "UTC"))
            last = ics._instant(last, ics._zone_name(end, "UTC"))
        length = last - first
    elif duration is not None:
        length = duration.dt
    else:
        length = timedelta(0)
    if length < timedelta(0):
        raise Refused("the event ends before it starts")
    if length > timedelta(days=MAX_DURATION_DAYS + (1 if all_day else 0)):
        raise Refused(f"an event lasts at most {MAX_DURATION_DAYS} days")
    for name, limit in (("SUMMARY", MAX_TITLE_CHARS), ("DESCRIPTION", MAX_DESCRIPTION_CHARS), ("LOCATION", MAX_LOCATION_CHARS)):
        values = _values(component, name)
        if len(values) > 1:
            raise Refused(f"{name} appears more than once")
        if values and len(str(values[0]).strip()) > limit:
            raise Refused(f"{name} is longer than {limit} characters")
    if component.get("RDATE") is not None or component.get("EXRULE") is not None:
        raise Refused("RDATE and EXRULE are not supported")
    rules = _values(component, "RRULE")
    if rules:
        if len(rules) > 1 or component.get("RECURRENCE-ID") is not None:
            raise Refused("this repetition is not supported")
        try:
            recurrence.parse(rules[0].to_ical().decode("ascii"))
        except recurrence.RuleError as exc:
            raise Refused(str(exc)) from None
    excluded = 0
    for group in _values(component, "EXDATE"):
        for item in group.dts:
            excluded += 1
            if isinstance(item.dt, datetime) == all_day:
                raise Refused("EXDATE must have the form of DTSTART")
            item.params = group.params
            _check_time(item, item.dt, recurring)
    if excluded > ics.MAX_EXDATES:
        raise Refused("too many excluded occurrences")
    replaced = component.get("RECURRENCE-ID")
    if replaced is not None:
        if "RANGE" in replaced.params:
            raise Refused("changing this and all future occurrences is not supported")
        if isinstance(replaced.dt, datetime) == all_day:
            raise Refused("an occurrence cannot change between all-day and timed")


def parse(text: str) -> Received:
    if _CONTROL.search(text):
        raise Refused("control characters are not allowed", "valid-calendar-data")
    try:
        root = Calendar.from_ical(text)
        if root.name != "VCALENDAR":
            raise ValueError
    except Exception:  # noqa: BLE001 - untrusted input
        raise Refused("not a valid iCalendar object", "valid-calendar-data") from None
    if root.get("METHOD") is not None:
        raise Refused("METHOD is not allowed")
    if any(c.name in ("VTODO", "VJOURNAL", "VFREEBUSY") for c in root.subcomponents):
        raise Refused("only events are supported", "supported-calendar-component")
    components = [c for c in root.subcomponents if c.name == "VEVENT"]
    if not components or len(components) > MAX_COMPONENTS:
        raise Refused("one event, or one series with its changed occurrences")
    try:
        uids = {str(c.get("UID", "")) for c in components}
        uid = uids.pop()
        if uids or not uid or len(uid) > ics.MAX_UID_CHARS:
            raise Refused("every component needs the same UID, of at most 500 characters")
        recurring = any(c.get("RRULE") is not None for c in components)
        events: dict[str, Event] = {}
        guests = False
        for component in components:
            _check(component, recurring)
            event, dropped = ics._event(component, "UTC")
            if dropped:
                raise Refused("this repetition is not supported")
            if event.recurrence_id in events:
                raise Refused("two components for the same occurrence")
            if event.rrule:
                event.rrule = _rule(event)
            event.exdates = sorted(set(event.exdates))
            events[event.recurrence_id] = event
            guests = guests or component.get("ATTENDEE") is not None
    except Refused:
        raise
    except Exception:  # noqa: BLE001 - untrusted input: whatever cannot be read is refused
        raise Refused("the event could not be read", "valid-calendar-data") from None
    return Received(uid, [events[key] for key in sorted(events)], guests)


def _rule(event: Event) -> str:
    """The rule in the form the API stores: `UNTIL` as RFC 5545 asks of this kind of event."""
    text = event.rrule.strip().upper().strip(";")
    rule = recurrence.parse(text)
    if rule.until:
        tz = ics.zone("UTC" if event.all_day else event.timezone)
        last = recurrence.parse_until(rule.until, tz)
        value = last.strftime("%Y%m%d") if event.all_day else last.replace(tzinfo=tz).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        text = re.sub(r"UNTIL=[^;]+", f"UNTIL={value}", text)
    return text


# --------------------------------------------------------------------------- writing


def snapshots(events: list[Event]) -> dict[str, dict[str, Any]]:
    return {event.recurrence_id: snapshot(event) for event in events}


def _fresh(event: Event, uid: str, stamp: datetime, master: Event | None, cancelled: list[str]):
    component = ics.vevent(
        event, uid=uid, stamp=stamp,
        exdates=cancelled if not event.recurrence_id else None,
        series_zone=master.timezone if master else None,
    )  # fmt: skip
    if event.cancelled:
        component.add("status", "CANCELLED")
    return component


def _rid(component) -> str:
    replaced = component.get("RECURRENCE-ID")
    if replaced is None:
        return ""
    all_day = not isinstance(component["DTSTART"].dt, datetime)
    return ics._key(replaced, all_day, "UTC")


def _minutes(alarm) -> int | None:
    """The reminder an alarm stands for; None when cerebro does not model it."""
    trigger = alarm.get("TRIGGER")
    delta = getattr(trigger, "dt", None)
    if not isinstance(delta, timedelta) or str(trigger.params.get("RELATED", "START")).upper() != "START":
        return None
    minutes = int(-delta.total_seconds() // 60)
    return minutes if 0 <= minutes <= MAX_REMINDER_MINUTES else None


def _alarms(component, fresh, wanted: list[int], before: list[int]) -> None:
    """Adds and removes only the reminders that changed; other alarms stay."""
    removed = set(before) - set(wanted)
    component.subcomponents = [
        c for c in component.subcomponents if not (c.name == "VALARM" and _minutes(c) in removed)
    ]
    held = {_minutes(c) for c in component.subcomponents if c.name == "VALARM"}
    for alarm in fresh.subcomponents:
        if _minutes(alarm) not in held and len(held - {None}) < MAX_REMINDERS:
            component.add_component(alarm)
            held.add(_minutes(alarm))


def _apply(component, fresh, now: dict[str, Any], before: dict[str, Any], stamp: datetime) -> None:
    fields = {key for key, value in now.items() if before.get(key) != value}
    if not fields:
        return

    def replace(*names: str) -> None:
        for name in names:
            component.pop(name, None)
            value = fresh.get(name)
            if value is not None:
                for item in value if isinstance(value, list) else [value]:
                    component.add(name, item, encode=False)

    if "title" in fields:
        replace("SUMMARY")
    if "description" in fields:
        component.pop("X-ALT-DESC", None)
        replace("DESCRIPTION")
    if "location" in fields:
        component.pop("X-APPLE-STRUCTURED-LOCATION", None)
        replace("LOCATION")
    if fields & TIME_FIELDS:
        component.pop("DURATION", None)
        replace("DTSTART", "DTEND")
    if fields & ({"rrule", "exdates"} | TIME_FIELDS):
        replace("RRULE", "EXDATE")
    if "cancelled" in fields:
        replace("STATUS")
    if "reminder_minutes" in fields:
        _alarms(component, fresh, now["reminder_minutes"], before.get("reminder_minutes", []))
    sequence = int(component.get("SEQUENCE", 0))
    for name, value in (("SEQUENCE", sequence + 1), ("LAST-MODIFIED", stamp), ("DTSTAMP", stamp)):
        component.pop(name, None)
        component.add(name, value)


def _finish(root: Calendar) -> str:
    add_zones = getattr(root, "add_missing_timezones", None)
    if add_zones is not None:
        add_zones()
    return _CONTROL.sub(" ", root.to_ical().decode("utf-8"))


def render(events: list[Event], uid: str, stamp: datetime, raw: str | None, base: dict | None) -> str:
    """The object of one resource. `events` are its rows (the series first), `raw` what an app or a
    CalDAV provider gave, and `base` the rows as they were then."""
    now = snapshots(events)
    stamp = stamp.astimezone(UTC).replace(microsecond=0)
    if raw is not None and base == now:
        return raw
    master = next((e for e in events if not e.recurrence_id), None)
    cancelled = [e.recurrence_id for e in events if e.recurrence_id and e.cancelled]
    if raw is not None:
        try:
            return _merge(events, uid, stamp, raw, base, master, cancelled)
        except Exception:  # noqa: BLE001 - an object that cannot be edited is written anew
            pass
    root = Calendar()
    root.add("prodid", ics.PRODID)
    root.add("version", "2.0")
    for event in events:
        if event.recurrence_id and event.cancelled and master is not None:
            continue  # an EXDATE of the series
        root.add_component(_fresh(event, uid, stamp, master if event.recurrence_id else None, cancelled))
    return _finish(root)


def _merge(events, uid, stamp, raw, base, master, cancelled) -> str:
    root = Calendar.from_ical(raw)
    held = {_rid(c): c for c in root.subcomponents if c.name == "VEVENT"}
    if base is None:  # what the provider gave, as it was read
        base = {}
        for key, component in held.items():
            base[key] = snapshot(ics._event(component, "UTC")[0])
    now = snapshots(events)
    extra = []
    for event in events:
        key = event.recurrence_id
        fresh = _fresh(event, uid, stamp, master if key else None, cancelled)
        if key in held:
            before = base.get(key, {})
            current = dict(now[key])
            if not key and cancelled:
                current["exdates"] = sorted(set(current["exdates"]) | set(cancelled))
            _apply(held[key], fresh, current, before, stamp)
            held[key].pop("UID", None)
            held[key].add("uid", uid)
        elif not (event.cancelled and master is not None):
            extra.append(fresh)
    root.subcomponents = [c for c in root.subcomponents if c.name != "VEVENT" or _rid(c) in now] + extra
    return _finish(root)


def date_object(
    uid: str, title: str, day: date, category: str, block: tuple[datetime, datetime] | None = None
) -> str:
    """A task due date, or a project or stage target date; `block` for a task with a due time. The
    same each time: its hash is its ETag."""
    stamp = datetime(day.year, day.month, day.day, tzinfo=UTC)
    entry = (
        ics.date_entry(uid, title, day, stamp, category)
        if block is None
        else ics.block_entry(uid, title, *block, stamp, category)
    )
    return _CONTROL.sub(" ", ics.write([entry], "cerebro").decode("utf-8"))
