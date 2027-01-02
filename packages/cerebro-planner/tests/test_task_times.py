"""Optional times of day for a task's start and due dates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from cerebro_planner.api import app
from cerebro_planner.config import get_settings
from fastapi.testclient import TestClient

from tests.helpers import make_project, make_task, sql

ZONE = "America/Bogota"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def root():
    return {"Authorization": f"Bearer {get_settings().api_token}"}


def add(client, headers, slug, **fields):
    return client.post(f"/projects/{slug}/tasks", headers=headers, json={"title": "t", **fields})


def patch(client, headers, task, **fields):
    return client.patch(f"/tasks/{task['id']}", headers=headers, json=fields)


def test_a_date_alone_has_no_time_and_no_zone(client, root):
    slug = make_project(client, root)["slug"]
    task = make_task(client, root, slug, due_date="2027-03-10", timezone=ZONE)
    assert (task["start_time"], task["due_time"], task["timezone"]) == (None, None, None)


def test_times_are_stored_and_shown_as_hours_and_minutes(client, root):
    slug = make_project(client, root)["slug"]
    task = make_task(
        client, root, slug, start_date="2027-03-10", start_time="09:00", due_date="2027-03-10", due_time="17:30",
        timezone=ZONE,
    )  # fmt: skip
    assert (task["start_time"], task["due_time"], task["timezone"]) == ("09:00", "17:30", ZONE)
    found = client.get("/timeline", headers=root, params={"project": slug}).json()
    assert found["projects"][0]["stages"][0]["tasks"][0]["due_time"] == "17:30"


def test_what_is_refused(client, root):
    slug = make_project(client, root)["slug"]
    day = {"due_date": "2027-03-10"}
    for bad in (
        {"due_time": "10:00", "timezone": ZONE},  # no date
        {"start_time": "10:00", "timezone": ZONE, **day},  # the other date
        {"due_time": "10:00", **day},  # no zone
        {"due_time": "10:00", "timezone": "Mars/Olympus", **day},
        {"due_time": "10:00", "timezone": "localtime", **day},
        {"timezone": "nonsense"},
        {"due_time": "24:00", "timezone": ZONE, **day},
        {"due_time": "10:00:30", "timezone": ZONE, **day},
        {"due_time": "10:00+02:00", "timezone": ZONE, **day},
        {"due_time": 600, "timezone": ZONE, **day},
        {"start_date": "2027-03-10", "start_time": "11:00", "due_time": "10:00", "timezone": ZONE, **day},
    ):
        assert add(client, root, slug, **bad).status_code == 422, bad
    # on different days any times go
    ok = add(client, root, slug, start_date="2027-03-09", start_time="23:00", due_time="01:00", timezone=ZONE, **day)
    assert ok.status_code == 201, ok.text


def test_editing_times(client, root):
    slug = make_project(client, root)["slug"]
    task = make_task(client, root, slug, start_date="2027-03-10", due_date="2027-03-10")
    assert patch(client, root, task, due_time="10:00").status_code == 422
    assert patch(client, root, task, due_time="10:00", timezone=ZONE).json()["due_time"] == "10:00"
    # a time names its zone even when the task has one
    assert patch(client, root, task, start_time="09:00").status_code == 422
    assert patch(client, root, task, start_time="11:00", timezone=ZONE).status_code == 422
    assert patch(client, root, task, start_time="09:00", timezone=ZONE).status_code == 200
    assert patch(client, root, task, timezone=None).status_code == 422
    # changing the zone needs every time that stays
    assert patch(client, root, task, due_time="12:00", timezone="Europe/Madrid").status_code == 422
    moved = patch(client, root, task, start_time="09:00", due_time="12:00", timezone="Europe/Madrid")
    assert moved.json()["timezone"] == "Europe/Madrid"
    # clearing a date clears its time; with the last time goes the zone
    cleared = patch(client, root, task, start_date="").json()
    assert (cleared["start_time"], cleared["due_time"], cleared["timezone"]) == (None, "12:00", "Europe/Madrid")
    cleared = patch(client, root, task, due_time="").json()
    assert (cleared["due_date"], cleared["due_time"], cleared["timezone"]) == ("2027-03-10", None, None)
    patch(client, root, task, due_time="12:00", timezone=ZONE)
    assert patch(client, root, task, due_date=None, due_time="12:00", timezone=ZONE).status_code == 422
    cleared = patch(client, root, task, due_date=None).json()
    assert (cleared["due_time"], cleared["timezone"]) == (None, None)


def test_a_due_time_makes_it_overdue_once_it_passes(client, root):
    slug = make_project(client, root)["slug"]
    now = datetime.now(UTC)
    for title, moment in (("passed", now - timedelta(hours=1)), ("ahead", now + timedelta(hours=1))):
        # written in a zone far from UTC: the moment decides, not the date
        local = moment.astimezone(ZoneInfo("Pacific/Kiritimati"))
        make_task(
            client, root, slug, title, due_date=local.date().isoformat(), due_time=local.strftime("%H:%M"),
            timezone="Pacific/Kiritimati",
        )  # fmt: skip
    # the caller's date does not matter for a timed task
    for today in ("2020-01-01", "2035-01-01"):
        found = client.get("/tasks", headers=root, params={"project": slug, "due": "overdue", "today": today}).json()
        assert [t["title"] for t in found["items"]] == ["passed"]
        project = client.get(f"/projects/{slug}", headers=root, params={"today": today}).json()
        assert project["overdue"] == 1
    before = client.get("/stats", headers=root).json()["overdue"]
    sql("DELETE FROM cerebro_planner.tasks WHERE title = 'passed' AND due_time IS NOT NULL")
    assert client.get("/stats", headers=root).json()["overdue"] == before - 1


def test_the_soonest_moment_of_a_day_goes_first(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug, "all day", due_date="2027-03-10")
    make_task(client, root, slug, "late", due_date="2027-03-10", due_time="18:00", timezone=ZONE)
    make_task(client, root, slug, "early", due_date="2027-03-10", due_time="08:00", timezone=ZONE)
    for order in ("due", "manual"):
        found = client.get("/tasks", headers=root, params={"project": slug, "order": order}).json()
        assert [t["title"] for t in found["items"]] == ["early", "late", "all day"]
