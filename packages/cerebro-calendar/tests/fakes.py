"""Fake providers. Nothing here reaches the network: Google and Graph answer through an httpx mock
transport, and the CalDAV server through the fetcher's own test seam."""

from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape

import httpx

from tests.helpers import Remote, answer


def stamp(offset_seconds: int = 0) -> str:
    return (datetime.now(UTC) + timedelta(seconds=offset_seconds)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def reply(status: int, data=None) -> httpx.Response:
    return httpx.Response(status, json=data) if data is not None else httpx.Response(status)


class Fake:
    """Token endpoint and request log shared by the HTTP providers."""

    account = "person@example.com"

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_posts: list[dict[str, str]] = []
        self.fail: set[str] = set()  # "token", "list", "page2", "write"
        self.refresh_revoked = False

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def token(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.token_posts.append(form)
        if "token" in self.fail or (self.refresh_revoked and form["grant_type"] == "refresh_token"):
            return reply(400, {"error": "invalid_grant", "error_description": "SECRET-ECHO " + str(form)})
        claims = base64.urlsafe_b64encode(json.dumps({"preferred_username": self.account}).encode()).decode()
        return reply(
            200,
            {
                "access_token": "access-" + uuid.uuid4().hex,
                "refresh_token": "refresh-" + uuid.uuid4().hex,
                "expires_in": 3600,
                "scope": "https://www.googleapis.com/auth/calendar.events "
                "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
                "id_token": f"x.{claims}.y",
            },
        )

    def writes(self) -> list[httpx.Request]:
        """The requests that changed something at the provider."""
        return [
            r for r in self.requests
            if r.method in ("POST", "PATCH", "DELETE", "PUT") and r.url.host not in ("oauth2.googleapis.com", "login.microsoftonline.com")
        ]  # fmt: skip


class Google(Fake):
    """Events with a change counter: a sync token is the counter at the time of the listing."""

    def __init__(self) -> None:
        super().__init__()
        self.events: dict[str, dict] = {}
        self.changes: dict[str, int] = {}
        self.version = 0
        self.expired = False
        self.page_size = 100

    def put(self, event_id: str, title: str = "Remote", start: str = "2027-03-02T09:00:00Z", *, updated: str | None = None, **fields):
        self.version += 1
        end = (datetime.fromisoformat(start) + timedelta(hours=1)).isoformat() if "T" in start else None
        data = {
            "id": event_id,
            "iCalUID": f"{event_id}@google.com",
            "status": "confirmed",
            "etag": f'"{self.version}"',
            "updated": updated or stamp(),
            "summary": title,
            "organizer": {"self": True},
            "start": {"dateTime": start, "timeZone": "Europe/Madrid"} if end else {"date": start},
            "end": {"dateTime": end, "timeZone": "Europe/Madrid"}
            if end
            else {"date": str(datetime.fromisoformat(start).date() + timedelta(days=1))},
            **fields,
        }
        self.events[event_id] = data
        self.changes[event_id] = self.version
        return data

    def cancel(self, event_id: str, *, updated: str | None = None) -> None:
        self.version += 1
        self.events[event_id] = {"id": event_id, "status": "cancelled", "updated": updated or stamp(), "etag": f'"{self.version}"'}
        self.changes[event_id] = self.version

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = request.url
        if url.host == "oauth2.googleapis.com":
            return reply(200) if url.path == "/revoke" else self.token(request)
        assert url.host == "www.googleapis.com" and request.headers["authorization"].startswith("Bearer access-")
        path = url.path.removeprefix("/calendar/v3")
        if path == "/users/me/calendarList":
            return reply(200, {"items": [
                {"id": "primary@example.com", "summary": "Mine", "accessRole": "owner", "backgroundColor": "#AA0000"},
                {"id": "holidays", "summary": "Holidays", "accessRole": "reader"},
            ]})  # fmt: skip
        if path == "/users/me/calendarList/primary":
            return reply(200, {"id": self.account})
        match = re.fullmatch(r"/calendars/([^/]+)/events(?:/([^/]+))?", path)
        assert match, path
        event_id = match.group(2)
        if event_id is None and request.method == "GET":
            return self.listing(url)
        if "write" in self.fail:
            return reply(500)
        if request.method == "POST":
            body = json.loads(request.content)
            if body["id"] in self.events:
                return reply(409)
            self.version += 1
            data = {**body, "iCalUID": f"{body['id']}@google.com", "status": "confirmed", "etag": f'"{self.version}"',
                    "updated": stamp(), "organizer": {"self": True}}  # fmt: skip
            self.events[body["id"]] = data
            self.changes[body["id"]] = self.version
            return reply(200, data)
        data = self.events.get(event_id)
        if data is None or data["status"] == "cancelled":
            return reply(410)
        if request.method == "GET":
            return reply(200, data)
        if request.headers.get("if-match") not in (None, data["etag"]):
            return reply(412)
        if request.method == "DELETE":
            self.cancel(event_id)
            return reply(204)
        self.version += 1
        data.update(json.loads(request.content))
        data.update(etag=f'"{self.version}"', updated=stamp())
        self.changes[event_id] = self.version
        return reply(200, data)

    def listing(self, url: httpx.URL) -> httpx.Response:
        if "list" in self.fail:
            return reply(500)
        token, page = url.params.get("syncToken"), int(url.params.get("pageToken") or 0)
        if token and self.expired:
            self.expired = False
            return reply(410)
        if page and "page2" in self.fail:
            return reply(500)
        found = [
            data for event_id, data in self.events.items()
            if (self.changes[event_id] > int(token) if token else data["status"] != "cancelled")
        ]  # fmt: skip
        result = {"timeZone": "Europe/Madrid", "items": found[page : page + self.page_size]}
        if page + self.page_size < len(found):
            result["nextPageToken"] = str(page + self.page_size)
        else:
            result["nextSyncToken"] = str(self.version)
        return reply(200, result)


class Graph(Fake):
    def __init__(self) -> None:
        super().__init__()
        self.events: dict[str, dict] = {}
        self.exceptions: dict[str, tuple[list, list]] = {}
        self.version = 0

    def put(self, event_id: str, title: str = "Remote", start: str = "2027-03-02T09:00:00", **fields):
        self.version += 1
        end = (datetime.fromisoformat(start) + timedelta(hours=1)).isoformat()
        data = {
            "id": event_id, "iCalUId": f"uid-{event_id}", "type": "singleInstance", "subject": title,
            "@odata.etag": f'W/"{self.version}"', "lastModifiedDateTime": stamp(), "isOrganizer": True,
            "start": {"dateTime": start + ".0000000", "timeZone": "UTC"},
            "end": {"dateTime": end + ".0000000", "timeZone": "UTC"},
            "originalStartTimeZone": "Romance Standard Time", "body": {"contentType": "text", "content": ""},
            **fields,
        }  # fmt: skip
        self.events[event_id] = data
        return data

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = request.url
        if url.host == "login.microsoftonline.com":
            return self.token(request)
        assert url.host == "graph.microsoft.com"
        path = url.path.removeprefix("/v1.0")
        if path == "/me/calendars":
            return reply(200, {"value": [{"id": "cal1", "name": "Calendar", "canEdit": True, "hexColor": ""}]})
        if path == "/me/calendars/cal1/events" and request.method == "GET":
            if "list" in self.fail:
                return reply(500)
            if url.params.get("$skip"):
                return reply(500) if "page2" in self.fail else reply(200, {"value": list(self.events.values())[1:]})
            found = list(self.events.values())
            if len(found) > 1:
                return reply(200, {"value": found[:1], "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/calendars/cal1/events?$skip=1"})
            return reply(200, {"value": found})
        if path == "/me/calendars/cal1/events":
            body = json.loads(request.content)
            data = self.put("new" + uuid.uuid4().hex[:8], body["subject"])
            data.update(body)
            return reply(201, data)
        event_id = unquote(path.removeprefix("/me/events/"))
        data = self.events.get(event_id)
        if data is None:
            return reply(404)
        if request.method == "GET":
            exceptions, cancelled = self.exceptions.get(event_id, ([], []))
            return reply(200, {**data, "exceptionOccurrences": exceptions, "cancelledOccurrences": cancelled})
        if request.method == "DELETE":
            del self.events[event_id]
            return reply(204)
        self.version += 1
        data.update(json.loads(request.content))
        data.update({"@odata.etag": f'W/"{self.version}"', "lastModifiedDateTime": stamp()})
        return reply(200, data)


def resource(uid: str, title: str = "Remote", extra: str = "", when: str = "20270302T090000Z", modified: str | None = None) -> str:
    modified = modified or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\nBEGIN:VEVENT\r\n"
        f"UID:{uid}\r\nDTSTAMP:{modified}\r\nLAST-MODIFIED:{modified}\r\nSUMMARY:{title}\r\nDTSTART:{when}\r\n"
        f"DURATION:PT1H\r\n{extra}END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


class Dav(Remote):
    """A CalDAV server at dav.example.com whose calendar home lives on p1.example.com, as iCloud does."""

    HOME = "https://p1.example.com/123/calendars/"
    CALENDAR = "/123/calendars/work/"

    def __init__(self) -> None:
        super().__init__()
        self.resources: dict[str, tuple[str, int]] = {}  # path -> (data, version)
        self.log: list[tuple[int, str]] = []  # (version, path) of changes and deletions
        self.version = 0
        self.password = "app-password-1234"
        self.sync = True
        self.fail: set[str] = set()

    def put(self, name: str, data: str) -> None:
        self.version += 1
        path = self.CALENDAR + name
        self.resources[path] = (data, self.version)
        self.log.append((self.version, path))

    def remove(self, name: str) -> None:
        self.version += 1
        del self.resources[self.CALENDAR + name]
        self.log.append((self.version, self.CALENDAR + name))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.headers["host"], request.url.path
        expected = "Basic " + base64.b64encode(f"me@example.com:{self.password}".encode()).decode()
        if request.headers.get("authorization") != expected:
            return answer(401)
        body = request.content.decode()
        if request.method == "PROPFIND":
            if "current-user-principal" in body:
                return self.multi("/", "<d:current-user-principal><d:href>/123/principal/</d:href></d:current-user-principal>")
            if "calendar-home-set" in body:
                return self.multi(path, f"<c:calendar-home-set><d:href>{self.HOME}</d:href></c:calendar-home-set>")
            assert host == "p1.example.com"
            if "calendar-color" in body:
                kind = "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype><d:displayname>Work</d:displayname>"
                return self.multi(self.CALENDAR, kind + "<a:calendar-color>#00FF00FF</a:calendar-color>")
            return self.xml("".join(self.response(p, self.etag(v)) for p, (_, v) in self.resources.items()))
        if request.method == "REPORT" and "sync-collection" in body:
            if not self.sync:
                return answer(403)
            if "list" in self.fail:
                return answer(500)
            token = re.search(r"<d:sync-token>(.*?)</d:sync-token>", body).group(1)
            since = int(token.rsplit("/", 1)[-1]) if token else 0
            changed = {p for v, p in self.log if v > since}
            parts = [self.response(p, self.etag(self.resources[p][1])) for p in changed if p in self.resources]
            if token:
                parts += [
                    f"<d:response><d:href>{p}</d:href><d:status>HTTP/1.1 404 Not Found</d:status></d:response>"
                    for p in changed if p not in self.resources
                ]  # fmt: skip
            return self.xml("".join(parts) + f"<d:sync-token>http://t/{self.version}</d:sync-token>")
        if request.method == "REPORT":
            if "multiget" in self.fail:
                return answer(500)
            wanted = re.findall(r"<d:href>(.*?)</d:href>", body)
            return self.xml("".join(
                self.response(p, self.etag(self.resources[p][1]) + f"<c:calendar-data>{escape(self.resources[p][0])}</c:calendar-data>")
                for p in wanted if p in self.resources
            ))  # fmt: skip
        name = path.rsplit("/", 1)[-1]
        held = self.resources.get(path)
        if request.headers.get("if-none-match") == "*" and held:
            return answer(412)
        if "if-match" in request.headers and (held is None or request.headers["if-match"] != f'"{held[1]}"'):
            return answer(412)
        if request.method == "DELETE":
            self.remove(name)
            return answer(204)
        assert request.method == "PUT"
        self.put(name, body)
        return answer(201)  # no ETag, as some servers

    @staticmethod
    def etag(version: int) -> str:
        return f'<d:getetag>"{version}"</d:getetag>'

    @staticmethod
    def response(href: str, props: str) -> str:
        return f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>{props}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"

    def multi(self, href: str, props: str) -> httpx.Response:
        return self.xml(self.response(href, props))

    @staticmethod
    def xml(content: str) -> httpx.Response:
        text = f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">{content}</d:multistatus>'
        return answer(207, text.encode())

    def text(self, name: str) -> str:
        return self.resources[self.CALENDAR + name][0]


def state_of(url: str) -> str:
    return parse_qs(urlsplit(url).query)["state"][0]
