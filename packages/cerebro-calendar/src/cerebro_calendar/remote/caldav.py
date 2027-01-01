"""CalDAV (RFC 4791), with discovery (RFC 6764) and incremental sync (RFC 6578) when the server has
it. Every request goes through the SSRF guard of fetcher.py: the address is the user's.

A resource holds a whole series with its changed occurrences, so it is read and written as one. What
cerebro does not model (attendees, categories, extensions) is kept: an update edits the resource as
the server gave it and changes only what was edited here.
"""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.sax.saxutils import escape

from icalendar import Calendar

from cerebro_calendar import ics
from cerebro_calendar.events import MAX_DESCRIPTION_CHARS, MAX_LOCATION_CHARS, MAX_TITLE_CHARS, Event
from cerebro_calendar.fetcher import Answer, FetchError, Fetcher
from cerebro_calendar.remote.base import (
    TIME_FIELDS,
    AuthError,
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

DAV = "DAV:"
CAL = "urn:ietf:params:xml:ns:caldav"
APPLE = "http://apple.com/ns/ical/"
NS = f'xmlns:d="{DAV}" xmlns:c="{CAL}" xmlns:a="{APPLE}"'
BATCH = 50
MAX_ROUNDS = 100
MAX_ANSWER = 20_000_000
_STATUS = re.compile(r"HTTP/\S+\s+(\d{3})")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}")


def _xml(content: bytes) -> ET.Element:
    """Parses an untrusted answer. A document type is refused, so no entity can expand."""
    try:
        text = content.decode("utf-8-sig")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ProviderError("the server answered with XML that is not accepted")
        return ET.fromstring(text.lstrip())
    except (UnicodeError, ET.ParseError, ValueError):
        raise ProviderError("the server did not answer with valid XML") from None


def _status(element: ET.Element | None) -> int | None:
    match = _STATUS.search(element.text or "") if element is not None else None
    return int(match.group(1)) if match else None


def _responses(root: ET.Element) -> list[tuple[str, int | None, dict[str, ET.Element]]]:
    """`(href, status, properties found)` of a multistatus."""
    found = []
    for response in root.findall(f"{{{DAV}}}response"):
        href = response.findtext(f"{{{DAV}}}href", "").strip()
        props: dict[str, ET.Element] = {}
        for propstat in response.findall(f"{{{DAV}}}propstat"):
            if _status(propstat.find(f"{{{DAV}}}status")) in (None, 200):
                for prop in propstat.find(f"{{{DAV}}}prop") or []:
                    props[prop.tag] = prop
        found.append((href, _status(response.find(f"{{{DAV}}}status")), props))
    return found


def _href_of(props: dict[str, ET.Element], tag: str) -> str | None:
    element = props.get(tag)
    return None if element is None else (element.findtext(f"{{{DAV}}}href") or "").strip() or None


def _path(base: str, href: str) -> str:
    """The identifier of a resource: its path, however the server writes it."""
    return quote(unquote(urlsplit(urljoin(base, href)).path), safe="/@:!$&'()*+,;=-._~")


def parse_resource(content: str) -> list[RemoteEvent]:
    """The events of one resource, the series first. Raises for one that cannot be read."""
    root = Calendar.from_ical(content)
    default = "UTC"
    components = root.walk("VEVENT")
    if not components:
        raise ValueError("no event")
    found: list[RemoteEvent] = []
    reason = None
    for component in components:
        event, dropped = ics._event(component, default)
        replaced = component.get("RECURRENCE-ID")
        if dropped or (replaced is not None and "RANGE" in replaced.params):
            reason = "recurrence"
        if component.get("ATTENDEE") is not None:
            reason = reason or "guests"
        full = (
            str(component.get("SUMMARY", "")), str(component.get("DESCRIPTION", "")), str(component.get("LOCATION", "")),
        )  # fmt: skip
        if any(len(t) > n for t, n in zip(full, (MAX_TITLE_CHARS, MAX_DESCRIPTION_CHARS, MAX_LOCATION_CHARS), strict=True)):
            reason = reason or "too_long"
        found.append(RemoteEvent(event))
    found.sort(key=lambda r: bool(r.event.recurrence_id))
    if found[0].event.recurrence_id:
        reason = reason or "exceptions"  # only occurrences of someone's series
    for item in found:
        item.event.uid = found[0].event.uid
        item.read_only = reason
    return found


def _modified(content: str) -> datetime | None:
    try:
        stamps = []
        for component in Calendar.from_ical(content).walk("VEVENT"):
            value = component.get("LAST-MODIFIED") or component.get("DTSTAMP")
            if value is not None:
                stamps.append(parse_instant(value.dt.isoformat()))
        return max(stamps) if stamps else None
    except Exception:  # noqa: BLE001 - untrusted input
        return None


def render(event: Event, fields: set[str], raw: str | None, uid: str) -> str:
    """The resource to PUT: new, or `raw` with `fields` changed."""
    now = datetime.now(UTC).replace(microsecond=0)
    fresh = ics.vevent(event, uid=uid, stamp=now)
    if raw is None:
        fresh.add("last-modified", now)
        return ics.write([fresh], "cerebro").decode("utf-8")
    root = Calendar.from_ical(raw)
    events = root.walk("VEVENT")
    master = next((c for c in events if c.get("RECURRENCE-ID") is None), events[0])

    def replace(*names: str) -> None:
        for name in names:
            master.pop(name, None)
            if fresh.get(name) is not None:
                values = fresh.get(name)
                for value in values if isinstance(values, list) else [values]:
                    master.add(name, value, encode=False)

    if "title" in fields:
        replace("SUMMARY")
    if "description" in fields:
        replace("DESCRIPTION")
    if "location" in fields:
        replace("LOCATION")
    if fields & TIME_FIELDS:
        master.pop("DURATION", None)
        replace("DTSTART", "DTEND")
    if fields & ({"rrule", "exdates"} | TIME_FIELDS):
        replace("RRULE", "EXDATE")
    if fields & ({"rrule"} | TIME_FIELDS):
        # Cancelled occurrences are named after the old times.
        root.subcomponents = [c for c in root.subcomponents if c is master or c.get("RECURRENCE-ID") is None]
    if "reminder_minutes" in fields:
        master.subcomponents = [
            c for c in master.subcomponents if not (c.name == "VALARM" and str(c.get("ACTION", "")).upper() == "DISPLAY")
        ]
        for alarm in fresh.subcomponents:
            master.add_component(alarm)
    sequence = int(master.get("SEQUENCE", 0))
    for name, value in (("SEQUENCE", sequence + 1), ("LAST-MODIFIED", now), ("DTSTAMP", now)):
        master.pop(name, None)
        master.add(name, value)
    add_zones = getattr(root, "add_missing_timezones", None)
    if add_zones is not None:
        add_zones()
    return root.to_ical().decode("utf-8")


class CalDav:
    def __init__(self, fetcher: Fetcher, url: str, username: str, password: str) -> None:
        self.fetcher = fetcher
        self.url = url  # where discovery starts, or a calendar home already found
        token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
        self._authorization = f"Basic {token}"

    async def _request(
        self, method: str, url: str, *, body: str | None = None, headers: dict[str, str] | None = None
    ) -> Answer:
        sent = {"Content-Type": "application/xml; charset=utf-8", **(headers or {})}
        try:
            answer = await self.fetcher.request(
                method, url, headers=sent, content=body.encode("utf-8") if body else None,
                authorization=self._authorization, max_bytes=MAX_ANSWER,
            )  # fmt: skip
        except FetchError as exc:
            raise ProviderError(str(exc)) from None
        if answer.status == 401:
            raise AuthError("the server refused the user name or the password")
        return answer

    async def _multistatus(self, method: str, url: str, body: str, depth: str) -> tuple[ET.Element, str]:
        answer = await self._request(method, url, body=body, headers={"Depth": depth})
        if answer.status == 404:
            raise GoneError("the calendar is not at that address any more")
        if answer.status != 207:
            raise ProviderError(f"the server answered {answer.status}")
        return _xml(answer.content), answer.url

    async def _property(self, url: str, prop: str, tag: str) -> tuple[str, str] | None:
        """An address-valued property of one resource, as `(address, base)`."""
        body = f'<?xml version="1.0" encoding="utf-8"?><d:propfind {NS}><d:prop>{prop}</d:prop></d:propfind>'
        root, base = await self._multistatus("PROPFIND", url, body, "0")
        for _, _, props in _responses(root):
            href = _href_of(props, tag)
            if href:
                return urljoin(base, href), base
        return None

    async def home(self) -> str:
        """The calendar home of the account, starting from what the user typed."""
        parts = urlsplit(self.url)
        origin = f"{parts.scheme}://{parts.netloc}"
        candidates = list(dict.fromkeys([self.url, f"{origin}/.well-known/caldav", f"{origin}/"]))
        failure: ProviderError = ProviderError("no CalDAV server was found at that address")
        for candidate in candidates:
            try:
                principal = await self._property(
                    candidate, "<d:current-user-principal/>", f"{{{DAV}}}current-user-principal"
                )
                if principal is None:
                    continue
                home = await self._property(principal[0], "<c:calendar-home-set/>", f"{{{CAL}}}calendar-home-set")
                if home is not None:
                    return home[0]
            except AuthError:
                raise
            except ProviderError as exc:
                failure = exc
        raise failure

    async def calendars(self) -> list[RemoteCalendar]:
        """The calendars that hold events. `url` is the calendar home."""
        body = (
            f'<?xml version="1.0" encoding="utf-8"?><d:propfind {NS}><d:prop><d:resourcetype/><d:displayname/>'
            "<d:current-user-privilege-set/><c:supported-calendar-component-set/><a:calendar-color/></d:prop></d:propfind>"
        )
        root, base = await self._multistatus("PROPFIND", self.url, body, "1")
        found = []
        for href, _, props in _responses(root):
            kind = props.get(f"{{{DAV}}}resourcetype")
            if kind is None or kind.find(f"{{{CAL}}}calendar") is None:
                continue
            components = props.get(f"{{{CAL}}}supported-calendar-component-set")
            if components is not None and len(components) and not any(c.get("name") == "VEVENT" for c in components):
                continue
            privileges = props.get(f"{{{DAV}}}current-user-privilege-set")
            writable = privileges is None or any(
                e.tag in (f"{{{DAV}}}write", f"{{{DAV}}}write-content", f"{{{DAV}}}all") for e in privileges.iter()
            )
            name = (props[f"{{{DAV}}}displayname"].text or "") if f"{{{DAV}}}displayname" in props else ""
            color = props.get(f"{{{APPLE}}}calendar-color")
            match = _COLOR.match((color.text or "").strip()) if color is not None else None
            url = urljoin(base, href)
            found.append(
                RemoteCalendar(url, name.strip() or unquote(url.rstrip("/").rsplit("/", 1)[-1]),
                               match.group(0).lower() if match else None, writable)
            )  # fmt: skip
        return found

    async def _changes(self, calendar: str, token: str) -> tuple[dict[str, str | None], set[str], str | None] | None:
        """A sync-collection report: `(changed {path: etag}, deleted paths, next token)`. None when the
        server does not have it."""
        changed: dict[str, str | None] = {}
        deleted: set[str] = set()
        for _ in range(MAX_ROUNDS):
            body = (
                f'<?xml version="1.0" encoding="utf-8"?><d:sync-collection {NS}><d:sync-token>{escape(token)}</d:sync-token>'
                "<d:sync-level>1</d:sync-level><d:prop><d:getetag/></d:prop></d:sync-collection>"
            )
            answer = await self._request("REPORT", calendar, body=body, headers={"Depth": "0"})
            if answer.status != 207:
                if token and answer.status in (403, 409, 410, 412):
                    raise ExpiredTokenError("the position of the incremental sync expired")
                if answer.status in (400, 403, 405, 409, 415, 501):
                    return None
                if answer.status == 404:
                    raise GoneError("the calendar is not at that address any more")
                raise ProviderError(f"the server answered {answer.status}")
            root = _xml(answer.content)
            truncated = False
            for href, status, props in _responses(root):
                path = _path(answer.url, href)
                if status == 507:
                    truncated = True
                elif path.rstrip("/") == _path(answer.url, "").rstrip("/"):
                    continue
                elif status == 404:
                    deleted.add(path)
                    changed.pop(path, None)
                else:
                    etag = props.get(f"{{{DAV}}}getetag")
                    changed[path] = etag.text if etag is not None else None
                    deleted.discard(path)
            following = root.findtext(f"{{{DAV}}}sync-token")
            if not truncated:
                return changed, deleted, following
            if not following or following == token:
                raise ProviderError("the server could not list the whole calendar")
            token = following
        raise ProviderError("the listing did not finish")

    async def _listing(self, calendar: str) -> dict[str, str | None]:
        body = (
            f'<?xml version="1.0" encoding="utf-8"?><d:propfind {NS}>'
            "<d:prop><d:getetag/><d:resourcetype/></d:prop></d:propfind>"
        )
        root, base = await self._multistatus("PROPFIND", calendar, body, "1")
        found = {}
        for href, _, props in _responses(root):
            kind = props.get(f"{{{DAV}}}resourcetype")
            if f"{{{DAV}}}getetag" not in props or (kind is not None and len(kind)):
                continue
            found[_path(base, href)] = props[f"{{{DAV}}}getetag"].text
        return found

    async def pull(self, calendar: str, token: str | None, known: dict[str, str | None], limit: int) -> Pull:
        answer = await self._changes(calendar, token or "")
        if answer is None:
            listed, deleted, following, complete = await self._listing(calendar), set(), None, True
        else:
            listed, deleted, following = answer
            complete = not token
        if len(listed) > limit:
            raise ProviderError(f"the calendar has more than {limit} events")
        result = Pull(complete=complete, token=following, seen=set(listed))
        result.removed = {path: None for path in deleted}
        wanted = [path for path, etag in listed.items() if etag is None or known.get(path) != etag]
        missing = 0
        for start in range(0, len(wanted), BATCH):
            batch = wanted[start : start + BATCH]
            hrefs = "".join(f"<d:href>{escape(path)}</d:href>" for path in batch)
            body = (
                f'<?xml version="1.0" encoding="utf-8"?><c:calendar-multiget {NS}>'
                f"<d:prop><d:getetag/><c:calendar-data/></d:prop>{hrefs}</c:calendar-multiget>"
            )
            root, base = await self._multistatus("REPORT", calendar, body, "1")
            got = set()
            for href, _, props in _responses(root):
                path = _path(base, href)
                data = props.get(f"{{{CAL}}}calendar-data")
                if data is None or not data.text or path not in listed:
                    continue
                got.add(path)
                try:
                    events = parse_resource(data.text)
                except Exception:  # noqa: BLE001 - untrusted input: one broken resource does not stop the rest
                    result.skipped += 1
                    continue
                etag = props.get(f"{{{DAV}}}getetag")
                name = unquote(path.rsplit("/", 1)[-1]).removesuffix(".ics")
                result.items.append(
                    RemoteItem(
                        path, events, etag=etag.text if etag is not None else listed[path],
                        updated=_modified(data.text), raw=data.text, ref=name,
                    )  # fmt: skip
                )
            missing += len(set(batch) - got)
        if missing:
            result.token = None  # list everything next time: these were not read
        return result

    def check(self, event: Event) -> str | None:
        return None

    async def _put(self, url: str, content: str, condition: dict[str, str]) -> str | None:
        answer = await self._request(
            "PUT", url, body=content, headers={"Content-Type": "text/calendar; charset=utf-8", **condition}
        )
        if answer.status == 412:
            raise ConflictError("it changed at the server")
        if answer.status == 404:
            raise GoneError("it is not at the server any more")
        if answer.status not in (200, 201, 204):
            raise ProviderError(f"the server answered {answer.status} to a change")
        return answer.headers.get("etag")

    async def create(self, calendar: str, event: Event, ref: str) -> Written:
        url = urljoin(calendar.rstrip("/") + "/", f"{ref}.ics")
        content = render(event, set(), None, event.uid)
        try:
            etag = await self._put(url, content, {"If-None-Match": "*"})
        except ConflictError:
            etag = None  # an earlier attempt got through
        return Written(_path(calendar, url), etag, event.uid, content)

    async def update(
        self, calendar: str, remote_id: str, etag: str | None, raw: str | None, event: Event, fields: set[str]
    ) -> Written:
        if etag is None or raw is None:
            raise ConflictError("it has to be read again first")
        content = render(event, fields, raw, event.uid)
        new = await self._put(urljoin(calendar, remote_id), content, {"If-Match": etag})
        return Written(remote_id, new, event.uid, content)

    async def delete(self, calendar: str, remote_id: str, etag: str | None) -> None:
        if etag is None:
            raise ConflictError("it has to be read again first")
        answer = await self._request("DELETE", urljoin(calendar, remote_id), headers={"If-Match": etag})
        if answer.status == 412:
            raise ConflictError("it changed at the server")
        if answer.status in (404, 410):
            raise GoneError("it is not at the server any more")
        if answer.status not in (200, 202, 204):
            raise ProviderError(f"the server answered {answer.status} to a deletion")
