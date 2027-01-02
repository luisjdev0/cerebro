"""HTTP and XML of the CalDAV server.

    /.well-known/caldav                        -> /dav/                       (RFC 6764)
    /dav/                                      the context root
    /dav/principals/{user id}/                 the person                     (RFC 5397)
    /dav/calendars/{user id}/                  their calendar home
    /dav/calendars/{user id}/{collection}/     one calendar
    /dav/calendars/{user id}/{collection}/{x}.ics

Only the person's own tree exists for them; anything else is a 404. These routes are not part of the
REST API (no OpenAPI entry). XML from a client with a document type is refused, so nothing expands."""

from __future__ import annotations

import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import Response
from icalendar import Calendar

from cerebro_calendar.config import Settings
from cerebro_calendar.dav import auth, objects, storage

logger = logging.getLogger("cerebro_calendar.dav")

DAV = "DAV:"
CAL = "urn:ietf:params:xml:ns:caldav"
CS = "http://calendarserver.org/ns/"
APPLE = "http://apple.com/ns/ical/"
for prefix, space in (("d", DAV), ("c", CAL), ("cs", CS), ("a", APPLE)):
    ET.register_namespace(prefix, space)

ROOT = "/dav/"
MAX_OBJECT = 1_000_000
MAX_XML = 1_000_000
MAX_HREFS = 5000
METHODS = ["OPTIONS", "GET", "HEAD", "PUT", "DELETE", "PROPFIND", "PROPPATCH", "REPORT", "MKCALENDAR", "MKCOL", "MOVE", "COPY", "POST", "LOCK", "UNLOCK"]
ALLOW = "OPTIONS, GET, HEAD, PUT, DELETE, PROPFIND, PROPPATCH, REPORT"
DAV_HEADER = "1, 3, calendar-access"
SYNC_PREFIX = "urn:cerebro:sync:"
_NAME = re.compile(r"^[^/\x00-\x1f]{1,255}$")


def d(name: str) -> str:
    return f"{{{DAV}}}{name}"


def c(name: str) -> str:
    return f"{{{CAL}}}{name}"


def el(tag: str, text: str | None = None, *children: ET.Element, **attributes: str) -> ET.Element:
    element = ET.Element(tag, attributes)
    element.text = text
    element.extend(children)
    return element


class Fail(Exception):
    def __init__(self, status: int, condition: str | None = None, message: str = "", *children: ET.Element) -> None:
        super().__init__(message)
        self.status, self.condition, self.message, self.children = status, condition, message, children


def _xml_response(root: ET.Element, status: int = 207) -> Response:
    return Response(
        ET.tostring(root, encoding="utf-8", xml_declaration=True),
        status_code=status,
        media_type="application/xml; charset=utf-8",
        headers={"DAV": DAV_HEADER},
    )


def _error(fail: Fail) -> Response:
    root = el(d("error"))
    if fail.condition:
        space, _, name = fail.condition.rpartition(" ")
        root.append(el(f"{{{space or DAV}}}{name}", None, *fail.children))
    if fail.message:
        root.append(el(d("responsedescription"), fail.message))
    return _xml_response(root, fail.status)


# --------------------------------------------------------------------------- addresses


def principal_href(user_id: Any) -> str:
    return f"{ROOT}principals/{user_id}/"


def home_href(user_id: Any) -> str:
    return f"{ROOT}calendars/{user_id}/"


def collection_href(user_id: Any, collection_id: str) -> str:
    return f"{home_href(user_id)}{collection_id}/"


def object_href(user_id: Any, collection_id: str, name: str) -> str:
    return collection_href(user_id, collection_id) + quote(name, safe="@!$&'()*+,;=-._~")


# --------------------------------------------------------------------------- requests


async def _body(request: Request, limit: int, condition: str | None = None) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise Fail(413, condition, "too large")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise Fail(413, condition, "too large")
    return bytes(data)


async def _xml_body(request: Request) -> ET.Element | None:
    content = await _body(request, MAX_XML)
    if not content.strip():
        return None
    try:
        text = content.decode("utf-8-sig")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise Fail(400, message="a document type is not accepted")
        return ET.fromstring(text.strip())
    except (UnicodeError, ET.ParseError, ValueError):
        raise Fail(400, message="not valid XML") from None


def _depth(request: Request) -> int:
    value = request.headers.get("depth", "1").strip()
    if value not in ("0", "1"):
        raise Fail(403, "propfind-finite-depth")
    return int(value)


# --------------------------------------------------------------------------- properties


def _privileges(writable: bool) -> ET.Element:
    names = ["read", "read-current-user-privilege-set"]
    if writable:
        names += ["write", "write-content", "bind", "unbind"]
    return el(d("current-user-privilege-set"), None, *[el(d("privilege"), None, el(d(n))) for n in names])


def _reports(*names: str) -> ET.Element:
    return el(
        d("supported-report-set"), None,
        *[el(d("supported-report"), None, el(d("report"), None, el(n))) for n in names],
    )  # fmt: skip


def _href(tag: str, href: str) -> ET.Element:
    return el(tag, None, el(d("href"), href))


def _common(user_id: Any) -> list[ET.Element]:
    return [
        _href(d("current-user-principal"), principal_href(user_id)),
        _href(d("principal-URL"), principal_href(user_id)),
        _href(d("owner"), principal_href(user_id)),
        _href(d("principal-collection-set"), f"{ROOT}principals/"),
        _href(c("calendar-home-set"), home_href(user_id)),
    ]


def root_props(device: auth.Device) -> list[ET.Element]:
    return [el(d("resourcetype"), None, el(d("collection"))), _privileges(False), *_common(device.principal.user_id)]


def principal_props(device: auth.Device) -> list[ET.Element]:
    return [
        el(d("resourcetype"), None, el(d("collection")), el(d("principal"))),
        el(d("displayname"), device.user_name),
        _privileges(False),
        *_common(device.principal.user_id),
    ]


def home_props(device: auth.Device) -> list[ET.Element]:
    return [
        el(d("resourcetype"), None, el(d("collection"))),
        el(d("displayname"), "cerebro"),
        _privileges(False),
        *_common(device.principal.user_id),
    ]


def _sync_token(col: storage.Collection) -> str:
    return f"{SYNC_PREFIX}{col.id}:{col.rev}"


async def collection_props(pool: asyncpg.Pool, device: auth.Device, col: storage.Collection) -> list[ET.Element]:
    reports = [c("calendar-query"), c("calendar-multiget")]
    props = [
        el(d("resourcetype"), None, el(d("collection")), el(c("calendar"))),
        el(d("displayname"), _clean(col.name)),
        el(f"{{{APPLE}}}calendar-color", col.color + "ff"),
        el(c("supported-calendar-component-set"), None, el(c("comp"), name="VEVENT")),
        el(c("supported-calendar-data"), None, el(c("calendar-data"), **{"content-type": "text/calendar", "version": "2.0"})),
        el(c("max-resource-size"), str(MAX_OBJECT)),
        el(d("getcontenttype"), "text/calendar; charset=utf-8"),
        _privileges(col.writable),
        *_common(device.principal.user_id),
    ]
    if col.calendar is not None:
        reports.append(d("sync-collection"))
        tag = _sync_token(col)
        props.append(el(d("sync-token"), tag))
    else:
        listed = await storage.resources(pool, col)
        tag = hashlib.sha256("".join(f"{r.name}{r.etag}" for r in listed).encode()).hexdigest()[:32]
    # Also changes when the name, the colour or the access do.
    stamp = hashlib.sha256(f"{tag}|{col.name}|{col.color}|{col.writable}".encode()).hexdigest()[:32]
    props.append(el(f"{{{CS}}}getctag", stamp))
    props.append(_reports(*reports))
    return props


def object_props(resource: storage.Resource, data: bool) -> list[ET.Element]:
    props = [
        el(d("getetag"), resource.etag),
        el(d("getcontenttype"), "text/calendar; charset=utf-8; component=vevent"),
        el(d("resourcetype")),
    ]
    if data and resource.data is not None:
        props.append(el(c("calendar-data"), resource.data))
        props.append(el(d("getcontentlength"), str(len(resource.data.encode()))))
    return props


def _clean(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]", " ", text)


def _response(href: str, props: list[ET.Element], wanted: list[str] | None, names_only: bool = False) -> ET.Element:
    """One `response` of a multistatus: the properties asked for (all when `wanted` is None)."""
    held = {p.tag: p for p in props}
    if wanted is None:
        found = [el(tag) for tag in held] if names_only else [p for p in props if p.tag != c("calendar-data")]
        missing: list[str] = []
    else:
        found = [held[tag] for tag in wanted if tag in held]
        missing = [tag for tag in wanted if tag not in held]
    response = el(d("response"), None, el(d("href"), href))
    if found or not missing:
        response.append(el(d("propstat"), None, el(d("prop"), None, *found), el(d("status"), "HTTP/1.1 200 OK")))
    if missing:
        response.append(
            el(d("propstat"), None, el(d("prop"), None, *[el(t) for t in missing]), el(d("status"), "HTTP/1.1 404 Not Found"))
        )
    return response


def _gone(href: str, status: str = "HTTP/1.1 404 Not Found") -> ET.Element:
    return el(d("response"), None, el(d("href"), href), el(d("status"), status))


def _wanted(root: ET.Element | None) -> tuple[list[str] | None, bool]:
    """The properties a PROPFIND or REPORT names; None for all of them."""
    if root is None:
        return None, False
    prop = root.find(d("prop"))
    if prop is not None:
        return [child.tag for child in prop][:100], False
    return None, root.find(d("propname")) is not None


# --------------------------------------------------------------------------- the tree


class Handler:
    def __init__(self, request: Request, pool: asyncpg.Pool, device: auth.Device, segments: list[str]) -> None:
        self.request, self.pool, self.device = request, pool, device
        self.user_id = device.principal.user_id
        self.kind, self.collection_id, self.name = self._locate(segments)

    def _locate(self, segments: list[str]) -> tuple[str, str, str]:
        if not segments:
            return "root", "", ""
        mine = len(segments) > 1 and segments[1] == str(self.user_id)
        if segments[0] == "principals" and mine and len(segments) == 2:
            return "principal", "", ""
        if segments[0] == "calendars" and mine:
            if len(segments) == 2:
                return "home", "", ""
            if len(segments) == 3:
                return "collection", segments[2], ""
            if len(segments) == 4 and _NAME.match(segments[3]):
                return "object", segments[2], segments[3]
        raise Fail(404)

    async def collection(self) -> storage.Collection:
        return await storage.collection(self.pool, self.device, self.collection_id)

    async def resource(self, col: storage.Collection) -> storage.Resource:
        found = await storage.resources(self.pool, col, names=[self.name], content=True)
        if not found:
            raise Fail(404)
        return found[0]

    async def propfind(self) -> Response:
        depth = _depth(self.request)
        root = await _xml_body(self.request)
        wanted, names_only = _wanted(root)
        answer = el(d("multistatus"))
        add = lambda href, props: answer.append(_response(href, props, wanted, names_only))  # noqa: E731
        data = wanted is not None and c("calendar-data") in wanted
        if self.kind == "root":
            add(ROOT, root_props(self.device))
        elif self.kind == "principal":
            add(principal_href(self.user_id), principal_props(self.device))
        elif self.kind == "home":
            add(home_href(self.user_id), home_props(self.device))
            if depth:
                for col in await storage.collections(self.pool, self.device):
                    add(collection_href(self.user_id, col.id), await collection_props(self.pool, self.device, col))
        elif self.kind == "collection":
            col = await self.collection()
            add(collection_href(self.user_id, col.id), await collection_props(self.pool, self.device, col))
            if depth:
                for item in await storage.resources(self.pool, col, content=data):
                    add(object_href(self.user_id, col.id, item.name), object_props(item, data))
        else:
            col = await self.collection()
            add(object_href(self.user_id, col.id, self.name), object_props(await self.resource(col), data))
        return _xml_response(answer)

    async def report(self) -> Response:
        root = await _xml_body(self.request)
        if root is None:
            raise Fail(400, message="a report needs a body")
        if self.kind != "collection" or root.tag not in (c("calendar-query"), c("calendar-multiget"), d("sync-collection")):
            raise Fail(403, "supported-report")
        col = await self.collection()
        wanted, _ = _wanted(root)
        data = wanted is None or c("calendar-data") in wanted
        answer = el(d("multistatus"))
        if root.tag == c("calendar-multiget"):
            await self._multiget(col, root, wanted, data, answer)
        elif root.tag == c("calendar-query"):
            for item in await self._query(col, root):
                answer.append(_response(object_href(self.user_id, col.id, item.name), object_props(item, data), wanted))
        else:
            await self._sync(col, root, wanted, data, answer)
        return _xml_response(answer)

    async def _multiget(self, col, root, wanted, data, answer) -> None:
        hrefs = [(e.text or "").strip() for e in root.findall(d("href"))]
        if len(hrefs) > MAX_HREFS:
            raise Fail(403, "number-of-matches-within-limits")
        prefix = collection_href(self.user_id, col.id)
        asked: dict[str, str] = {}
        for href in hrefs:
            path = unquote(urlsplit(href).path)
            if path.startswith(prefix) and _NAME.match(path[len(prefix) :]):
                asked[href] = path[len(prefix) :]
        found = {r.name: r for r in await storage.resources(self.pool, col, names=list(asked.values()), content=True)}
        for href in hrefs:
            item = found.get(asked.get(href, ""))
            answer.append(_gone(href) if item is None else _response(href, object_props(item, data), wanted))

    async def _query(self, col, root) -> list[storage.Resource]:
        calendar = root.find(f"{c('filter')}/{c('comp-filter')}")
        if calendar is None or calendar.get("name") != "VCALENDAR":
            raise Fail(403, f"{CAL} valid-filter")
        found = await storage.resources(self.pool, col, content=True)
        for component in calendar:
            if component.tag != c("comp-filter"):
                raise Fail(403, f"{CAL} supported-filter")
            absent = component.find(c("is-not-defined")) is not None
            if component.get("name") != "VEVENT":
                found = found if absent else []
                continue
            if absent:
                return []
            for condition in component:
                if condition.tag == c("time-range"):
                    start, end = _range(condition)
                    found = [r for r in found if storage.overlaps(r.events, start, end)]
                elif condition.tag == c("prop-filter"):
                    found = [r for r in found if _property_matches(r.data, condition)]
                else:
                    raise Fail(403, f"{CAL} supported-filter")
        return found

    async def _sync(self, col, root, wanted, data, answer) -> None:
        if col.calendar is None:
            raise Fail(403, "supported-report")
        token = (root.findtext(d("sync-token")) or "").strip()
        since = 0
        if token:
            match = re.fullmatch(re.escape(f"{SYNC_PREFIX}{col.id}:") + r"(\d{1,18})", token)
            if not match:
                raise Fail(403, "valid-sync-token")
            since = int(match.group(1))
        text = (root.findtext(f"{d('limit')}/{d('nresults')}") or "").strip()
        limit = max(int(text), 1) if text.isdigit() else None
        try:
            changed, reached, cut = await storage.changes(self.pool, col, since, limit)
        except ValueError:
            raise Fail(403, "valid-sync-token") from None
        found = {}
        if data:
            names = [name for name, etag in changed if etag]
            found = {r.name: r for r in await storage.resources(self.pool, col, names=names, content=True)}
        for name, etag in changed:
            href = object_href(self.user_id, col.id, name)
            if etag is None:
                answer.append(_gone(href))
            else:
                item = found.get(name) or storage.Resource(name, etag)
                answer.append(_response(href, object_props(item, data), wanted))
        if cut:
            answer.append(_gone(collection_href(self.user_id, col.id), "HTTP/1.1 507 Insufficient Storage"))
        answer.append(el(d("sync-token"), f"{SYNC_PREFIX}{col.id}:{reached}"))

    async def get(self) -> Response:
        if self.kind != "object":
            raise Fail(405)
        item = await self.resource(await self.collection())
        return Response(
            item.data.encode(),
            media_type="text/calendar; charset=utf-8",
            headers={"ETag": item.etag, "Cache-Control": "private, no-cache"},
        )

    async def put(self) -> Response:
        if self.kind != "object":
            raise Fail(405)
        col = await self.collection()
        if not col.writable:
            raise Fail(403, "need-privileges", "this calendar is read-only")
        content = await _body(self.request, MAX_OBJECT, f"{CAL} max-resource-size")
        media = self.request.headers.get("content-type", "text/calendar").split(";")[0].strip().lower()
        if media != "text/calendar":
            raise Fail(415, f"{CAL} supported-calendar-data")
        try:
            text = content.decode("utf-8")
        except UnicodeError:
            raise Fail(403, f"{CAL} valid-calendar-data", "the object must be UTF-8") from None
        exact = not text.startswith("\ufeff")
        text = text.lstrip("\ufeff")
        try:
            received = objects.parse(text)
        except objects.Refused as exc:
            raise Fail(403, f"{CAL} {exc.condition}", str(exc)) from None
        created, etag = await storage.put(
            self.pool, self.device, col, self.name, text, received,
            self.request.headers.get("if-match"), self.request.headers.get("if-none-match"),
        )  # fmt: skip
        # The tag only when what will be served is byte for byte what came.
        return Response(status_code=201 if created else 204, headers={"ETag": etag} if exact else {})

    async def delete(self) -> Response:
        if self.kind != "object":
            raise Fail(403, message="calendars are created and deleted in cerebro")
        await storage.delete(self.pool, await self.collection(), self.name, self.request.headers.get("if-match"))
        return Response(status_code=204)

    async def proppatch(self) -> Response:
        root = await _xml_body(self.request)
        if self.kind == "collection":
            await self.collection()
        names = [] if root is None else [p.tag for prop in root.iter(d("prop")) for p in prop][:100]
        href = self.request.url.path
        response = el(
            d("response"), None, el(d("href"), href),
            el(d("propstat"), None, el(d("prop"), None, *[el(n) for n in names]), el(d("status"), "HTTP/1.1 403 Forbidden")),
        )  # fmt: skip
        return _xml_response(el(d("multistatus"), None, response))


def _range(element: ET.Element) -> tuple[datetime, datetime]:
    def moment(name: str, default: datetime) -> datetime:
        text = element.get(name)
        if text is None:
            return default
        try:
            value = datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except ValueError:
            raise Fail(403, f"{CAL} valid-filter") from None
        return min(max(value, datetime(1900, 1, 1, tzinfo=UTC)), datetime(2200, 12, 31, tzinfo=UTC))

    start = moment("start", datetime(1900, 1, 1, tzinfo=UTC))
    end = moment("end", datetime(2200, 12, 31, tzinfo=UTC))
    if end <= start:
        raise Fail(403, f"{CAL} valid-filter")
    return start, end


def _property_matches(data: str, condition: ET.Element) -> bool:
    name = condition.get("name", "").upper()
    values = [
        str(v)
        for component in Calendar.from_ical(data).walk("VEVENT")
        for v in [component.get(name)]
        if v is not None
    ]
    if condition.find(c("is-not-defined")) is not None:
        return not values
    match = condition.find(c("text-match"))
    if match is None:
        if len(condition):
            raise Fail(403, f"{CAL} supported-filter")
        return bool(values)
    needle = (match.text or "").casefold()
    found = any(needle in value.casefold() for value in values)
    return found != (match.get("negate-condition") == "yes") and bool(values)


# --------------------------------------------------------------------------- routes


def register(app: FastAPI, settings: Settings) -> None:
    async def handle(request: Request) -> Response:
        pool: asyncpg.Pool = request.app.state.pool
        method = request.method
        if method == "OPTIONS":
            return Response(status_code=200, headers={"DAV": DAV_HEADER, "Allow": ALLOW})
        try:
            device = await auth.authenticate(request, pool, settings)
        except auth.Rejected as exc:
            headers = {"DAV": DAV_HEADER}
            if exc.status == 401:
                headers["WWW-Authenticate"] = 'Basic realm="cerebro", charset="UTF-8"'
            if exc.retry_after:
                headers["Retry-After"] = str(exc.retry_after)
            return Response(status_code=exc.status, headers=headers)
        segments = [s for s in request.path_params.get("path", "").split("/") if s]
        try:
            handler = Handler(request, pool, device, segments)
            action = {
                "PROPFIND": handler.propfind,
                "REPORT": handler.report,
                "GET": handler.get,
                "HEAD": handler.get,
                "PUT": handler.put,
                "DELETE": handler.delete,
                "PROPPATCH": handler.proppatch,
            }.get(method)
            if action is None:
                raise Fail(403, message="not supported")
            return await action()
        except Fail as exc:
            return _error(exc)
        except storage.NotFound:
            return _error(Fail(404))
        except storage.PreconditionFailed:
            return _error(Fail(412))
        except storage.Forbidden as exc:
            return _error(Fail(403, exc.condition, str(exc)))
        except storage.UidConflict as exc:
            href = el(d("href"), object_href(device.principal.user_id, exc.calendar_id, exc.name))
            return _error(Fail(409, f"{CAL} no-uid-conflict", str(exc), href))

    async def well_known(request: Request) -> Response:
        return Response(status_code=301, headers={"Location": ROOT, "Cache-Control": "no-cache"})

    app.router.add_route("/dav", handle, methods=METHODS, include_in_schema=False)
    app.router.add_route("/dav/{path:path}", handle, methods=METHODS, include_in_schema=False)
    app.router.add_route("/.well-known/caldav", well_known, methods=METHODS, include_in_schema=False)
