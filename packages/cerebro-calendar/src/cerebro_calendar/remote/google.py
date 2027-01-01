"""Google Calendar API v3.

Incremental sync with `syncToken` (a 410 means listing everything again), conditional changes with
`If-Match`, and an identifier chosen here on create so that a retry cannot duplicate an event.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote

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
from cerebro_calendar.remote.base import (
    TIME_FIELDS,
    ConflictError,
    ExpiredTokenError,
    GoneError,
    ProviderError,
    Pull,
    RemoteCalendar,
    RemoteEvent,
    RemoteItem,
    Written,
    parse_instant,
)

BASE = "https://www.googleapis.com/calendar/v3"
PAGE = 250
_REF = re.compile(r"^[0-9a-f]{32}$")


def _zone(name: str | None, default: str) -> str:
    for candidate in (name, default):
        if candidate:
            try:
                zone(candidate)
                return candidate
            except ZoneError:
                pass
    return "UTC"


def _key(moment: dict[str, Any]) -> str:
    """The occurrence key of `originalStartTime`."""
    if "date" in moment:
        return date.fromisoformat(moment["date"]).isoformat()
    return utc_key(parse_instant(moment["dateTime"]))


def _exdates(line: str, all_day: bool, default_zone: str) -> list[str]:
    head, _, values = line.partition(":")
    tzid = next((p[5:] for p in head.split(";")[1:] if p.startswith("TZID=")), None)
    found = []
    for value in values.split(","):
        value = value.strip()
        if all_day:
            found.append(datetime.strptime(value[:8], "%Y%m%d").date().isoformat())
        elif value.endswith("Z"):
            found.append(utc_key(datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)))
        else:
            local = datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone(_zone(tzid, default_zone)))
            found.append(utc_key(local))
    return found


def parse(data: dict[str, Any], default_zone: str) -> RemoteEvent:
    """An event resource. Raises for one that cannot be read."""
    start, end = data["start"], data.get("end") or data["start"]
    all_day = "date" in start
    read_only = None
    title = (data.get("summary") or "").replace("\x00", "").strip()
    description = (data.get("description") or "").replace("\x00", "")
    location = (data.get("location") or "").replace("\x00", "")
    if len(title) > MAX_TITLE_CHARS or len(description) > MAX_DESCRIPTION_CHARS or len(location) > MAX_LOCATION_CHARS:
        read_only = "too_long"
    reminders = data.get("reminders") or {}
    event = Event(
        uid=(data.get("iCalUID") or data["id"])[:500],
        title=title[:MAX_TITLE_CHARS] or "(no title)",
        all_day=all_day,
        description=description[:MAX_DESCRIPTION_CHARS] or None,
        location=location[:MAX_LOCATION_CHARS] or None,
        reminder_minutes=sorted(
            {
                r["minutes"]
                for r in reminders.get("overrides") or []
                if r.get("method") == "popup" and 0 <= r.get("minutes", -1) <= MAX_REMINDER_MINUTES
            }
        )[:MAX_REMINDERS],
        cancelled=data.get("status") == "cancelled",
    )
    if all_day:
        event.start_date = date.fromisoformat(start["date"])
        last = date.fromisoformat(end.get("date", start["date"])) - timedelta(days=1)
        event.end_date = min(max(last, event.start_date), event.start_date + timedelta(days=MAX_DURATION_DAYS))
    else:
        event.start_at = parse_instant(start["dateTime"])
        finish = parse_instant(end.get("dateTime")) or event.start_at
        event.end_at = min(max(finish, event.start_at), event.start_at + timedelta(days=MAX_DURATION_DAYS))
        event.timezone = _zone(start.get("timeZone"), default_zone)
    if data.get("recurringEventId"):
        event.recurrence_id = _key(data["originalStartTime"])
    rules = data.get("recurrence") or []
    if rules:
        try:
            found = [line for line in rules if line.startswith("RRULE:")]
            if len(found) != 1 or any(not line.startswith(("RRULE:", "EXDATE")) for line in rules):
                raise recurrence.RuleError("unsupported")
            recurrence.parse(found[0])
            event.rrule = found[0][6:]
            for line in rules:
                if line.startswith("EXDATE"):
                    event.exdates += _exdates(line, all_day, event.timezone)
        except (recurrence.RuleError, ValueError):
            event.rrule, event.exdates, read_only = None, [], "recurrence"
    if data.get("attendees") or data.get("attendeesOmitted"):
        read_only = "guests"
    elif data.get("organizer") and not data["organizer"].get("self"):
        read_only = "not_organizer"
    elif data.get("locked") or data.get("eventType", "default") != "default":
        read_only = "special"
    return RemoteEvent(event, read_only)


def _moment(event: Event, which: str) -> dict[str, Any]:
    # The unused form is sent as null: a PATCH would otherwise keep it.
    if event.all_day:
        day = event.start_date if which == "start" else event.end_date + timedelta(days=1)
        return {"date": day.isoformat(), "dateTime": None, "timeZone": None}
    value = event.start_at if which == "start" else event.end_at
    return {"date": None, "dateTime": value.astimezone(zone(event.timezone)).isoformat(), "timeZone": event.timezone}


def _recurrence(event: Event) -> list[str]:
    if not event.rrule:
        return []
    lines = [f"RRULE:{event.rrule}"]
    if event.exdates:
        if event.all_day:
            lines.append("EXDATE;VALUE=DATE:" + ",".join(k.replace("-", "") for k in event.exdates))
        else:
            lines.append("EXDATE:" + ",".join(k.replace("-", "").replace(":", "") for k in event.exdates))
    return lines


def body(event: Event, fields: set[str], raw: str | None = None) -> dict[str, Any]:
    """The JSON that sets `fields`."""
    found: dict[str, Any] = {}
    if "title" in fields:
        found["summary"] = event.title
    if "description" in fields:
        found["description"] = event.description or ""
    if "location" in fields:
        found["location"] = event.location or ""
    if fields & TIME_FIELDS:
        found["start"], found["end"] = _moment(event, "start"), _moment(event, "end")
    if fields & {"rrule", "exdates"}:
        found["recurrence"] = _recurrence(event)
    if "reminder_minutes" in fields:
        # E-mail reminders are not modelled here: kept as they were.
        previous = (json.loads(raw).get("reminders") or {}).get("overrides") or [] if raw else []
        overrides = [r for r in previous if r.get("method") != "popup"]
        overrides += [{"method": "popup", "minutes": m} for m in event.reminder_minutes]
        found["reminders"] = {"useDefault": False, "overrides": overrides[:MAX_REMINDERS]}
    return found


class Google:
    def __init__(self, api) -> None:
        self.api = api  # oauth.Api

    def check(self, event: Event) -> str | None:
        return None

    async def calendars(self) -> list[RemoteCalendar]:
        found, page = [], None
        for _ in range(20):
            data = await self.api.json("GET", f"{BASE}/users/me/calendarList", params={"pageToken": page} if page else {})
            for item in data.get("items", []):
                if item.get("accessRole") == "freeBusyReader":
                    continue
                found.append(
                    RemoteCalendar(
                        item["id"],
                        item.get("summaryOverride") or item.get("summary") or item["id"],
                        item.get("backgroundColor"),
                        item.get("accessRole") in ("writer", "owner"),
                    )
                )
            page = data.get("nextPageToken")
            if not page:
                break
        return found

    async def account(self) -> str:
        """The primary calendar is named after the account's address."""
        return (await self.api.json("GET", f"{BASE}/users/me/calendarList/primary"))["id"]

    async def pull(self, calendar: str, token: str | None, known: dict[str, str | None], limit: int) -> Pull:
        url = f"{BASE}/calendars/{quote(calendar, safe='')}/events"
        result = Pull(complete=token is None)
        page, count = None, 0
        while True:
            params: dict[str, Any] = {"maxResults": PAGE, "singleEvents": "false", "showDeleted": "true"}
            if token:
                params["syncToken"] = token
            if page:
                params["pageToken"] = page
            try:
                data = await self.api.json("GET", url, params=params)
            except GoneError:
                if token:
                    raise ExpiredTokenError("the position of the incremental sync expired") from None
                raise
            default = data.get("timeZone") or "UTC"
            for item in data.get("items", []):
                count += 1
                if count > limit:
                    raise ProviderError(f"the calendar has more than {limit} events")
                self._take(result, item, default)
            page = data.get("nextPageToken")
            if not page:
                result.token = data.get("nextSyncToken")
                return result

    def _take(self, result: Pull, data: dict[str, Any], default_zone: str) -> None:
        remote_id = data.get("id")
        if not remote_id:
            return
        series = data.get("recurringEventId")
        updated = parse_instant(data.get("updated"))
        cancelled = data.get("status") == "cancelled"
        if cancelled and not series:
            result.removed[remote_id] = updated
            return
        result.seen.add(remote_id)
        try:
            if cancelled:
                key = _key(data["originalStartTime"])
                all_day = len(key) == 10
                day = date.fromisoformat(key[:10])
                moment = None if all_day else parse_instant(key)
                event = Event(
                    uid=remote_id, title="(cancelled)", all_day=all_day, recurrence_id=key, cancelled=True,
                    start_at=moment, end_at=moment, start_date=day if all_day else None, end_date=day if all_day else None,
                )  # fmt: skip
                parsed = RemoteEvent(event)
            else:
                parsed = parse(data, default_zone)
        except (KeyError, ValueError, TypeError, OverflowError, AttributeError):
            result.skipped += 1
            return
        result.items.append(
            RemoteItem(
                remote_id,
                [parsed],
                etag=data.get("etag"),
                updated=updated,
                raw=json.dumps({"reminders": data.get("reminders")}),
                ref=remote_id if _REF.match(remote_id) else None,
                series_remote_id=series,
            )
        )

    def _url(self, calendar: str, remote_id: str = "") -> str:
        url = f"{BASE}/calendars/{quote(calendar, safe='')}/events"
        return f"{url}/{quote(remote_id, safe='')}" if remote_id else url

    @staticmethod
    def _written(data: dict[str, Any]) -> Written:
        return Written(data["id"], data.get("etag"), data.get("iCalUID"), json.dumps({"reminders": data.get("reminders")}))

    async def create(self, calendar: str, event: Event, ref: str) -> Written:
        fields = {"title", "description", "location", "start_at", "rrule"}
        if event.reminder_minutes:
            fields.add("reminder_minutes")
        content = {k: v for k, v in body(event, fields).items() if v not in ("", [])}
        for which in ("start", "end"):
            content[which] = {k: v for k, v in content[which].items() if v is not None}
        try:
            data = await self.api.json("POST", self._url(calendar), json={"id": ref, **content})
        except ConflictError:
            # The identifier is taken: an earlier attempt got through.
            data = await self.api.json("GET", self._url(calendar, ref))
        return self._written(data)

    async def update(
        self, calendar: str, remote_id: str, etag: str | None, raw: str | None, event: Event, fields: set[str]
    ) -> Written:
        headers = {"If-Match": etag} if etag else {}
        data = await self.api.json("PATCH", self._url(calendar, remote_id), json=body(event, fields, raw), headers=headers)
        return self._written(data)

    async def delete(self, calendar: str, remote_id: str, etag: str | None) -> None:
        await self.api.request("DELETE", self._url(calendar, remote_id), headers={"If-Match": etag} if etag else {})
