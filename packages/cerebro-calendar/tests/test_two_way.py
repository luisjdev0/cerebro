"""The synchronization itself, against fake providers."""

import json

import pytest
from cerebro_calendar import secretbox
from cerebro_calendar.api import app
from cerebro_calendar.config import get_settings
from cerebro_calendar.events import Event
from cerebro_calendar.remote import microsoft
from fastapi.testclient import TestClient
from tests.fakes import Dav, Google, Graph, resource, stamp, state_of
from tests.helpers import ROOT, items, make_calendar, make_event, person, sql, titles


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean(client):
    sql("DELETE FROM cerebro_calendar.connections")
    sql("DELETE FROM cerebro_calendar.integrations")


def oauth_account(client, provider, fake):
    app.state.syncer.transport = fake.transport
    body = {"client_id": "id", **({"client_secret": "s"} if provider == "google" else {})}
    assert client.put(f"/integrations/{provider}", headers=ROOT, json=body).status_code == 200
    headers, user_id = person()
    started = client.post("/connections/oauth/start", headers=headers, json={"provider": provider}).json()
    resp = client.post(
        "/connections/oauth/complete", headers=headers, json={"code": "c", "state": state_of(started["authorization_url"])}
    )
    assert resp.status_code == 200, resp.text
    return headers, resp.json()["id"]


def add(client, headers, connection, remote_id, **fields) -> dict:
    resp = client.post(f"/connections/{connection}/calendars", headers=headers, json={"remote_id": remote_id, **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()


def sync(client, headers, calendar) -> dict:
    resp = client.post(f"/calendars/{calendar['id']}/sync", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def found(client, headers, calendar) -> dict[str, dict]:
    return {i["title"]: i for i in items(client, headers, calendar_id=calendar["id"])}


def patch(client, headers, item, **fields):
    resp = client.patch(f"/events/{item['id']}", headers=headers, json=fields)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def g(client):
    fake = Google()
    fake.put("a" * 10, "First")
    headers, connection = oauth_account(client, "google", fake)
    calendar = add(client, headers, connection, "primary@example.com")
    assert calendar["sync_error"] is None and calendar["sync_mode"] == "two_way" and calendar["events"] == 1
    return fake, headers, calendar, connection


# --------------------------------------------------------------------------- Google


def test_pull_and_push_of_creates_changes_and_deletions(client, g):
    fake, me, calendar, _ = g
    assert calendar["kind"] == "google" and calendar["color"] == "#aa0000" and not fake.writes()
    item = found(client, me, calendar)["First"]
    assert item["editable"] and item["source"] == "external"

    new = make_event(client, me, "Mine", calendar_id=calendar["id"], timezone="Europe/Madrid")
    assert new["sync_pending"]
    assert sync(client, me, calendar)["pending_changes"] == 0
    created = next(e for e in fake.events.values() if e["summary"] == "Mine")
    assert created["start"] == {"dateTime": "2027-03-01T10:00:00+01:00", "timeZone": "Europe/Madrid"}

    patch(client, me, new, title="Mine, renamed")
    sync(client, me, calendar)
    last = fake.writes()[-1]
    assert last.method == "PATCH" and json.loads(last.content) == {"summary": "Mine, renamed"} and last.headers["if-match"]
    # the colour is cerebro's own
    assert not patch(client, me, new, color="#123456")["sync_pending"]

    assert client.delete(f"/events/{item['id']}", headers=me).status_code == 200
    sync(client, me, calendar)
    assert fake.events["a" * 10]["status"] == "cancelled"
    assert titles(items(client, me, calendar_id=calendar["id"])) == ["Mine, renamed"]
    assert found(client, me, calendar)["Mine, renamed"]["color"] == "#123456"


def test_remote_changes_and_deletions_arrive(client, g):
    fake, me, calendar, _ = g
    fake.put("b" * 10, "Second", "2027-03-03T09:00:00Z")
    fake.put("a" * 10, "First, changed")
    sync(client, me, calendar)
    assert set(found(client, me, calendar)) == {"First, changed", "Second"}
    fake.cancel("a" * 10)
    sync(client, me, calendar)
    assert set(found(client, me, calendar)) == {"Second"} and not fake.writes()


@pytest.mark.parametrize(("when", "winner"), [(3600, "theirs"), (-3600, "ours")])
def test_conflicts_go_to_the_latest_change(client, g, when, winner):
    fake, me, calendar, _ = g
    patch(client, me, found(client, me, calendar)["First"], title="ours")
    fake.put("a" * 10, "theirs", updated=stamp(when))
    sync(client, me, calendar)
    assert list(found(client, me, calendar)) == [winner] and fake.events["a" * 10]["summary"] == winner


@pytest.mark.parametrize(("when", "left"), [(3600, ["theirs"]), (-3600, [])])
def test_deletion_against_a_remote_change(client, g, when, left):
    fake, me, calendar, _ = g
    client.delete(f"/events/{found(client, me, calendar)['First']['id']}", headers=me)
    fake.put("a" * 10, "theirs", updated=stamp(when))
    sync(client, me, calendar)
    assert list(found(client, me, calendar)) == left
    assert (fake.events["a" * 10]["status"] == "cancelled") == (not left)


def test_an_edit_outlives_an_older_remote_deletion(client, g):
    fake, me, calendar, _ = g
    fake.cancel("a" * 10, updated=stamp(-3600))
    patch(client, me, found(client, me, calendar)["First"], title="kept")
    sync(client, me, calendar)
    assert list(found(client, me, calendar)) == ["kept"]
    assert [e["summary"] for e in fake.events.values() if e["status"] != "cancelled"] == ["kept"]


def test_a_failed_or_partial_read_wipes_nothing(client, g):
    fake, me, calendar, _ = g
    fake.put("b" * 10, "Second", "2027-03-03T09:00:00Z")
    sync(client, me, calendar)
    fake.fail.add("list")
    assert "500" in sync(client, me, calendar)["sync_error"]
    assert set(found(client, me, calendar)) == {"First", "Second"}
    # a full listing whose second page fails
    fake.fail = {"page2"}
    fake.page_size, fake.expired = 1, True
    assert sync(client, me, calendar)["sync_error"]
    assert set(found(client, me, calendar)) == {"First", "Second"} and not fake.writes()


def test_an_expired_position_lists_everything_again(client, g):
    fake, me, calendar, _ = g
    fake.put("b" * 10, "Second", "2027-03-03T09:00:00Z")
    sync(client, me, calendar)
    del fake.events["a" * 10]  # gone without an incremental trace
    fake.expired = True
    assert sync(client, me, calendar)["sync_error"] is None
    assert set(found(client, me, calendar)) == {"Second"} and not fake.writes()


def test_rows_missing_here_are_never_deleted_there(client, g):
    fake, me, calendar, _ = g
    sql("DELETE FROM cerebro_calendar.events WHERE calendar_id = $1::uuid", calendar["id"])
    sync(client, me, calendar)
    assert not fake.writes() and fake.events["a" * 10]["status"] == "confirmed"


def test_a_refused_change_stays_pending(client, g):
    fake, me, calendar, _ = g
    fake.fail.add("write")
    patch(client, me, found(client, me, calendar)["First"], title="later")
    after = sync(client, me, calendar)
    assert "could not be sent" in after["sync_error"] and after["pending_changes"] == 1
    fake.fail.clear()
    assert sync(client, me, calendar)["pending_changes"] == 0 and fake.events["a" * 10]["summary"] == "later"


def test_a_create_whose_answer_was_lost_is_not_duplicated(client, g):
    fake, me, calendar, _ = g
    event = make_event(client, me, "Once", calendar_id=calendar["id"])
    sql("UPDATE cerebro_calendar.events SET remote_ref = $2 WHERE id = $1::uuid", event["id"], "f" * 32)
    fake.put("f" * 32, "Once", "2027-03-01T10:00:00Z", updated=stamp(-60))
    sync(client, me, calendar)
    assert [e["summary"] for e in fake.events.values()].count("Once") == 1
    assert titles(items(client, me, calendar_id=calendar["id"])).count("Once") == 1


def test_what_cannot_be_represented_is_read_only(client, g):
    fake, me, calendar, _ = g
    fake.put("guests00", "Meeting", "2027-03-04T09:00:00Z", attendees=[{"email": "x@example.com"}])
    fake.put("yearweek", "Odd", "2027-03-05T09:00:00Z", recurrence=["RRULE:FREQ=YEARLY;BYWEEKNO=9"])
    fake.put("series00", "Series", "2027-03-08T09:00:00Z", recurrence=["RRULE:FREQ=WEEKLY;COUNT=3"])
    fake.put("series00_x", "Moved", "2027-03-16T09:00:00Z", recurringEventId="series00",
             originalStartTime={"dateTime": "2027-03-15T09:00:00Z"})  # fmt: skip
    sync(client, me, calendar)
    got = found(client, me, calendar)
    assert {t: got[t]["read_only_reason"] for t in ("Meeting", "Odd", "Series", "Moved")} == {
        "Meeting": "guests", "Odd": "recurrence", "Series": "exceptions", "Moved": "exceptions",
    }  # fmt: skip
    assert [i["start"][:10] for i in items(client, me, calendar_id=calendar["id"]) if i["title"] == "Series"] == [
        "2027-03-08", "2027-03-22",
    ]  # fmt: skip
    for title in ("Meeting", "Series", "Moved"):
        assert client.patch(f"/events/{got[title]['id']}", headers=me, json={"title": "x"}).status_code == 409
        assert client.delete(f"/events/{got[title]['id']}", headers=me).status_code == 409
    assert not fake.writes()


def test_read_only_calendars_and_changing_the_mode(client, g):
    fake, me, calendar, connection = g
    reader = add(client, me, connection, "holidays")
    assert reader["sync_mode"] == "read_only" and reader["read_only"]
    resp = client.patch(f"/calendars/{reader['id']}", headers=me, json={"sync_mode": "two_way"})
    assert resp.status_code == 422
    patch(client, me, found(client, me, calendar)["First"], title="not sent")
    make_event(client, me, "never sent", calendar_id=calendar["id"])
    url = f"/calendars/{calendar['id']}"
    assert client.patch(url, headers=me, json={"sync_mode": "read_only"}).status_code == 409
    resp = client.patch(url, headers=me, json={"sync_mode": "read_only", "discard_pending": True})
    assert resp.status_code == 200, resp.text
    sync(client, me, calendar)
    assert list(found(client, me, calendar)) == ["First"] and not fake.writes()
    assert client.post("/events", headers=me, json={"title": "x", "start": "2027-03-01", "calendar_id": calendar["id"]}).status_code == 409


def test_removing_and_disconnecting_delete_nothing_at_the_provider(client, g):
    fake, me, calendar, connection = g
    client.delete(f"/events/{found(client, me, calendar)['First']['id']}", headers=me)  # pending deletion
    assert client.delete(f"/calendars/{calendar['id']}", headers=me).status_code == 200
    again = add(client, me, connection, "primary@example.com")
    assert again["events"] == 1
    assert client.delete(f"/connections/{connection}", headers=me).status_code == 200
    assert client.get(f"/calendars/{again['id']}", headers=me).status_code == 404
    assert fake.events["a" * 10]["status"] == "confirmed"
    assert [r.url.path for r in fake.writes()] == [] and any(r.url.path == "/revoke" for r in fake.requests)


def test_moving_events(client, g):
    fake, me, calendar, _ = g
    local = make_calendar(client, me)
    item = found(client, me, calendar)["First"]
    assert client.patch(f"/events/{item['id']}", headers=me, json={"calendar_id": local["id"]}).status_code == 409
    own = make_event(client, me, "Own")
    assert patch(client, me, own, calendar_id=calendar["id"])["sync_pending"]
    sync(client, me, calendar)
    assert "Own" in [e["summary"] for e in fake.events.values()]


def test_a_revoked_sign_in_asks_to_connect_again(client, g):
    fake, me, calendar, connection = g
    fake.refresh_revoked = True
    key = get_settings().calendar_secret_key
    stored = sql("SELECT credentials_enc FROM cerebro_calendar.connections", fetch=True)[0]["credentials_enc"]
    held = json.loads(secretbox.decrypt(key, stored)) | {"expires_at": 0}
    sql("UPDATE cerebro_calendar.connections SET credentials_enc = $1", secretbox.encrypt(key, json.dumps(held)))
    after = sync(client, me, calendar)
    assert after["needs_reconnect"] and "SECRET-ECHO" not in after["sync_error"] and after["events"] == 1
    assert client.get("/connections", headers=me).json()["items"][0]["status"] == "reauth"


def test_nobody_else_reaches_a_connection(client, g):
    fake, me, calendar, connection = g
    admin, _ = person("admin")
    for headers in (admin, person()[0], person("owner")[0]):
        listed = client.get("/connections", headers=headers)
        # refused the module altogether, or shown nothing
        assert listed.status_code == 403 or listed.json()["items"] == [], listed.text
        assert client.get(f"/connections/{connection}/calendars", headers=headers).status_code in (403, 404)
        assert client.post(f"/connections/{connection}/sync", headers=headers).status_code in (403, 404)
        assert client.delete(f"/connections/{connection}", headers=headers).status_code in (403, 404)
        assert client.get(f"/calendars/{calendar['id']}", headers=headers).status_code in (403, 404)
        resp = client.post(f"/connections/{connection}/calendars", headers=headers, json={"remote_id": "holidays"})
        assert resp.status_code in (403, 404)
    assert client.get("/connections", headers=admin).json()["items"] == []
    assert "First" not in client.get("/items", headers=admin, params={"start": "2027-03-01"}).text


def test_the_scheduler_sends_changes_and_skips_revoked_users(client, g):
    fake, me, calendar, _ = g
    patch(client, me, found(client, me, calendar)["First"], title="by itself")
    client.portal.call(app.state.syncer.tick)
    assert fake.events["a" * 10]["summary"] == "by itself"
    sql("UPDATE cerebro_auth.users SET revoked_at = now() WHERE id = (SELECT created_by_user_id FROM cerebro_calendar.calendars WHERE id = $1::uuid)", calendar["id"])
    sql("UPDATE cerebro_calendar.calendars SET next_sync_at = now()")
    before = len(fake.requests)
    client.portal.call(app.state.syncer.tick)
    assert len(fake.requests) == before


# --------------------------------------------------------------------------- Microsoft


@pytest.fixture
def m(client):
    fake = Graph()
    fake.put("one", "First")
    weekly = {"pattern": {"type": "weekly", "interval": 1, "daysOfWeek": ["monday"], "firstDayOfWeek": "sunday"},
              "range": {"type": "numbered", "numberOfOccurrences": 4, "startDate": "2027-03-08"}}  # fmt: skip
    fake.put("ser", "Series", "2027-03-08T08:00:00", type="seriesMaster", recurrence=weekly)
    fake.exceptions["ser"] = ([], ["OID.ser.2027-03-15"])
    headers, connection = oauth_account(client, "microsoft", fake)
    calendar = add(client, headers, connection, "cal1")
    assert calendar["sync_error"] is None, calendar
    return fake, headers, calendar, connection


def test_microsoft_both_ways(client, m):
    fake, me, calendar, _ = m
    got = items(client, me, calendar_id=calendar["id"], timezone="Europe/Madrid")
    assert [(i["title"], i["start"][:16]) for i in got] == [
        ("First", "2027-03-02T10:00"), ("Series", "2027-03-08T09:00"),
        ("Series", "2027-03-22T09:00"), ("Series", "2027-03-29T09:00"),
    ]  # fmt: skip
    assert all(i["editable"] for i in got)
    patch(client, me, got[0], title="Renamed")
    make_event(client, me, "New", calendar_id=calendar["id"], rrule="FREQ=MONTHLY;BYDAY=-1FR", timezone="Europe/Madrid")
    sync(client, me, calendar)
    assert fake.events["one"]["subject"] == "Renamed"
    created = next(e for e in fake.events.values() if e["subject"] == "New")
    assert created["recurrence"]["pattern"] == {"interval": 1, "type": "relativeMonthly", "daysOfWeek": ["friday"], "index": "last"}
    assert created["transactionId"] and created["start"]["timeZone"] == "Europe/Madrid"
    client.delete(f"/events/{got[0]['id']}", headers=me)
    sync(client, me, calendar)
    assert "one" not in fake.events


def test_microsoft_refuses_what_outlook_cannot_express(client, m):
    _, me, calendar, _ = m
    for extra in ({"rrule": "FREQ=MONTHLY;BYMONTHDAY=1,15"}, {"reminder_minutes": [10, 60]}):
        body = {"title": "x", "start": "2027-03-01T10:00", "calendar_id": calendar["id"], **extra}
        assert client.post("/events", headers=me, json=body).status_code == 422


def test_microsoft_deletions_need_a_whole_listing(client, m):
    fake, me, calendar, _ = m
    fake.fail.add("page2")
    assert sync(client, me, calendar)["sync_error"]
    assert set(found(client, me, calendar)) == {"First", "Series"}
    fake.fail.clear()
    del fake.events["one"]
    sync(client, me, calendar)
    assert set(found(client, me, calendar)) == {"Series"} and not fake.writes()


def test_microsoft_exceptions_make_a_series_read_only(client, m):
    fake, me, calendar, _ = m
    moved = fake.put("exc", "Moved one", "2027-03-23T08:00:00", type="exception", originalStart="2027-03-22T08:00:00Z")
    del fake.events["exc"]
    fake.exceptions["ser"] = ([moved], ["OID.ser.2027-03-15"])
    sync(client, me, calendar)
    got = found(client, me, calendar)
    assert got["Series"]["read_only_reason"] == "exceptions" and "Moved one" in got
    starts = [i["start"][:10] for i in items(client, me, calendar_id=calendar["id"]) if i["title"] == "Series"]
    assert starts == ["2027-03-08", "2027-03-29"]


@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=DAILY;INTERVAL=2", "FREQ=WEEKLY;BYDAY=MO,WE;COUNT=5", "FREQ=MONTHLY;BYMONTHDAY=3",
        "FREQ=MONTHLY;BYDAY=2TU", "FREQ=MONTHLY;BYDAY=MO,TU;BYSETPOS=-1", "FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=2",
    ],
)  # fmt: skip
def test_rules_survive_a_round_trip_through_outlook(rule):
    from datetime import datetime

    from cerebro_calendar import recurrence

    event = Event(uid="u", title="t", all_day=False, timezone="Europe/Madrid", rrule=rule,
                  start_at=datetime.fromisoformat("2027-03-02T09:00:00+00:00"),
                  end_at=datetime.fromisoformat("2027-03-02T10:00:00+00:00"))  # fmt: skip
    data = microsoft.pattern(event)
    back, exact = microsoft.rrule(data, False, "Europe/Madrid")
    assert exact
    first = recurrence.parse(rule)
    second = recurrence.parse(back)
    assert (first.freq, first.interval, first.count, first.byday or None) == (second.freq, second.interval, second.count, second.byday or None)
    assert first.bysetpos == second.bysetpos


# --------------------------------------------------------------------------- CalDAV


KEPT = "CATEGORIES:Blue\r\nX-CUSTOM:keep me\r\n"


def dav_account(client, fake):
    app.state.syncer.dav = fake.fetcher()
    me, _ = person()
    body = {"server_url": "https://dav.example.com", "username": "me@example.com", "password": fake.password}
    resp = client.post("/connections/caldav", headers=me, json=body)
    assert resp.status_code == 200, resp.text
    calendar = add(client, me, resp.json()["id"], "https://p1.example.com" + Dav.CALENDAR)
    assert calendar["sync_error"] is None, calendar
    return me, calendar


@pytest.mark.parametrize("has_sync", [True, False])
def test_caldav_both_ways(client, has_sync):
    fake = Dav()
    fake.sync = has_sync
    fake.put("one.ics", resource("uid-one", "First", KEPT))
    me, calendar = dav_account(client, fake)
    item = found(client, me, calendar)["First"]
    patch(client, me, item, title="Renamed")
    new = make_event(client, me, "New", calendar_id=calendar["id"])
    sync(client, me, calendar)
    assert "SUMMARY:Renamed" in fake.text("one.ics") and "X-CUSTOM:keep me" in fake.text("one.ics")
    assert "UID:uid-one" in fake.text("one.ics") and "DURATION:PT1H" in fake.text("one.ics")
    name = next(p for p in fake.resources if not p.endswith("one.ics")).rsplit("/", 1)[-1]
    assert "SUMMARY:New" in fake.text(name)
    # the server gave no ETag: the next read picks it up, and a further change goes through
    sync(client, me, calendar)
    patch(client, me, new, title="New again", start="2027-03-04T12:00")
    assert sync(client, me, calendar)["pending_changes"] == 0
    assert "SUMMARY:New again" in fake.text(name) and "20270304T120000Z" in fake.text(name)
    assert len(items(client, me, calendar_id=calendar["id"])) == 2

    fake.remove("one.ics")
    sync(client, me, calendar)
    assert set(found(client, me, calendar)) == {"New again"}
    client.delete(f"/events/{new['id']}", headers=me)
    sync(client, me, calendar)
    assert not fake.resources


def test_caldav_failures_wipe_nothing(client):
    fake = Dav()
    fake.put("one.ics", resource("uid-one", "First"))
    me, calendar = dav_account(client, fake)
    for failure in ("list", "multiget"):
        fake.put("one.ics", resource("uid-one", "Changed " + failure))
        fake.fail = {failure}
        assert sync(client, me, calendar)["sync_error"]
        assert list(found(client, me, calendar)) == ["First"]
    fake.fail = set()
    fake.put("broken.ics", "not a calendar")
    after = sync(client, me, calendar)
    assert "could not be read" in after["sync_error"] and len(found(client, me, calendar)) == 1


def test_caldav_meetings_are_read_only(client):
    fake = Dav()
    fake.put("m.ics", resource("m", "Meeting", "ATTENDEE:mailto:x@example.com\r\n"))
    me, calendar = dav_account(client, fake)
    assert found(client, me, calendar)["Meeting"]["read_only_reason"] == "guests"


# --------------------------------------------------------------------------- credentials over time


def test_an_expired_access_token_is_renewed_and_the_integration_can_go(client, g):
    fake, me, calendar, _ = g
    key = get_settings().calendar_secret_key
    stored = sql("SELECT credentials_enc FROM cerebro_calendar.connections", fetch=True)[0]["credentials_enc"]
    held = json.loads(secretbox.decrypt(key, stored))
    sql(
        "UPDATE cerebro_calendar.connections SET credentials_enc = $1",
        secretbox.encrypt(key, json.dumps(held | {"expires_at": 0})),
    )
    assert sync(client, me, calendar)["sync_error"] is None
    renewal = fake.token_posts[-1]
    assert renewal["grant_type"] == "refresh_token" and renewal["refresh_token"] == held["refresh_token"]
    stored = sql("SELECT credentials_enc FROM cerebro_calendar.connections", fetch=True)[0]["credentials_enc"]
    assert json.loads(secretbox.decrypt(key, stored))["refresh_token"] != held["refresh_token"]

    assert client.delete("/integrations/google", headers=ROOT).status_code == 200
    after = sync(client, me, calendar)
    assert after["sync_error"] and after["events"] == 1
