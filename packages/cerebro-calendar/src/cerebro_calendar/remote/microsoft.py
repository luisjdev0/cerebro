"""Microsoft Graph v1.0 (Outlook, personal and work accounts).

Graph only offers incremental queries for the primary calendar over a fixed window, so every pull
lists the calendar (single events and series masters) and reads each series for its exceptions. What
is not listed is gone, and only a listing that finished counts.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from urllib.parse import quote

from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON

from cerebro_calendar import recurrence
from cerebro_calendar.events import (
    MAX_DESCRIPTION_CHARS,
    MAX_DURATION_DAYS,
    MAX_LOCATION_CHARS,
    MAX_REMINDER_MINUTES,
    MAX_TITLE_CHARS,
    Event,
    ZoneError,
    utc_key,
    zone,
)
from cerebro_calendar.remote.base import (
    TIME_FIELDS,
    GoneError,
    ProviderError,
    Pull,
    RemoteCalendar,
    RemoteEvent,
    RemoteItem,
    Written,
    parse_instant,
)

BASE = "https://graph.microsoft.com/v1.0"
PAGE = 100
MAX_SERIES = 500
PREFER = 'outlook.timezone="UTC", outlook.body-content-type="text", IdType="ImmutableId"'
HEADERS = {"Prefer": PREFER}
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
INDEXES = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": -1}


def _zone(name: str | None) -> str:
    for candidate in (name, WINDOWS_TO_OLSON.get(name or "")):
        if candidate:
            try:
                zone(candidate)
                return candidate
            except ZoneError:
                pass
    return "UTC"


def _utc(moment: dict[str, Any]) -> datetime:
    # Asked for in UTC; the seven decimals Graph writes are more than Python reads.
    return datetime.fromisoformat(moment["dateTime"][:19]).replace(tzinfo=UTC)


def _day(moment: dict[str, Any]) -> date:
    """The date of an all-day boundary: midnight somewhere, read in UTC."""
    return (_utc(moment) + timedelta(hours=12)).date()


def rrule(data: dict[str, Any], all_day: bool, tz: str) -> tuple[str, bool]:
    """`(rule, exact)` of a patternedRecurrence."""
    pattern, span = data["pattern"], data["range"]
    kind = pattern["type"]
    parts = [f"FREQ={ {'daily': 'DAILY', 'weekly': 'WEEKLY'}.get(kind, 'YEARLY' if kind.endswith('Yearly') else 'MONTHLY') }"]
    exact = True
    if pattern.get("interval", 1) != 1:
        parts.append(f"INTERVAL={int(pattern['interval'])}")
    codes = [recurrence.WEEKDAYS[DAYS.index(d.lower())] for d in pattern.get("daysOfWeek") or []]
    if kind == "weekly":
        parts.append(f"BYDAY={','.join(codes)}")
        first = recurrence.WEEKDAYS[DAYS.index((pattern.get("firstDayOfWeek") or "sunday").lower())]
        if first != "MO":
            parts.append(f"WKST={first}")
    if kind.endswith("Yearly"):
        parts.append(f"BYMONTH={int(pattern['month'])}")
    if kind.startswith("absolute"):
        day = int(pattern["dayOfMonth"])
        if day > 28:
            # Outlook moves it to the last day of a shorter month.
            parts.append(f"BYMONTHDAY={','.join(str(d) for d in range(28, day + 1))};BYSETPOS=-1")
            exact = False
        else:
            parts.append(f"BYMONTHDAY={day}")
    if kind.startswith("relative"):
        position = INDEXES[pattern.get("index") or "first"]
        if len(codes) == 1:
            parts.append(f"BYDAY={position}{codes[0]}")
        else:
            parts.append(f"BYDAY={','.join(codes)};BYSETPOS={position}")
    if span["type"] == "numbered":
        parts.append(f"COUNT={int(span['numberOfOccurrences'])}")
    elif span["type"] == "endDate":
        last = date.fromisoformat(span["endDate"])
        if all_day:
            parts.append(f"UNTIL={last:%Y%m%d}")
        else:
            end = datetime.combine(last, time(23, 59, 59), zone(tz)).astimezone(UTC)
            parts.append(f"UNTIL={end:%Y%m%dT%H%M%SZ}")
    text = ";".join(parts)
    recurrence.parse(text)
    return text, exact


def pattern(event: Event) -> dict[str, Any] | None:
    """The patternedRecurrence of an event's rule; None when Outlook cannot express it."""
    rule = recurrence.parse(event.rrule)
    start = event.start_date if event.all_day else event.start_at.astimezone(zone(event.timezone)).date()
    names = [DAYS[w] for _, w in rule.byday]
    ordinals = {o for o, _ in rule.byday}
    body: dict[str, Any] = {"interval": rule.interval}
    if rule.freq in ("DAILY", "WEEKLY"):
        if rule.bymonthday or rule.bymonth or rule.bysetpos or ordinals - {0}:
            return None
        if rule.freq == "DAILY":
            if rule.byday:
                return None
            body["type"] = "daily"
        else:
            body.update(type="weekly", daysOfWeek=names or [DAYS[start.weekday()]], firstDayOfWeek=DAYS[rule.wkst])
    else:
        yearly = rule.freq == "YEARLY"
        if len(rule.bymonth) > 1 or (rule.bymonth and not yearly):
            return None
        if yearly:
            body["month"] = rule.bymonth[0] if rule.bymonth else start.month
            if rule.byday and not rule.bymonth:
                return None
        suffix = "Yearly" if yearly else "Monthly"
        if rule.byday:
            if rule.bymonthday:
                return None
            positions = ordinals - {0} or set(rule.bysetpos)
            if len(positions) != 1 or (ordinals - {0} and (rule.bysetpos or len(rule.byday) > 1)):
                return None
            index = next((name for name, n in INDEXES.items() if n == next(iter(positions))), None)
            if index is None:
                return None
            body.update(type=f"relative{suffix}", daysOfWeek=names, index=index)
        else:
            if rule.bysetpos or len(rule.bymonthday) > 1:
                return None
            day = rule.bymonthday[0] if rule.bymonthday else start.day
            if not 1 <= day <= 28:
                return None  # Outlook's handling of short months differs
            body.update(type=f"absolute{suffix}", dayOfMonth=day)
    span: dict[str, Any] = {"startDate": start.isoformat(), "type": "noEnd"}
    if rule.count:
        span.update(type="numbered", numberOfOccurrences=rule.count)
    elif rule.until:
        tz = zone("UTC" if event.all_day else event.timezone)
        span.update(type="endDate", endDate=recurrence.parse_until(rule.until, tz).date().isoformat())
    if not event.all_day:
        span["recurrenceTimeZone"] = event.timezone
    return {"pattern": body, "range": span}


def parse(data: dict[str, Any]) -> RemoteEvent:
    all_day = bool(data.get("isAllDay"))
    title = (data.get("subject") or "").replace("\x00", "").strip()
    description = ((data.get("body") or {}).get("content") or "").replace("\x00", "").replace("\r\n", "\n").strip()
    location = ((data.get("location") or {}).get("displayName") or "").replace("\x00", "")
    read_only = None
    if len(title) > MAX_TITLE_CHARS or len(description) > MAX_DESCRIPTION_CHARS or len(location) > MAX_LOCATION_CHARS:
        read_only = "too_long"
    minutes = data.get("reminderMinutesBeforeStart")
    event = Event(
        uid=(data.get("iCalUId") or data["id"])[:500],
        title=title[:MAX_TITLE_CHARS] or "(no title)",
        all_day=all_day,
        description=description[:MAX_DESCRIPTION_CHARS] or None,
        location=location[:MAX_LOCATION_CHARS] or None,
        reminder_minutes=[minutes]
        if data.get("isReminderOn") and isinstance(minutes, int) and 0 <= minutes <= MAX_REMINDER_MINUTES
        else [],
        cancelled=bool(data.get("isCancelled")),
    )
    if all_day:
        event.start_date = _day(data["start"])
        last = _day(data["end"]) - timedelta(days=1)
        event.end_date = min(max(last, event.start_date), event.start_date + timedelta(days=MAX_DURATION_DAYS))
    else:
        event.start_at = _utc(data["start"])
        event.end_at = min(max(_utc(data["end"]), event.start_at), event.start_at + timedelta(days=MAX_DURATION_DAYS))
        event.timezone = _zone(data.get("originalStartTimeZone"))
    if data.get("recurrence"):
        try:
            event.rrule, exact = rrule(data["recurrence"], all_day, event.timezone)
            if not exact:
                read_only = "recurrence"
        except (KeyError, ValueError, TypeError):
            read_only = "recurrence"
    if data.get("attendees"):
        read_only = "guests"
    elif data.get("isOrganizer") is False:
        read_only = "not_organizer"
    elif data.get("isOnlineMeeting"):
        read_only = "online_meeting"
    return RemoteEvent(event, read_only)


def _occurrence_key(master: Event, original: str) -> str:
    """The key of an occurrence given the day it was due."""
    day = date.fromisoformat(original[:10])
    if master.all_day:
        return day.isoformat()
    tz = zone(master.timezone)
    wall = master.start_at.astimezone(tz).time()
    return utc_key(datetime.combine(day, wall, tz))


def body(event: Event, fields: set[str]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    if "title" in fields:
        found["subject"] = event.title
    if "description" in fields:
        found["body"] = {"contentType": "text", "content": event.description or ""}
    if "location" in fields:
        found["location"] = {"displayName": event.location or ""}
    if fields & TIME_FIELDS:
        found["isAllDay"] = event.all_day
        if event.all_day:
            for name, day in (("start", event.start_date), ("end", event.end_date + timedelta(days=1))):
                found[name] = {"dateTime": f"{day.isoformat()}T00:00:00", "timeZone": "UTC"}
        else:
            tz = zone(event.timezone)
            for name, value in (("start", event.start_at), ("end", event.end_at)):
                local = value.astimezone(tz).replace(tzinfo=None)
                found[name] = {"dateTime": local.isoformat(timespec="seconds"), "timeZone": event.timezone}
    if "rrule" in fields:
        found["recurrence"] = pattern(event) if event.rrule else None
    if "reminder_minutes" in fields:
        found["isReminderOn"] = bool(event.reminder_minutes)
        if event.reminder_minutes:
            found["reminderMinutesBeforeStart"] = event.reminder_minutes[0]
    return found


class Microsoft:
    def __init__(self, api) -> None:
        self.api = api

    def check(self, event: Event) -> str | None:
        if len(event.reminder_minutes) > 1:
            return "Outlook keeps one reminder per event"
        if event.rrule and pattern(event) is None:
            return "Outlook cannot express this repetition rule"
        return None

    async def _pages(self, url: str, params: dict[str, Any] | None) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for _ in range(1000):
            data = await self.api.json("GET", url, params=params, headers=HEADERS)
            found += data.get("value", [])
            url, params = data.get("@odata.nextLink"), None  # the link carries its own query
            if not url:
                return found
            if not url.startswith(f"{BASE}/"):  # the token goes nowhere else
                raise ProviderError("the provider answered with an unexpected address")
        raise ProviderError("the listing did not finish")

    async def calendars(self) -> list[RemoteCalendar]:
        found = await self._pages(f"{BASE}/me/calendars", {"$top": PAGE})
        return [
            RemoteCalendar(c["id"], c.get("name") or c["id"], c.get("hexColor") or None, bool(c.get("canEdit")))
            for c in found
        ]

    async def pull(self, calendar: str, token: str | None, known: dict[str, str | None], limit: int) -> Pull:
        listed = await self._pages(f"{BASE}/me/calendars/{quote(calendar, safe='')}/events", {"$top": PAGE})
        if len(listed) > limit:
            raise ProviderError(f"the calendar has more than {limit} events")
        result = Pull(complete=True)
        series = 0
        for data in listed:
            if data.get("type") in ("occurrence", "exception"):
                continue
            result.seen.add(data["id"])
            exceptions: list[dict[str, Any]] = []
            cancelled: list[str] = []
            if data.get("type") == "seriesMaster":
                series += 1
                if series > MAX_SERIES:
                    raise ProviderError(f"the calendar has more than {MAX_SERIES} repeating events")
                try:
                    full = await self.api.json(
                        "GET",
                        f"{BASE}/me/events/{quote(data['id'], safe='')}",
                        params={"$select": "cancelledOccurrences,exceptionOccurrences", "$expand": "exceptionOccurrences"},
                        headers=HEADERS,
                    )
                except GoneError:
                    result.seen.discard(data["id"])
                    continue
                exceptions = full.get("exceptionOccurrences") or []
                cancelled = full.get("cancelledOccurrences") or []
            try:
                master = parse(data)
                events = [master]
                for value in cancelled:  # OID.<series id>.<date>
                    master.event.exdates.append(_occurrence_key(master.event, value.rsplit(".", 1)[-1]))
                for item in exceptions:
                    changed = parse(item)
                    original = parse_instant(item.get("originalStart", "")[:19])
                    if original is None:
                        raise ValueError("an exception without its original start")
                    changed.event.uid = master.event.uid
                    changed.event.rrule = None
                    changed.event.recurrence_id = (
                        original.date().isoformat() if master.event.all_day else utc_key(original)
                    )
                    events.append(changed)
            except (KeyError, ValueError, TypeError, OverflowError, AttributeError):
                result.skipped += 1
                continue
            result.items.append(
                RemoteItem(
                    data["id"],
                    events,
                    etag=data.get("@odata.etag"),
                    updated=parse_instant((data.get("lastModifiedDateTime") or "")[:19]),
                    ref=data.get("transactionId"),
                )
            )
        return result

    async def create(self, calendar: str, event: Event, ref: str) -> Written:
        fields = {"title", "description", "location", "start_at"}
        if event.rrule:
            fields.add("rrule")
        content = body(event, fields)
        content.update(body(event, {"reminder_minutes"}))
        data = await self.api.json(
            "POST",
            f"{BASE}/me/calendars/{quote(calendar, safe='')}/events",
            json={**content, "transactionId": ref},
            headers=HEADERS,
        )
        return Written(data["id"], data.get("@odata.etag"), data.get("iCalUId"))

    async def update(
        self, calendar: str, remote_id: str, etag: str | None, raw: str | None, event: Event, fields: set[str]
    ) -> Written:
        content = body(event, fields)
        headers = {**HEADERS, **({"If-Match": etag} if etag else {})}
        url = f"{BASE}/me/events/{quote(remote_id, safe='')}"
        if not content:  # only something Outlook does not take, such as a removed occurrence
            data = await self.api.json("GET", url, headers=HEADERS)
        else:
            data = await self.api.json("PATCH", url, json=content, headers=headers)
        return Written(remote_id, data.get("@odata.etag"), data.get("iCalUId"))

    async def delete(self, calendar: str, remote_id: str, etag: str | None) -> None:
        await self.api.request(
            "DELETE", f"{BASE}/me/events/{quote(remote_id, safe='')}", headers={"If-Match": etag} if etag else {}
        )
