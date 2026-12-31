"""Dates of planner and hooks: each module's own access rules, through the functions it publishes."""

from tests import helpers
import pytest
from cerebro_calendar.api import app
from fastapi.testclient import TestClient
from tests.helpers import ROOT, group, items, person, planner_data, sql, titles


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def dated(client, headers, **params) -> set[tuple[str, str]]:
    found = items(client, headers, sources=["task", "project", "stage"], **params)
    return {(i["source"], i["project"]) for i in found}


def whole(slug: str) -> set[tuple[str, str]]:
    return {("task", slug), ("project", slug), ("stage", slug)}


def feed_text(client, headers, sources=None) -> str:
    link = client.put("/feed", headers=headers, json={"sources": sources})
    assert link.status_code == 200, link.text
    resp = client.get(link.json()["path"].removeprefix("/api/calendar"))
    assert resp.status_code == 200
    return resp.text.replace("\r\n ", "")


def test_a_user_gets_only_their_own(client):
    alice, alice_id = person()
    bob, bob_id = person()
    hers = planner_data(alice_id, title="alice secret")
    his = planner_data(bob_id, title="bob secret")
    assert dated(client, alice) == whole(hers)
    assert dated(client, bob) == whole(his)
    text = feed_text(client, bob)
    assert "bob secret" in text and "alice secret" not in text and hers not in text


def test_a_named_project_is_read_whole_and_is_in_the_feed(client):
    alice, alice_id = person()
    bob, bob_id = person()
    slug = planner_data(alice_id, title="shared task")
    group(alice_id, bob_id, module_scopes={"planner": {"projects": [slug]}})
    assert dated(client, bob) == whole(slug)
    assert dated(client, bob, mine=True) == set()
    assert "shared task" in feed_text(client, bob)
    assert "shared task" not in feed_text(client, bob, sources=["event"])
    # a token limited to other projects leaves it out
    narrowed = helpers.token_for(bob_id, module_scopes={"planner": {"projects": ["other"]}})
    assert dated(client, narrowed) == set()
    # and so does one without the planner module
    assert dated(client, helpers.token_for(bob_id, modules=["calendar"])) == set()


def test_owner_and_admin(client):
    member, member_id = person()
    boss, boss_id = person("owner")
    outsider, outsider_id = person()
    admin, _ = person("admin")
    slug, other = planner_data(member_id), planner_data(outsider_id)
    group(member_id, boss_id)
    found = dated(client, boss)
    assert ("task", slug) in found and ("task", other) not in found
    assert whole(slug) | whole(other) <= dated(client, admin)
    assert whole(slug) | whole(other) <= dated(client, ROOT)
    assert dated(client, admin, mine=True) == set()
    # the feed is the same calendar: what each one can read
    assert f"stage of {other}" in feed_text(client, admin)
    assert f"stage of {slug}" in feed_text(client, boss)
    # an owner whose groups do not give the planner gets nothing from it
    lone, lone_id = person("owner")
    group(lone_id, member_id, modules=("calendar",))
    assert dated(client, lone) == set()


def test_archived_projects_are_left_out(client):
    me, user_id = person()
    slug = planner_data(user_id)
    sql("UPDATE cerebro_planner.projects SET archived_at = now() WHERE slug = $1", slug)
    assert dated(client, me) == set()


def test_hooks_are_for_administrators_only(client):
    admin, admin_id = person("admin")
    owner, owner_id = person("owner")
    member, _ = person()
    group(owner_id, modules=("calendar", "hooks"))
    name = helpers.unique("hook")
    sql(
        "INSERT INTO cerebro_hooks.hooks (name, kind, cron, timezone, next_run_at, timeout_seconds, command) "
        "VALUES ($1, 'command', '0 9 * * 1', 'UTC', '2027-03-01T09:00:00Z', 30, 'true')",
        name,
    )
    runs = [i["start"] for i in items(client, admin, sources=["hook"]) if i["title"] == name]
    assert runs == [f"2027-03-{d:02}T09:00:00+00:00" for d in (1, 8, 15, 22, 29)]
    assert items(client, admin, sources=["hook"], mine=True) == []
    assert items(client, owner, sources=["hook"]) == []
    assert items(client, member, sources=["hook"]) == []
    assert items(client, helpers.token_for(admin_id, modules=["calendar"]), sources=["hook"]) == []
    assert client.put("/feed", headers=member, json={"sources": ["hook"]}).status_code == 422
    # the function itself refuses them, whatever level is claimed for a user
    assert sql("SELECT * FROM cerebro_hooks.calendar_schedules($1, 'admin', NULL)", owner_id, fetch=True) == []


def test_without_the_other_modules(client):
    me, _ = person("admin")
    sql("ALTER FUNCTION cerebro_planner.calendar_dates RENAME TO calendar_dates_off")
    sql("ALTER FUNCTION cerebro_hooks.calendar_schedules RENAME TO calendar_schedules_off")
    try:
        body = client.get("/items", headers=me).json()
        assert body["unavailable"] == ["task", "project", "stage", "hook"]
        assert feed_text(client, me).startswith("BEGIN:VCALENDAR")
    finally:
        sql("ALTER FUNCTION cerebro_planner.calendar_dates_off RENAME TO calendar_dates")
        sql("ALTER FUNCTION cerebro_hooks.calendar_schedules_off RENAME TO calendar_schedules")
