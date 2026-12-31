import asyncio
import gzip
import logging

import pytest
from cerebro_calendar import ics as ics_module
from cerebro_calendar.api import app
from cerebro_calendar.fetcher import FetchError, is_public, normalize_url
from fastapi.testclient import TestClient
from tests.helpers import Remote, answer, ics, items, person, sql, titles

SECRET = "private-AbCdEf0123456789"
URL = f"https://cal.example.com/{SECRET}/basic.ics"

MEETING = """
UID:one
SUMMARY:Imported meeting
LOCATION:Room 2
DTSTART;TZID=Romance Standard Time:20270301T100000
DTEND;TZID=Romance Standard Time:20270301T110000
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE;TZID=Romance Standard Time:20270308T100000
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER:-PT20M
END:VALARM
"""
MOVED = """
UID:one
SUMMARY:Moved meeting
RECURRENCE-ID;TZID=Romance Standard Time:20270315T100000
DTSTART;TZID=Europe/Madrid:20270316T120000
DTEND;TZID=Europe/Madrid:20270316T130000
"""
HOLIDAY = """
UID:two
SUMMARY:Holiday
DTSTART;VALUE=DATE:20270305
DTEND;VALUE=DATE:20270307
"""


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def remote(client):
    fake = Remote()
    app.state.syncer.fetcher = fake.fetcher()
    return fake


def subscribe(client, headers, url=URL) -> dict:
    resp = client.post("/calendars/import", headers=headers, json={"name": "Work", "url": url})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_imported_events_are_read_like_own_ones_and_read_only(client, remote):
    me, _ = person()
    remote.pages["cal.example.com/" + SECRET + "/basic.ics"] = ics(MEETING, MOVED, HOLIDAY)
    calendar = subscribe(client, me)
    assert calendar["sync_error"] is None and calendar["events"] == 3 and calendar["read_only"]
    assert calendar["source_host"] == "cal.example.com" and SECRET not in str(calendar)

    found = items(client, me, timezone="Europe/Madrid")
    assert [(i["title"], i["start"][:16]) for i in found] == [
        ("Imported meeting", "2027-03-01T10:00"),
        ("Holiday", "2027-03-05"),
        ("Moved meeting", "2027-03-16T12:00"),
        ("Imported meeting", "2027-03-22T10:00"),
    ]
    assert {i["source"] for i in found} == {"external"} and not any(i["editable"] for i in found)
    assert found[1]["end"] == "2027-03-06"
    assert titles(items(client, me, q="room")) == ["Imported meeting", "Imported meeting"]
    assert titles(items(client, me, calendar_id=calendar["id"], sources=["event"])) == []

    event = client.get(f"/events/{found[0]['id']}", headers=me).json()
    assert event["source"] == "external" and event["timezone"] == "Europe/Paris" and event["reminder_minutes"] == [20]
    assert client.patch(f"/events/{event['id']}", headers=me, json={"title": "x"}).status_code == 409
    assert client.delete(f"/events/{event['id']}", headers=me).status_code == 409
    body = {"title": "x", "start": "2027-03-01", "calendar_id": calendar["id"]}
    assert client.post("/events", headers=me, json=body).status_code == 409

    stranger, _ = person()
    assert items(client, stranger) == []
    assert client.get(f"/events/{event['id']}", headers=stranger).status_code == 404
    stored = sql("SELECT * FROM cerebro_calendar.calendars WHERE id = $1::uuid", calendar["id"], fetch=True)[0]
    assert SECRET not in str(dict(stored))


def test_a_refresh_keeps_ids_and_a_failure_keeps_events(client, remote):
    me, _ = person()
    page = "cal.example.com/" + SECRET + "/basic.ics"
    remote.pages[page] = ics(MEETING, HOLIDAY)
    calendar = subscribe(client, me)
    before = {i["title"]: i["id"] for i in items(client, me)}

    remote.pages[page] = ics(MEETING.replace("Imported meeting", "Renamed"))
    refreshed = client.post(f"/calendars/{calendar['id']}/sync", headers=me).json()
    assert refreshed["events"] == 1 and {i["title"]: i["id"] for i in items(client, me)} == {"Renamed": before["Imported meeting"]}

    remote.pages[page] = lambda request: answer(500)
    failed = client.post(f"/calendars/{calendar['id']}/sync", headers=me).json()
    assert failed["sync_error"] == "the server answered 500" and failed["events"] == 1
    assert failed["last_sync_at"] == refreshed["last_sync_at"] and failed["last_attempt_at"] > refreshed["last_attempt_at"]

    remote.pages[page] = b"<html>no</html>"
    assert "not a valid" in client.post(f"/calendars/{calendar['id']}/sync", headers=me).json()["sync_error"]

    renamed = client.patch(f"/calendars/{calendar['id']}", headers=me, json={"name": "Other"}).json()
    assert renamed["name"] == "Other"
    assert client.delete(f"/calendars/{calendar['id']}", headers=me).status_code == 200
    assert items(client, me) == []


def test_not_modified_is_not_downloaded_again(client, remote):
    me, _ = person()

    def page(request):
        if request.headers.get("if-none-match") == '"v1"':
            return answer(304)
        return answer(200, gzip.compress(ics(HOLIDAY)), {"etag": '"v1"', "content-encoding": "gzip"})

    remote.pages["cal.example.com/" + SECRET + "/basic.ics"] = page
    calendar = subscribe(client, me)
    assert calendar["events"] == 1
    again = client.post(f"/calendars/{calendar['id']}/sync", headers=me).json()
    assert again["sync_error"] is None and again["events"] == 1 and again["last_sync_at"] > calendar["last_sync_at"]


def test_the_scheduler_refreshes_what_is_due(client, remote):
    me, user_id = person()
    remote.pages["cal.example.com/" + SECRET + "/basic.ics"] = ics(HOLIDAY)
    calendar = subscribe(client, me)
    sql("UPDATE cerebro_calendar.calendars SET next_sync_at = now() + interval '1 day'")
    sql("UPDATE cerebro_calendar.calendars SET next_sync_at = now() WHERE id = $1::uuid", calendar["id"])
    before = len(remote.requests)
    assert client.portal.call(app.state.syncer.tick) == 1
    assert len(remote.requests) == before + 1
    sql("UPDATE cerebro_calendar.calendars SET next_sync_at = now() WHERE id = $1::uuid", calendar["id"])
    sql("UPDATE cerebro_auth.users SET revoked_at = now() WHERE id = $1", user_id)
    assert client.portal.call(app.state.syncer.tick) == 0


def test_the_address_is_never_logged_or_echoed(client, remote, caplog):
    me, _ = person()
    caplog.set_level(logging.DEBUG)

    def broken(request):
        raise RuntimeError(f"boom {URL}")

    remote.pages["cal.example.com/" + SECRET + "/basic.ics"] = broken
    assert subscribe(client, me)["sync_error"] == "the refresh failed"
    ours = [r.getMessage() for r in caplog.records if r.name.startswith(("cerebro", "httpx", "httpcore"))]
    assert not any(SECRET in message for message in ours)
    refused = client.post("/calendars/import", headers=me, json={"name": "", "url": URL})
    assert refused.status_code == 422 and SECRET not in refused.text


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
     "::1", "::", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::a00:1", "2002:7f00:1::1", "::7f00:1"],
)  # fmt: skip
def test_addresses_that_are_not_public(address):
    assert not is_public(address)


def test_public_addresses():
    assert is_public("93.184.215.14") and is_public("2606:4700:4700::1111")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x", "gopher://x", "http://u:p@example.com/x", "https:///x", "nope"])
def test_addresses_that_are_refused(url):
    with pytest.raises(FetchError):
        normalize_url(url)


def fetch(remote, url="https://cal.example.com/a.ics", **options):
    return asyncio.run(remote.fetcher(**options).fetch(url))


def test_private_hosts_and_redirects_to_them_are_refused():
    remote = Remote()
    remote.addresses = {"inside.example.com": ["10.0.0.5"], "mixed.example.com": ["93.184.215.14", "127.0.0.1"]}
    for url in ("https://inside.example.com/a", "https://mixed.example.com/a"):
        with pytest.raises(FetchError, match="private"):
            fetch(remote, url)
    assert remote.requests == []
    for target in ("http://inside.example.com/x", "http://169.254.169.254/latest", "file:///etc/passwd"):
        remote.addresses["169.254.169.254"] = ["169.254.169.254"]
        remote.pages = {"cal.example.com/a.ics": lambda request, target=target: answer(302, headers={"location": target})}
        remote.requests.clear()
        with pytest.raises(FetchError):
            fetch(remote)
        assert len(remote.requests) == 1
    # the operator's switch opens private networks, never link-local ones
    remote.pages = {"inside.example.com/a": b"ok"}
    assert fetch(remote, "https://inside.example.com/a", allow_private=True).content == b"ok"
    with pytest.raises(FetchError):
        fetch(remote, "http://169.254.169.254/a", allow_private=True)


def test_the_connection_goes_to_the_address_that_was_checked():
    remote = Remote()
    remote.addresses = {"rebind.example.com": [["93.184.215.14"], ["127.0.0.1"]]}
    remote.pages = {"rebind.example.com/a": b"ok"}
    assert fetch(remote, "https://rebind.example.com/a").content == b"ok"
    request = remote.requests[0]
    assert request.url.host == "93.184.215.14" and request.headers["host"] == "rebind.example.com"
    assert request.extensions["sni_hostname"] == "rebind.example.com"
    with pytest.raises(FetchError, match="private"):
        fetch(remote, "https://rebind.example.com/a")


def test_size_time_and_redirect_limits():
    remote = Remote()
    remote.pages = {
        "cal.example.com/big": b"x" * 2000,
        "cal.example.com/bomb": lambda r: answer(200, gzip.compress(b"x" * 1_000_000), {"content-encoding": "gzip"}),
        "cal.example.com/br": lambda r: answer(200, b"x", {"content-encoding": "br"}),
        "cal.example.com/loop": lambda r: answer(302, headers={"location": "/loop"}),
    }
    for path, why in (("big", "larger"), ("bomb", "larger"), ("br", "compression"), ("loop", "redirects")):
        with pytest.raises(FetchError, match=why):
            fetch(remote, f"https://cal.example.com/{path}", max_bytes=1500)

    async def slow(host, port):
        await asyncio.sleep(1)
        return ["93.184.215.14"]

    remote.resolve = slow
    with pytest.raises(FetchError, match="too long"):
        fetch(remote, timeout=0.05)


def test_parsing_limits_and_bad_events():
    with pytest.raises(ics_module.IcsError, match="more than 1"):
        ics_module.parse(ics(MEETING, HOLIDAY), 1)
    with pytest.raises(ics_module.IcsError):
        ics_module.parse(b"BEGIN:VCALENDAR", 10)
    parsed = ics_module.parse(
        ics("UID:bad\nSUMMARY:x", "UID:odd\nDTSTART:20270301T100000Z\nRRULE:FREQ=SECONDLY", HOLIDAY), 10
    )
    assert (parsed.skipped, parsed.simplified, len(parsed.events)) == (1, 1, 2)
