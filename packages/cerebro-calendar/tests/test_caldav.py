"""The CalDAV server, against a real HTTP server: with the `caldav` client library as an app would
use it, and with raw requests for what the protocol requires."""

from __future__ import annotations

import threading
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime

import httpx
import pytest
import uvicorn
from cerebro_calendar.api import create_app
from cerebro_calendar.dav import auth as dav_auth

from tests.helpers import ROOT, person, planner_data, revoke, sql

caldav = pytest.importorskip("caldav")

D, C = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
XML = {"Content-Type": "application/xml; charset=utf-8"}
TEXT = {"Content-Type": "text/calendar; charset=utf-8"}


@pytest.fixture(scope="module")
def server():
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=0, log_level="warning", lifespan="on")
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    for _ in range(200):
        if running.started:
            break
        time.sleep(0.05)
    assert running.started
    yield f"http://127.0.0.1:{running.servers[0].sockets[0].getsockname()[1]}"
    running.should_exit = True
    thread.join(10)


@pytest.fixture(autouse=True)
def _no_throttle():
    dav_auth.throttle.clear()


class Person:
    """A user with a REST token and one device."""

    def __init__(self, server: str, include_dates: bool = False) -> None:
        self.headers, self.id = person()
        self.name = sql("SELECT name FROM cerebro_auth.users WHERE id = $1", self.id, fetch=True)[0]["name"]
        self.password = uuid.uuid4().hex
        sql(
            "INSERT INTO cerebro_auth.app_passwords (user_id, name, password_hash, include_dates) VALUES ($1, 'phone', $2, $3)",
            self.id,
            dav_auth.hash_password(self.password),
            include_dates,
        )
        self.api = httpx.Client(base_url=server, headers=self.headers)
        self.dav = httpx.Client(base_url=server, auth=(self.name, self.password))
        self.server = server
        self.home = f"/dav/calendars/{self.id}/"

    def calendar_id(self) -> str:
        return self.api.get("/calendars").json()["items"][0]["id"]

    def collection(self) -> str:
        return f"{self.home}{self.calendar_id()}/"

    def library(self) -> caldav.DAVClient:
        return caldav.DAVClient(url=f"{self.server}/dav/", username=self.name, password=self.password)

    def event(self, **body) -> dict:
        response = self.api.post("/events", json={"title": "Meeting", "start": "2027-03-01T10:00", **body})
        assert response.status_code == 201, response.text
        return response.json()

    def put(self, name: str, body: str, **headers) -> httpx.Response:
        return self.dav.put(self.collection() + name, content=body.encode(), headers={**TEXT, **headers})

    def items(self, start="2027-03-01", end="2027-03-31") -> list[dict]:
        return self.api.get("/items", params={"start": start, "end": end}).json()["items"]


def ics(*components: str) -> str:
    body = "".join(f"BEGIN:VEVENT\r\n{c.strip()}\r\nEND:VEVENT\r\n" for c in components)
    text = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n{body}END:VCALENDAR\r\n"
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def vevent(uid: str, *lines: str, start: str = "20270301T100000Z", summary: str = "From the phone") -> str:
    return "\n".join([f"UID:{uid}", "DTSTAMP:20270101T000000Z", f"DTSTART:{start}", f"SUMMARY:{summary}", *lines])


def parts(response: httpx.Response) -> dict[str, ET.Element]:
    assert response.status_code == 207, response.text
    return {r.findtext(f"{D}href"): r for r in ET.fromstring(response.content).findall(f"{D}response")}


def sync(who: Person, token: str = "", collection: str | None = None, extra: str = "") -> tuple[dict, str]:
    body = (
        f'<d:sync-collection xmlns:d="DAV:"><d:sync-token>{token}</d:sync-token><d:sync-level>1</d:sync-level>'
        f"{extra}<d:prop><d:getetag/></d:prop></d:sync-collection>"
    )
    response = who.dav.request("REPORT", collection or who.collection(), content=body, headers={**XML, "Depth": "0"})
    assert response.status_code == 207, response.text
    return parts(response), ET.fromstring(response.content).findtext(f"{D}sync-token")


# --------------------------------------------------------------------------- the client library


def test_a_client_discovers_lists_creates_updates_and_deletes(server):
    me = Person(server)
    work = me.api.post("/calendars", json={"name": "Work"}).json()
    existing = me.event(title="Made in the portal", timezone="Europe/Madrid", reminder_minutes=[15])

    principal = me.library().principal()
    assert str(principal.url).endswith(f"/dav/principals/{me.id}/")
    calendars = {c.get_display_name(): c for c in principal.calendars()} if hasattr(caldav.Calendar, "get_display_name") else {
        c.name: c for c in principal.calendars()
    }
    assert set(calendars) == {"My events", "Work"}
    mine = calendars["My events"]

    [found] = mine.events()
    component = found.icalendar_component
    assert str(component["SUMMARY"]) == "Made in the portal"
    assert component["DTSTART"].params["TZID"] == "Europe/Madrid"
    assert component.walk("VALARM")[0]["TRIGGER"].dt.total_seconds() == -900

    created = mine.save_event(ics(vevent("phone-1@test", "DTEND:20270302T110000Z", start="20270302T100000Z")))
    assert {i["title"] for i in me.items()} == {"Made in the portal", "From the phone"}

    created.load()
    created.icalendar_component["SUMMARY"] = "Renamed on the phone"
    created.save()
    assert "Renamed on the phone" in {i["title"] for i in me.items()}

    assert str(mine.event_by_uid("phone-1@test").icalendar_component["SUMMARY"]) == "Renamed on the phone"
    in_range = mine.search(start=datetime(2027, 3, 2, tzinfo=UTC), end=datetime(2027, 3, 3, tzinfo=UTC), event=True)
    assert [str(e.icalendar_component["SUMMARY"]) for e in in_range] == ["Renamed on the phone"]

    created.delete()
    assert {i["title"] for i in me.items()} == {"Made in the portal"}

    # A change made in cerebro reaches the app.
    me.api.patch(f"/events/{existing['id']}", json={"title": "Moved", "calendar_id": work["id"]})
    assert mine.events() == []
    assert [str(e.icalendar_component["SUMMARY"]) for e in calendars["Work"].events()] == ["Moved"]


def test_a_client_synchronizes_incrementally(server):
    me = Person(server)
    first = me.event(title="One")
    [mine] = me.library().principal().calendars()
    initial = mine.objects_by_sync_token()
    assert len(list(initial)) == 1

    second = me.event(title="Two")
    me.api.patch(f"/events/{first['id']}", json={"title": "One, changed"})
    changed = mine.objects_by_sync_token(initial.sync_token, load_objects=True)
    assert {str(o.icalendar_component["SUMMARY"]) for o in changed} == {"One, changed", "Two"}
    assert mine.objects_by_sync_token(changed.sync_token).objects in ([], list())

    me.api.delete(f"/events/{second['id']}")
    responses, _ = sync(me, changed.sync_token)
    [(href, gone)] = responses.items()
    assert gone.findtext(f"{D}status") == "HTTP/1.1 404 Not Found"
    assert href in {str(o.url.path) for o in changed}


# --------------------------------------------------------------------------- permissions


def test_only_the_app_password_of_the_person_opens_their_calendars(server):
    me, other = Person(server), Person(server)
    me.event(title="Private")
    collection = me.collection()
    responses, _ = sync(me)
    [href] = responses

    anonymous = httpx.Client(base_url=server)
    response = anonymous.request("PROPFIND", "/dav/")
    assert response.status_code == 401 and response.headers["www-authenticate"].startswith("Basic")
    assert anonymous.request("PROPFIND", collection, auth=(me.name, "wrong")).status_code == 401
    assert anonymous.request("PROPFIND", collection, auth=(other.name, me.password)).status_code == 401
    assert anonymous.request("PROPFIND", collection, headers=me.headers).status_code == 401
    assert anonymous.request("PROPFIND", collection, headers=ROOT).status_code == 401
    assert anonymous.request("PROPFIND", collection, auth=("root", ROOT["Authorization"].split()[1])).status_code == 401

    for path in (collection, f"/dav/principals/{me.id}/", me.home, href):
        assert other.dav.request("PROPFIND", path).status_code == 404, path
    assert other.dav.get(href).status_code == 404
    assert other.dav.delete(href).status_code == 404
    assert other.dav.put(href, content=ics(vevent("x@test")), headers=TEXT).status_code == 404
    # Their own home, someone else's calendar id.
    sneaky = f"{other.home}{me.calendar_id()}/"
    assert other.dav.request("PROPFIND", sneaky).status_code == 404
    body = (
        '<c:calendar-multiget xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        f"<d:prop><c:calendar-data/></d:prop><d:href>{href}</d:href></c:calendar-multiget>"
    )
    found = parts(other.dav.request("REPORT", other.collection(), content=body, headers=XML))
    assert found[href].findtext(f"{D}status") == "HTTP/1.1 404 Not Found"
    assert "Private" not in other.dav.request("REPORT", other.collection(), content=body, headers=XML).text
    assert me.dav.get(href).status_code == 200

    # The app password is not a token.
    bearer = {"Authorization": f"Bearer {me.password}"}
    assert anonymous.get("/calendars", headers=bearer).status_code == 401


def test_a_revoked_password_or_user_and_the_module(server):
    me = Person(server)
    path = f"/dav/principals/{me.id}/"
    assert me.dav.request("PROPFIND", path).status_code == 207
    used = sql("SELECT last_used_at FROM cerebro_auth.app_passwords WHERE user_id = $1", me.id, fetch=True)
    assert used[0]["last_used_at"] is not None
    sql("UPDATE cerebro_auth.app_passwords SET revoked_at = now() WHERE user_id = $1", me.id)
    assert me.dav.request("PROPFIND", path).status_code == 401

    gone = Person(server)
    revoke(gone.id)
    assert gone.dav.request("PROPFIND", f"/dav/principals/{gone.id}/").status_code == 401


def test_wrong_passwords_are_throttled_but_a_stale_device_is_not(server):
    me = Person(server)
    path = f"/dav/principals/{me.id}/"
    for _ in range(12):  # the same old password, again and again
        assert httpx.request("PROPFIND", server + path, auth=(me.name, "old-password")).status_code == 401
    assert me.dav.request("PROPFIND", path).status_code == 207
    for attempt in range(5):  # guesses
        assert httpx.request("PROPFIND", server + path, auth=(me.name, f"guess-{attempt}")).status_code == 401
    blocked = me.dav.request("PROPFIND", path)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


# --------------------------------------------------------------------------- data is not lost

RICH = vevent(
    "rich@test",
    "DTEND:20270301T110000Z",
    "CATEGORIES:Family",
    "URL:https://example.org/x",
    "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC",
    "ATTENDEE;CN=Ana:mailto:ana@example.org",
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "DESCRIPTION:x",
    "TRIGGER:-PT10M",
    "END:VALARM",
    "BEGIN:VALARM",
    "ACTION:AUDIO",
    "TRIGGER;VALUE=DATE-TIME:20270301T080000Z",
    "END:VALARM",
)


def test_what_cerebro_does_not_model_is_kept(server):
    me = Person(server)
    body = ics(RICH)
    created = me.put("rich.ics", body, **{"If-None-Match": "*"})
    assert created.status_code == 201, created.text
    served = me.dav.get(me.collection() + "rich.ics")
    assert served.content == body.encode() and served.headers["etag"] == created.headers["etag"]

    [item] = me.items()
    changed = me.api.patch(f"/events/{item['id']}", json={"title": "Edited here", "reminder_minutes": [30]})
    assert changed.status_code == 200, changed.text
    again = me.dav.get(me.collection() + "rich.ics")
    assert again.headers["etag"] != created.headers["etag"]
    text = again.text.replace("\r\n ", "")
    for kept in ("CATEGORIES:Family", "URL:https://example.org/x", "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR", "ATTENDEE;CN=Ana",
                 "ACTION:AUDIO", "20270301T080000Z", "SUMMARY:Edited here", "TRIGGER:-PT30M", "UID:rich@test"):  # fmt: skip
        assert kept in text, kept
    assert "-PT10M" not in text


@pytest.mark.parametrize(
    "component",
    [
        vevent("a@test", "RDATE:20270305T100000Z"),
        vevent("b@test", "RRULE:FREQ=HOURLY"),
        vevent("c@test", start="20270301T100000"),  # floating
        vevent("d@test", "DTEND:20270228T100000Z"),
        vevent("e@test", summary="x" * 501),
        vevent("f@test", "DTEND:20290301T100000Z"),
        vevent("g@test", "RECURRENCE-ID;RANGE=THISANDFUTURE:20270301T100000Z"),
        vevent("h@test") + "\nEND:VEVENT\nBEGIN:VEVENT\n" + vevent("other@test"),
        "UID:i@test\nSUMMARY:no start",
    ],
)
def test_what_cannot_be_kept_faithfully_is_refused(server, component):
    me = Person(server)
    response = me.put("no.ics", ics(component))
    assert response.status_code == 403, response.text
    assert "<d:error" in response.text
    assert me.items() == [] and me.dav.get(me.collection() + "no.ics").status_code == 404


def test_other_components_sizes_and_xml_entities_are_refused(server):
    me = Person(server)
    todo = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\nUID:t\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"
    assert me.put("t.ics", todo).status_code == 403
    assert me.put("big.ics", ics(vevent("big@test", "X-PAD:" + "a" * 1_100_000))).status_code == 413
    bomb = '<!DOCTYPE d [<!ENTITY a "aaaa">]><d:propfind xmlns:d="DAV:"><d:prop><d:displayname>&a;</d:displayname></d:prop></d:propfind>'
    assert me.dav.request("PROPFIND", me.home, content=bomb, headers=XML).status_code == 400
    assert me.dav.request("PROPFIND", me.home, content=bomb.encode("utf-16"), headers=XML).status_code == 400
    assert me.dav.request("PROPFIND", me.home, content=b"x" * 1_100_000, headers=XML).status_code == 413
    assert me.dav.request("PROPFIND", me.home, headers={"Depth": "infinity"}).status_code == 403


# --------------------------------------------------------------------------- protocol


def test_discovery(server):
    me = Person(server)
    redirect = httpx.request("PROPFIND", f"{server}/.well-known/caldav")
    assert redirect.status_code == 301 and redirect.headers["location"] == "/dav/"
    options = httpx.options(f"{server}/dav/")
    assert "calendar-access" in options.headers["dav"]
    body = '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'
    found = parts(me.dav.request("PROPFIND", "/dav/", content=body, headers={**XML, "Depth": "0"}))
    assert found["/dav/"].findtext(f".//{D}current-user-principal/{D}href") == f"/dav/principals/{me.id}/"
    body = (
        '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-home-set/>'
        "<d:nothing/></d:prop></d:propfind>"
    )
    path = f"/dav/principals/{me.id}/"
    found = parts(me.dav.request("PROPFIND", path, content=body, headers={**XML, "Depth": "0"}))
    assert found[path].findtext(f".//{C}calendar-home-set/{D}href") == me.home
    assert "HTTP/1.1 404 Not Found" in [s.text for s in found[path].iter(f"{D}status")]


def test_etags_preconditions_and_uids(server):
    me = Person(server)
    url = me.collection() + "one.ics"
    body = ics(vevent("one@test"))
    assert me.put("one.ics", body, **{"If-Match": '"1"'}).status_code == 412
    etag = me.put("one.ics", body, **{"If-None-Match": "*"}).headers["etag"]
    assert me.put("one.ics", body, **{"If-None-Match": "*"}).status_code == 412
    assert me.put("one.ics", body, **{"If-Match": '"999999"'}).status_code == 412
    assert me.put("two.ics", body).status_code == 409  # that UID already has an address
    assert me.put("one.ics", ics(vevent("different@test"))).status_code == 409
    updated = me.put("one.ics", ics(vevent("one@test", summary="Again")), **{"If-Match": etag})
    assert updated.status_code == 204 and updated.headers["etag"] != etag
    assert me.dav.delete(url, headers={"If-Match": etag}).status_code == 412
    assert me.dav.delete(url, headers={"If-Match": updated.headers["etag"]}).status_code == 204
    assert me.dav.delete(url).status_code == 404
    # The address is free again.
    assert me.put("one.ics", body, **{"If-None-Match": "*"}).status_code == 201


def test_a_change_of_only_extras_changes_the_etag_and_the_token(server):
    me = Person(server)
    first = me.put("x.ics", ics(vevent("x@test", "CATEGORIES:A"))).headers["etag"]
    _, token = sync(me)
    second = me.put("x.ics", ics(vevent("x@test", "CATEGORIES:B"))).headers["etag"]
    responses, _ = sync(me, token)
    assert first != second and len(responses) == 1


def test_sync_tokens_limits_and_bad_tokens(server):
    me = Person(server)
    for number in range(3):
        me.event(title=f"e{number}")
    responses, token = sync(me, extra="<d:limit><d:nresults>2</d:nresults></d:limit>")
    statuses = [r.findtext(f"{D}status") for r in responses.values()]
    assert len(responses) == 3 and "HTTP/1.1 507 Insufficient Storage" in statuses
    rest, _ = sync(me, token)
    assert len(rest) == 1
    for bad in ("nonsense", f"urn:cerebro:sync:{uuid.uuid4()}:1", f"urn:cerebro:sync:{me.calendar_id()}:999999"):
        body = (
            f'<d:sync-collection xmlns:d="DAV:"><d:sync-token>{bad}</d:sync-token><d:sync-level>1</d:sync-level>'
            "<d:prop><d:getetag/></d:prop></d:sync-collection>"
        )
        response = me.dav.request("REPORT", me.collection(), content=body, headers=XML)
        assert response.status_code == 403 and "valid-sync-token" in response.text


# --------------------------------------------------------------------------- series, days, zones


def test_a_series_with_a_moved_and_a_deleted_occurrence(server):
    me = Person(server)
    series = vevent(
        "s@test", "DTEND;TZID=Europe/Madrid:20270301T110000", "RRULE:FREQ=WEEKLY;COUNT=4",
        "EXDATE;TZID=Europe/Madrid:20270315T100000", summary="Weekly",
    ).replace("DTSTART:20270301T100000Z", "DTSTART;TZID=Europe/Madrid:20270301T100000")  # fmt: skip
    moved = "\n".join([
        "UID:s@test", "DTSTAMP:20270101T000000Z", "RECURRENCE-ID;TZID=Europe/Madrid:20270308T100000",
        "DTSTART;TZID=Europe/Madrid:20270309T120000", "DTEND;TZID=Europe/Madrid:20270309T130000", "SUMMARY:Moved",
    ])  # fmt: skip
    body = ics(series, moved)
    assert me.put("s.ics", body).status_code == 201
    assert me.dav.get(me.collection() + "s.ics").content == body.encode()
    found = me.items("2027-03-01", "2027-03-31")
    assert [(i["title"], i["start"][:10]) for i in found] == [
        ("Weekly", "2027-03-01"), ("Moved", "2027-03-09"), ("Weekly", "2027-03-22"),
    ]  # fmt: skip
    # The portal does not edit it, and deletes it whole.
    assert not found[0]["editable"]
    assert me.api.patch(f"/events/{found[0]['id']}", json={"title": "No"}).status_code == 409
    _, token = sync(me)
    assert me.api.delete(f"/events/{found[1]['id']}").status_code == 200
    assert me.items() == []
    responses, _ = sync(me, token)
    assert [r.findtext(f"{D}status") for r in responses.values()] == ["HTTP/1.1 404 Not Found"]

    # Dropping the moved occurrence from the object removes it.
    assert me.put("s2.ics", body.replace("s@test", "s2@test")).status_code == 201
    assert me.put("s2.ics", ics(series.replace("s@test", "s2@test"))).status_code == 204
    assert [i["title"] for i in me.items()] == ["Weekly", "Weekly", "Weekly"]


def test_all_day_events(server):
    me = Person(server)
    body = ics("UID:d@test\nDTSTAMP:20270101T000000Z\nDTSTART;VALUE=DATE:20270305\nDTEND;VALUE=DATE:20270308\nSUMMARY:Trip")
    assert me.put("d.ics", body).status_code == 201
    [item] = me.items()
    assert item["all_day"] and (item["start"], item["end"]) == ("2027-03-05", "2027-03-07")
    me.api.patch(f"/events/{item['id']}", json={"start": "2027-03-10"})
    text = me.dav.get(me.collection() + "d.ics").text
    assert "DTSTART;VALUE=DATE:20270310" in text and "DTEND;VALUE=DATE:20270313" in text
    [mine] = me.library().principal().calendars()
    [found] = mine.events()
    assert found.icalendar_component["DTSTART"].dt == date(2027, 3, 10)


# --------------------------------------------------------------------------- read-only and dates


def test_read_only_and_connected_calendars(server):
    me = Person(server)
    imported = sql(
        "INSERT INTO cerebro_calendar.calendars (name, color, kind, created_by_user_id, source_url_enc) "
        "VALUES ('Holidays', '#000000', 'ics', $1, 'x') RETURNING id",
        me.id,
        fetch=True,
    )[0]["id"]
    path = f"{me.home}{imported}/"
    assert me.dav.put(path + "a.ics", content=ics(vevent("a@test")), headers=TEXT).status_code == 403
    body = '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-privilege-set/></d:prop></d:propfind>'
    found = parts(me.dav.request("PROPFIND", path, content=body, headers={**XML, "Depth": "0"}))
    names = {child.tag for p in found[path].iter(f"{D}privilege") for child in p}
    assert f"{D}read" in names and not names & {f"{D}write", f"{D}write-content", f"{D}bind", f"{D}unbind"}

    connection = sql(
        "INSERT INTO cerebro_calendar.connections (user_id, provider, account, credentials_enc) "
        "VALUES ($1, 'google', 'me@example.org', 'x') RETURNING id",
        me.id,
        fetch=True,
    )[0]["id"]
    connected = sql(
        "INSERT INTO cerebro_calendar.calendars (name, color, kind, created_by_user_id, connection_id, remote_id, "
        "sync_mode, remote_writable) VALUES ('Google', '#000000', 'google', $1, $2, 'r', 'two_way', true) RETURNING id",
        me.id,
        connection,
        fetch=True,
    )[0]["id"]
    path = f"{me.home}{connected}/"

    def put(name, component):
        return me.dav.put(path + name, content=ics(component), headers=TEXT)

    assert put("g.ics", vevent("g@test", "ATTENDEE:mailto:a@example.org")).status_code == 403
    moved = "UID:g@test\nDTSTAMP:20270101T000000Z\nRECURRENCE-ID:20270308T100000Z\nDTSTART:20270309T100000Z\nSUMMARY:x"
    series = vevent("g@test", "RRULE:FREQ=WEEKLY")
    assert put("g.ics", series + "\nEND:VEVENT\nBEGIN:VEVENT\n" + moved).status_code == 403
    assert put("g.ics", vevent("g@test")).status_code == 201

    def state():
        return sql(
            "SELECT uid, dirty, remote_id, remote_etag FROM cerebro_calendar.events WHERE calendar_id = $1", connected, fetch=True
        )

    [row] = state()
    assert row["dirty"]  # it goes to the provider
    etag = me.dav.get(path + "g.ics").headers["etag"]
    # The provider takes it under a UID of its own: same address, same UID for the app.
    sql("UPDATE cerebro_calendar.events SET uid = 'google-uid', remote_id = 'r1', dirty = false WHERE calendar_id = $1", connected)
    served = me.dav.get(path + "g.ics")
    assert served.headers["etag"] == etag and "UID:g@test" in served.text
    assert put("g.ics", vevent("g@test", summary="Changed on the phone")).status_code == 204
    assert state()[0]["dirty"] and state()[0]["uid"] == "google-uid"

    # With guests at the provider it is read-only, as in the API.
    sql("UPDATE cerebro_calendar.events SET read_only_reason = 'guests' WHERE calendar_id = $1", connected)
    assert put("g.ics", vevent("g@test", summary="No")).status_code == 403
    assert me.dav.delete(path + "g.ics").status_code == 403
    sql("UPDATE cerebro_calendar.events SET read_only_reason = NULL WHERE calendar_id = $1", connected)
    assert me.dav.delete(path + "g.ics").status_code == 204
    left = sql("SELECT remote_id FROM cerebro_calendar.deletions WHERE calendar_id = $1", connected, fetch=True)
    assert [r["remote_id"] for r in left] == ["r1"]  # deleted at the provider too


def test_tasks_and_project_dates_are_read_only_collections_per_device(server):
    me = Person(server, include_dates=True)
    planner_data(me.id, title="Ship it")
    sql("UPDATE cerebro_planner.tasks SET due_date = current_date WHERE owner_user_id = $1", me.id)
    calendars = {str(c.url).rstrip("/").rsplit("/", 1)[-1]: c for c in me.library().principal().calendars()}
    assert {"tasks", "project-dates"} <= set(calendars)
    [task] = calendars["tasks"].events()
    assert str(task.icalendar_component["SUMMARY"]).startswith("Ship it")
    path = f"{me.home}tasks/"
    assert me.dav.put(path + "x.ics", content=ics(vevent("x@test")), headers=TEXT).status_code == 403
    assert me.dav.delete(str(task.url.path)).status_code == 403
    assert not [k for k in calendars if "hook" in k]

    without = Person(server, include_dates=False)
    planner_data(without.id)
    assert len(without.library().principal().calendars()) == 1  # "My events", made on first use
    assert without.dav.request("PROPFIND", f"{without.home}tasks/").status_code == 404


def test_deleting_a_calendar_removes_its_collection(server):
    me = Person(server)
    other = me.api.post("/calendars", json={"name": "Temp"}).json()
    me.event(calendar_id=other["id"])
    assert me.api.delete(f"/calendars/{other['id']}").status_code == 200
    assert me.dav.request("PROPFIND", f"{me.home}{other['id']}/").status_code == 404
    assert sql("SELECT count(*) AS n FROM cerebro_calendar.dav_resources WHERE calendar_id = $1", uuid.UUID(other["id"]), fetch=True)[0]["n"] == 0


def test_the_password_auth_makes_is_the_one_checked_here():
    from cerebro_auth.account import generate_app_password, hash_app_password

    password = generate_app_password()
    assert dav_auth.hash_password(password) == hash_app_password(password)
    assert dav_auth.hash_password(password.replace("-", "").upper()) == hash_app_password(password)
