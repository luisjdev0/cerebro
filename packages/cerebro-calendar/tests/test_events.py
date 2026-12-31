from tests import helpers
import pytest
from cerebro_calendar.api import app
from fastapi.testclient import TestClient
from tests.helpers import ROOT, group, items, make_calendar, make_event, person, titles


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_my_events_exists_and_cannot_be_deleted(client):
    me, user_id = person()
    listed = client.get("/calendars", headers=me).json()["items"]
    assert [c["name"] for c in listed] == ["My events"] and listed[0]["is_default"] and listed[0]["editable"]
    assert client.delete(f"/calendars/{listed[0]['id']}", headers=me).status_code == 409


def test_create_read_change_delete(client):
    me, _ = person()
    event = make_event(client, me, start="2027-03-01T10:00", timezone="Europe/Madrid", reminder_minutes=[30, 10], location="Room")
    assert event["start"] == "2027-03-01T10:00:00+01:00" and event["end"] == "2027-03-01T11:00:00+01:00"
    assert event["reminder_minutes"] == [10, 30] and event["source"] == "event" and event["editable"]

    changed = client.patch(f"/events/{event['id']}", headers=me, json={"start": "2027-03-02T12:00", "location": ""}).json()
    assert changed["end"] == "2027-03-02T13:00:00+01:00" and changed["location"] is None and changed["title"] == "Meeting"
    changed = client.patch(f"/events/{event['id']}", headers=me, json={"all_day": True, "start": "2027-03-05"}).json()
    assert changed["all_day"] and (changed["start"], changed["end"]) == ("2027-03-05", "2027-03-05")

    assert client.delete(f"/events/{event['id']}", headers=me).status_code == 200
    assert client.get(f"/events/{event['id']}", headers=me).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"start": "tomorrow ok"},
        {"start": "2027-03-01T10:00", "end": "2027-03-01T09:00"},
        {"start": "2027-03-01", "all_day": False},
        {"start": "2027-03-01T10:00", "timezone": "Mars/Base"},
        {"start": "2027-03-01T10:00", "rrule": "FREQ=SECONDLY"},
        {"start": "2027-03-01T10:00", "color": "red"},
        {"start": "2027-03-01T10:00", "reminder_minutes": [-1]},
    ],
)
def test_bad_events_are_refused(client, body):
    me, _ = person()
    assert client.post("/events", headers=me, json={"title": "x", **body}).status_code == 422


def test_a_series_keeps_wall_clock_time_across_dst(client):
    me, _ = person()
    make_event(client, me, start="2027-03-22T09:00", timezone="Europe/Madrid", rrule="FREQ=WEEKLY;UNTIL=20270405")
    found = items(client, me, "2027-03-01", "2027-04-30", timezone="Europe/Madrid")
    assert [i["start"] for i in found] == [
        "2027-03-22T09:00:00+01:00", "2027-03-29T09:00:00+02:00", "2027-04-05T09:00:00+02:00",
    ]  # fmt: skip
    assert all(i["recurring"] for i in found) and len({i["id"] for i in found}) == 1


def test_all_day_events_and_search(client):
    me, _ = person()
    make_event(client, me, "Holiday", "2027-02-27", end="2027-03-02")
    make_event(client, me, "Dentist 100%", "2027-03-03T10:00", location="Centre")
    assert titles(items(client, me)) == ["Holiday", "Dentist 100%"]
    assert titles(items(client, me, q="100%")) == ["Dentist 100%"]
    assert titles(items(client, me, q="centre")) == ["Dentist 100%"]
    assert items(client, me, "2027-03-04", "2027-03-05") == []
    assert client.get("/items", headers=me, params={"start": "2027-01-01", "end": "2030-01-01"}).status_code == 422


def test_nobody_sees_another_users_events(client):
    alice, _ = person()
    bob, _ = person()
    event = make_event(client, alice, "Private")
    calendar_id = event["calendar_id"]
    assert "Private" not in titles(items(client, bob))
    assert client.get(f"/events/{event['id']}", headers=bob).status_code == 404
    assert client.patch(f"/events/{event['id']}", headers=bob, json={"title": "x"}).status_code == 404
    assert client.delete(f"/events/{event['id']}", headers=bob).status_code == 404
    assert client.get(f"/calendars/{calendar_id}", headers=bob).status_code == 404
    assert client.get("/items", headers=bob, params={"calendar_id": calendar_id}).status_code == 404
    assert client.post("/events", headers=bob, json={"title": "x", "start": "2027-03-01", "calendar_id": calendar_id}).status_code == 404


def test_a_group_shares_a_calendar_to_read_only(client):
    alice, alice_id = person()
    bob, bob_id = person()
    shared, private = make_calendar(client, alice, "Team"), make_calendar(client, alice, "Own")
    event = make_event(client, alice, "Shared", calendar_id=shared["id"])
    make_event(client, alice, "Hidden", calendar_id=private["id"])
    group(alice_id, bob_id, module_scopes={"calendar": {"calendars": [shared["id"]]}})

    assert titles(items(client, bob)) == ["Shared"]
    assert titles(items(client, bob, mine=True)) == []
    seen = client.get(f"/events/{event['id']}", headers=bob).json()
    assert seen["editable"] is False
    assert client.patch(f"/events/{event['id']}", headers=bob, json={"title": "x"}).status_code == 403
    assert client.delete(f"/calendars/{shared['id']}", headers=bob).status_code == 403
    assert client.post("/events", headers=bob, json={"title": "x", "start": "2027-03-01", "calendar_id": shared["id"]}).status_code == 403
    # a group that grants the module without naming calendars shares nothing
    carol, carol_id = person()
    group(alice_id, carol_id)
    assert titles(items(client, carol)) == []


def test_owner_reaches_group_members_events_but_not_their_calendars(client):
    member, member_id = person()
    boss, boss_id = person("owner")
    group(member_id, boss_id)
    event = make_event(client, member, "Report")
    found = items(client, boss, sources=["event"])
    assert titles(found) == ["Report"] and found[0]["mine"] is False
    assert client.patch(f"/events/{event['id']}", headers=boss, json={"title": "Report 2"}).status_code == 200
    calendar = make_calendar(client, member)
    assert client.patch(f"/calendars/{calendar['id']}", headers=boss, json={"name": "x"}).status_code == 403
    assert client.delete(f"/calendars/{calendar['id']}", headers=boss).status_code == 403


def test_administrators_are_never_scoped(client):
    member, _ = person()
    admin, _ = person("admin", module_scopes={"calendar": {"calendars": []}}, modules=["memory"])
    event = make_event(client, member, "Anything")
    assert "Anything" in titles(items(client, admin))
    assert "Anything" not in titles(items(client, admin, mine=True))
    assert client.delete(f"/events/{event['id']}", headers=admin).status_code == 200
    assert client.get("/calendars", headers=ROOT).status_code == 200


def test_a_token_narrows(client):
    me, user_id = person()
    first, second = make_calendar(client, me, "A"), make_calendar(client, me, "B")
    make_event(client, me, "in A", calendar_id=first["id"])
    make_event(client, me, "in B", calendar_id=second["id"])

    reader = helpers.token_for(user_id, scopes=("read",))
    assert titles(items(client, reader)) == ["in A", "in B"]
    assert client.post("/events", headers=reader, json={"title": "x", "start": "2027-03-01"}).status_code == 403
    assert client.get("/feed", headers=reader).status_code == 403

    limited = helpers.token_for(user_id, module_scopes={"calendar": {"calendars": [first["id"]]}})
    assert titles(items(client, limited)) == ["in A"]
    assert client.post("/calendars", headers=limited, json={"name": "C"}).status_code == 403
    assert client.post("/events", headers=limited, json={"title": "x", "start": "2027-03-01"}).status_code == 422
    assert client.get("/feed", headers=limited).status_code == 403

    other = helpers.token_for(user_id, modules=["memory"])
    assert client.get("/calendars", headers=other).status_code == 403
    assert client.get("/calendars", headers={"Authorization": "Bearer nope"}).status_code == 401
