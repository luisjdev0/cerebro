import logging

from tests import helpers
import pytest
from cerebro_calendar import logsafe
from cerebro_calendar.api import app
from fastapi.testclient import TestClient
from tests.helpers import ROOT, group, make_event, person, revoke, sql
from icalendar import Calendar


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def turn_on(client, headers, **body) -> dict:
    resp = client.put("/feed", headers=headers, json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def download(client, link: dict):
    return client.get(link["path"].removeprefix("/api/calendar"))


def test_the_link_is_readable_again_and_rotates(client):
    me, user_id = person()
    assert client.get("/feed", headers=me).json()["enabled"] is False
    link = turn_on(client, me)
    assert link["url"] == "https://cerebro.example" + link["path"] and "hook" not in link["sources"]
    assert client.get("/feed", headers=me).json() == link
    token = link["path"].rsplit("/", 1)[1].removesuffix(".ics")
    stored = sql("SELECT * FROM cerebro_calendar.feeds WHERE user_id = $1", user_id, fetch=True)[0]
    assert token not in str(dict(stored))

    changed = turn_on(client, me, sources=["event"])
    assert changed["path"] == link["path"] and changed["sources"] == ["event"]
    fresh = client.post("/feed/rotate", headers=me).json()
    assert fresh["path"] != link["path"]
    assert download(client, link).status_code == 404 and download(client, fresh).status_code == 200
    client.delete("/feed", headers=me)
    assert download(client, fresh).status_code == 404
    assert client.get("/feed/short.ics").status_code == 404


def test_what_the_feed_holds(client):
    me, _ = person()
    make_event(client, me, "Standup", "2027-03-01T09:00", timezone="Europe/Madrid", rrule="FREQ=DAILY;COUNT=5", reminder_minutes=[15])
    make_event(client, me, "Trip", "2027-03-10", end="2027-03-12")
    resp = download(client, turn_on(client, me))
    assert resp.headers["content-type"].startswith("text/calendar") and resp.headers["cache-control"] == "private, no-store"
    events = {str(e["SUMMARY"]): e for e in Calendar.from_ical(resp.content).walk("VEVENT")}
    standup = events["Standup"]
    assert standup["DTSTART"].params["TZID"] == "Europe/Madrid"
    assert standup["RRULE"]["COUNT"] == [5]
    assert [a["TRIGGER"].dt.total_seconds() for a in standup.walk("VALARM")] == [-900]
    assert events["Trip"]["DTEND"].dt.isoformat() == "2027-03-13"
    assert "BEGIN:VTIMEZONE" in resp.text


def test_it_holds_only_the_owners_events_even_for_an_administrator(client):
    admin, _ = person("admin")
    member, _ = person()
    make_event(client, member, "Somebody elses")
    make_event(client, admin, "My own")
    text = download(client, turn_on(client, admin)).text
    assert "My own" in text and "Somebody elses" not in text
    assert client.put("/feed", headers=admin, json={"include_others": True}).status_code == 422


def test_it_stops_with_the_user(client):
    me, user_id = person()
    link = turn_on(client, me)
    assert download(client, link).status_code == 200
    revoke(user_id)
    assert download(client, link).status_code == 404
    assert client.get("/feed", headers=me).status_code == 401


def test_it_stops_without_the_module(client):
    me, user_id = person("owner")
    group_id = group(user_id)
    link = turn_on(client, me)
    sql("DELETE FROM cerebro_auth.group_scopes WHERE group_id = $1", group_id)
    assert download(client, link).status_code == 404


def test_who_may_hold_a_link(client):
    assert client.get("/feed", headers=ROOT).status_code == 403  # no user account behind it
    _, user_id = person()
    assert client.get("/feed", headers=helpers.token_for(user_id, modules=["calendar"])).status_code == 403


def test_the_secret_never_reaches_the_access_log():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4", "GET", "/feed/" + "a" * 43 + ".ics", "1.1", 200), None,
    )  # fmt: skip
    logsafe.RedactFeed().filter(record)
    assert "aaaa" not in record.getMessage() and "/feed/[redacted].ics" in record.getMessage()
