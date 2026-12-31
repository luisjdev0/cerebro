"""Projects, stages, tasks and the views over them, as the root user."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from cerebro_planner.api import app, end_of_week, stage_state
from cerebro_planner.config import get_settings
from fastapi.testclient import TestClient

from .helpers import make_project, make_task, sql, unique


@pytest.fixture(scope="module")
def client():
    try:
        sql("SELECT 1")
    except OSError as exc:
        pytest.skip(f"PostgreSQL is not reachable: {exc}")
    with TestClient(app) as c:
        yield c


@pytest.fixture
def root():
    return {"Authorization": f"Bearer {get_settings().api_token}"}


def get(client, headers, path: str, **params):
    resp = client.get(path, headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def column(client, headers, slug: str, status: str = "pending", **params) -> list[str]:
    board = get(client, headers, f"/projects/{slug}/board", **params)
    return [t["title"] for c in board["columns"] if c["status"] == status for t in c["tasks"]]


def test_health_needs_no_token_and_the_rest_does(client):
    assert client.get("/health").json() == {"status": "ok"}
    for path in ("/projects", "/tasks", "/stats", "/size"):
        assert client.get(path).status_code == 401, path


@pytest.mark.parametrize(
    ("counts", "state"),
    [((0, 0, 0), "pending"), ((2, 0, 0), "pending"), ((2, 0, 1), "in_progress"), ((2, 1, 1), "in_progress"), ((2, 2, 2), "done")],
)
def test_stage_state(counts, state):
    assert stage_state(*counts) == state


def test_week_ends_on_sunday():
    assert end_of_week(date(2026, 12, 31)) == date(2027, 1, 3)
    assert end_of_week(date(2027, 1, 3)) == date(2027, 1, 3)


def test_project_shows_progress_and_current_stage(client, root):
    project = make_project(
        client, root, target_date="2027-03-01", memory_context="ctx", docs_category="cat", description="What it is"
    )
    assert [s["name"] for s in project["stages"]] == ["Design", "Build"]
    assert project["current_stage"]["name"] == "Design"
    assert (project["memory_context"], project["docs_category"]) == ("ctx", "cat")
    slug = project["slug"]
    first = make_task(client, root, slug)  # no stage: the current one
    assert first["stage"]["name"] == "Design" and first["project"]["slug"] == slug
    make_task(client, root, slug, stage="build", status="blocked", blocked_reason="waiting")
    client.patch(f"/tasks/{first['id']}", headers=root, json={"status": "done"})

    now = get(client, root, f"/projects/{slug}")
    assert now["progress"] == {"done": 1, "total": 2}
    assert now["current_stage"]["name"] == "Build"
    assert now["blocked"] == 1
    assert [s["state"] for s in now["stages"]] == ["done", "in_progress"]
    listed = get(client, root, "/projects", limit=100)
    row = next(p for p in listed["items"] if p["slug"] == slug)
    assert "description" not in row
    # what a card of the portal shows without asking for each project
    assert (row["excerpt"], row["stage_count"], row["current_stage"]["position"]) == ("What it is", 2, 1)


def test_listing_excerpt_is_short_and_null_without_a_description(client, root):
    long = make_project(client, root, description="x" * 500)["slug"]
    bare = make_project(client, root, stages=[])["slug"]
    rows = {p["slug"]: p for p in get(client, root, "/projects", limit=100)["items"]}
    assert rows[long]["excerpt"] == "x" * 200
    assert (rows[bare]["excerpt"], rows[bare]["stage_count"], rows[bare]["current_stage"]) == (None, 0, None)


def test_slug_is_unique_and_shaped(client, root):
    project = make_project(client, root)
    again = client.post("/projects", headers=root, json={"slug": project["slug"], "name": "x"})
    assert again.status_code == 409
    for slug in ("Upper", "with space", "-x", "a/b"):
        assert client.post("/projects", headers=root, json={"slug": slug, "name": "x"}).status_code == 422, slug


def test_edit_and_clear_project_fields(client, root):
    slug = make_project(client, root, target_date="2027-01-01", memory_context="ctx")["slug"]
    resp = client.patch(f"/projects/{slug}", headers=root, json={"name": "New", "target_date": "", "memory_context": None})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["name"], resp.json()["target_date"], resp.json()["memory_context"]) == ("New", None, None)
    assert client.patch(f"/projects/{slug}", headers=root, json={"name": None}).status_code == 422
    assert client.patch(f"/projects/{slug}", headers=root, json={"slug": "other"}).status_code == 422


def test_stages_are_added_reordered_and_deleted(client, root):
    project = make_project(client, root)
    slug = project["slug"]
    added = client.post(f"/projects/{slug}/stages", headers=root, json={"name": "Plan", "position": 0}).json()
    assert [(s["name"], s["position"]) for s in added["stages"]] == [("Plan", 0), ("Design", 1), ("Build", 2)]
    assert client.post(f"/projects/{slug}/stages", headers=root, json={"name": "plan"}).status_code == 409
    plan = added["stages"][0]["id"]
    assert client.patch(f"/projects/{slug}/stages/{plan}", headers=root, json={"name": "Design"}).status_code == 409
    moved = client.patch(f"/projects/{slug}/stages/{plan}", headers=root, json={"position": 9, "name": "Ship"}).json()
    assert [s["name"] for s in moved["stages"]] == ["Design", "Build", "Ship"]
    make_task(client, root, slug, stage="Ship")
    assert client.delete(f"/projects/{slug}/stages/{plan}", headers=root).status_code == 409
    gone = client.delete(f"/projects/{slug}/stages/{plan}", headers=root, params={"force": True})
    assert gone.json()["tasks_deleted"] == 1
    assert [s["position"] for s in get(client, root, f"/projects/{slug}")["stages"]] == [0, 1]


def test_start_dates_cannot_be_after_the_end(client, root):
    bad = {"name": "x", "start_date": "2027-02-02", "target_date": "2027-02-01"}
    assert client.post("/projects", headers=root, json={"slug": unique("p"), "name": "x", "stages": [bad]}).status_code == 422
    project = make_project(client, root)
    slug, stage = project["slug"], project["stages"][0]["id"]
    assert client.post(f"/projects/{slug}/stages", headers=root, json=bad).status_code == 422
    assert client.patch(f"/projects/{slug}/stages/{stage}", headers=root, json={"target_date": "2027-02-01"}).status_code == 200
    assert client.patch(f"/projects/{slug}/stages/{stage}", headers=root, json={"start_date": "2027-02-02"}).status_code == 422
    assert client.patch(f"/projects/{slug}/stages/{stage}", headers=root, json={"start_date": "2027-02-01"}).status_code == 200
    late = {"title": "x", "start_date": "2027-02-02", "due_date": "2027-02-01"}
    assert client.post(f"/projects/{slug}/tasks", headers=root, json=late).status_code == 422
    task = make_task(client, root, slug, start_date="2027-02-01")
    assert client.patch(f"/tasks/{task['id']}", headers=root, json={"due_date": "2027-01-31"}).status_code == 422
    assert client.patch(f"/tasks/{task['id']}", headers=root, json={"due_date": "2027-02-01"}).json()["start_date"] == "2027-02-01"


def test_status_changes_are_stamped_and_recorded(client, root):
    slug = make_project(client, root)["slug"]
    task = make_task(client, root, slug)
    assert task["started_at"] is None and task["completed_at"] is None
    path = f"/tasks/{task['id']}"
    started = client.patch(path, headers=root, json={"status": "in_progress"}).json()
    assert started["started_at"] and not started["completed_at"]
    done = client.post(f"{path}/move", headers=root, json={"status": "done"}).json()
    assert done["completed_at"] and done["started_at"] == started["started_at"]
    reopened = client.patch(path, headers=root, json={"status": "blocked"}).json()
    assert reopened["completed_at"] is None and reopened["started_at"] == started["started_at"]
    assert client.patch(path, headers=root, json={"status": "pending"}).json()["started_at"] is None
    client.patch(path, headers=root, json={"title": "same status, no entry"})
    client.post(f"{path}/move", headers=root, json={})
    history = sql(
        "SELECT from_status, to_status, changed_by FROM cerebro_planner.task_status_history WHERE task_id = $1 ORDER BY id",
        task["id"],
        fetch=True,
    )
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        (None, "pending"), ("pending", "in_progress"), ("in_progress", "done"), ("done", "blocked"), ("blocked", "pending"),
    ]
    assert all(h["changed_by"] for h in history)
    # straight to done: never started, so it says nothing about how long work takes
    quick = make_task(client, root, slug, status="done")
    assert quick["completed_at"] and quick["started_at"] is None


def test_cards_move_between_columns_and_keep_their_order(client, root):
    slug = make_project(client, root)["slug"]
    a, b, c = (make_task(client, root, slug, title) for title in "abc")
    assert column(client, root, slug) == ["a", "b", "c"]
    move = lambda task, **body: client.post(f"/tasks/{task['id']}/move", headers=root, json=body)  # noqa: E731
    assert move(c, before_id=a["id"]).status_code == 200
    assert column(client, root, slug) == ["c", "a", "b"]
    assert move(c).status_code == 200  # no anchor: the end
    assert column(client, root, slug) == ["a", "b", "c"]
    assert move(b, status="in_progress").status_code == 200
    assert move(a, status="in_progress", before_id=b["id"]).status_code == 200
    assert column(client, root, slug, "in_progress") == ["a", "b"]
    assert column(client, root, slug) == ["c"]
    assert move(c, status="pending", before_id=a["id"]).status_code == 409  # `a` is no longer in that column
    # without a column it is a move in the list of the whole project, and the status stays
    assert move(c, before_id=a["id"]).json()["status"] == "pending"
    listed = client.get("/tasks", headers=root, params={"project": slug, "order": "board"}).json()["items"]
    assert [t["title"] for t in listed] == ["c", "a", "b"]
    client.patch(f"/tasks/{c['id']}", headers=root, json={"status": "done"})  # keeps its place
    listed = client.get("/tasks", headers=root, params={"project": slug, "order": "board"}).json()["items"]
    assert [t["title"] for t in listed] == ["c", "a", "b"]
    client.patch(f"/tasks/{c['id']}", headers=root, json={"status": "pending"})
    assert move(c, before_id=c["id"]).status_code == 422
    elsewhere = make_task(client, root, make_project(client, root)["slug"])
    assert move(c, before_id=elsewhere["id"]).status_code == 409


def test_each_caller_orders_their_tasks_without_touching_the_board(client, root):
    slug = make_project(client, root)["slug"]
    a, b, c = (make_task(client, root, slug, title) for title in "abc")

    def mine(order="manual"):
        params = {"project": slug, "status": "pending", "order": order}
        return [t["title"] for t in client.get("/tasks", headers=root, params=params).json()["items"]]

    def rank(task, **body):
        return client.post(f"/tasks/{task['id']}/rank", headers=root, json=body)

    assert rank(c, before_id=a["id"]).status_code == 204
    assert mine() == ["c", "a", "b"]
    assert mine("due") == ["a", "b", "c"]
    assert column(client, root, slug) == ["a", "b", "c"]  # the project's board is its own order
    assert rank(c).status_code == 204
    assert mine() == ["a", "b", "c"]
    assert rank(c, before_id=c["id"]).status_code == 422
    make_task(client, root, slug, "d")
    assert mine() == ["a", "b", "c", "d"]  # not ordered yet: after the ordered ones


def test_blocked_reason_belongs_to_blocked_tasks(client, root):
    slug = make_project(client, root)["slug"]
    assert client.post(f"/projects/{slug}/tasks", headers=root, json={"title": "x", "blocked_reason": "y"}).status_code == 422
    task = make_task(client, root, slug)
    path = f"/tasks/{task['id']}"
    assert client.patch(path, headers=root, json={"blocked_reason": "y"}).status_code == 422
    blocked = client.post(f"{path}/move", headers=root, json={"status": "blocked", "blocked_reason": "y"}).json()
    assert blocked["blocked_reason"] == "y"
    assert client.post(f"{path}/move", headers=root, json={}).json()["blocked_reason"] == "y"
    assert client.patch(path, headers=root, json={"status": "pending"}).json()["blocked_reason"] is None


def test_task_edits(client, root):
    project = make_project(client, root)
    slug = project["slug"]
    task = make_task(client, root, slug, description="d" * 500, due_date="2027-01-01")
    assert task["description"] == "d" * 500 and task["excerpt"] == "d" * 200
    path = f"/tasks/{task['id']}"
    changed = client.patch(path, headers=root, json={"stage": "Build", "due_date": "", "description": None}).json()
    assert (changed["stage"]["name"], changed["due_date"], changed["description"]) == ("Build", None, None)
    assert client.patch(path, headers=root, json={"stage": "nope"}).status_code == 404
    for field in ("title", "status", "stage"):
        assert client.patch(path, headers=root, json={field: None}).status_code == 422, field
    assert client.patch(path, headers=root, json={"position": 1}).status_code == 422
    assert client.delete(path, headers=root).json()["status"] == "deleted"
    assert client.get(path, headers=root).status_code == 404


def test_a_project_without_stages_takes_no_tasks(client, root):
    slug = make_project(client, root, stages=())["slug"]
    assert client.post(f"/projects/{slug}/tasks", headers=root, json={"title": "x"}).status_code == 409


def test_board_filters_by_stage_and_bounds_columns(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug, "a", stage="Design")
    make_task(client, root, slug, "b", stage="Build")
    assert column(client, root, slug, stage="Build") == ["b"]
    board = get(client, root, f"/projects/{slug}/board", limit=1)
    assert [c["status"] for c in board["columns"]] == ["pending", "in_progress", "blocked", "done"]
    assert (board["columns"][0]["total"], len(board["columns"][0]["tasks"])) == (2, 1)


def test_stage_view(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug, "todo", due_date="2027-05-01")
    make_task(client, root, slug, "doing", status="in_progress")
    view = get(client, root, f"/projects/{slug}/stages")
    design, build = view["stages"]
    assert [(t["title"], t["status"], t["due_date"]) for t in design["tasks"]] == [
        ("doing", "in_progress", None), ("todo", "pending", "2027-05-01"),
    ]
    assert (design["state"], design["progress"]) == ("in_progress", {"done": 0, "total": 2})
    assert (build["state"], build["tasks"]) == ("pending", [])
    assert len(get(client, root, f"/projects/{slug}/stages", limit=1)["stages"][0]["tasks"]) == 1


def test_tasks_across_projects_filter_by_status_and_due_date(client, root):
    today = date(2027, 6, 2)  # a Wednesday
    slug = make_project(client, root)["slug"]
    other = make_project(client, root)["slug"]
    for title, days in (("late", -1), ("today", 0), ("sunday", 4), ("monday", 5)):
        make_task(client, root, slug, title, due_date=str(today + timedelta(days=days)))
    make_task(client, root, other, "undated")
    make_task(client, root, other, "finished late", status="done", due_date=str(today - timedelta(days=3)))

    def titles(**params):
        items = get(client, root, "/tasks", today=str(today), limit=100, **params)["items"]
        return [t["title"] for t in items if t["project"]["slug"] in (slug, other)]

    assert titles(project=slug) == ["late", "today", "sunday", "monday"]
    assert titles(project=slug, due="overdue") == ["late"]
    assert titles(project=other, due="overdue") == []  # done is never overdue
    assert titles(project=slug, due="this_week") == ["today", "sunday"]
    assert titles(project=other, due="none") == ["undated"]
    assert titles(project=other, status=["done", "blocked"]) == ["finished late"]
    assert titles(project=slug, stage="Build") == []
    assert client.get("/tasks", headers=root, params={"stage": "Build"}).status_code == 422
    assert client.get("/tasks", headers=root, params={"status": "nope"}).status_code == 422
    assert get(client, root, "/tasks", project=slug, today=str(today), limit=1)["total"] == 4
    assert get(client, root, f"/projects/{slug}", today=str(today))["overdue"] == 1


def test_archived_projects_are_hidden_and_read_only(client, root):
    project = make_project(client, root)
    slug, stage = project["slug"], project["stages"][0]["id"]
    task = make_task(client, root, slug, "kept")
    archived = client.post(f"/projects/{slug}/archive", headers=root)
    assert archived.status_code == 200 and archived.json()["archived_at"]
    assert client.post(f"/projects/{slug}/archive", headers=root).json()["archived_at"] == archived.json()["archived_at"]

    assert slug not in [p["slug"] for p in get(client, root, "/projects", limit=100)["items"]]
    assert task["id"] not in [t["id"] for t in get(client, root, "/tasks", limit=100)["items"]]
    assert [t["title"] for t in get(client, root, "/tasks", project=slug)["items"]] == ["kept"]
    assert column(client, root, slug) == ["kept"]

    for method, path, body in (
        ("POST", f"/projects/{slug}/tasks", {"title": "x"}),
        ("PATCH", f"/tasks/{task['id']}", {"title": "x"}),
        ("POST", f"/tasks/{task['id']}/move", {}),
        ("POST", f"/projects/{slug}/stages", {"name": "x"}),
        ("PATCH", f"/projects/{slug}/stages/{stage}", {"name": "x"}),
        ("DELETE", f"/projects/{slug}/stages/{stage}", None),
    ):
        assert client.request(method, path, headers=root, json=body).status_code == 409, path

    assert client.post(f"/projects/{slug}/unarchive", headers=root).json()["archived_at"] is None
    assert client.patch(f"/tasks/{task['id']}", headers=root, json={"title": "x"}).status_code == 200


def test_deleting_a_project_with_tasks_needs_force(client, root):
    slug = make_project(client, root)["slug"]
    task = make_task(client, root, slug)
    assert client.delete(f"/projects/{slug}", headers=root).status_code == 409
    assert client.delete(f"/projects/{slug}", headers=root, params={"force": True}).json()["tasks_deleted"] == 1
    assert client.get(f"/projects/{slug}", headers=root).status_code == 404
    assert client.get(f"/tasks/{task['id']}", headers=root).status_code == 404
    assert sql("SELECT 1 FROM cerebro_planner.task_status_history WHERE task_id = $1", task["id"], fetch=True) == []


def test_stats_and_size(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug, "abc", description="defg", due_date="2020-01-01")
    stats = get(client, root, "/stats")
    assert set(stats["tasks_by_status"]) == {"pending", "in_progress", "blocked", "done"}
    assert stats["tasks"] == sum(stats["tasks_by_status"].values()) and stats["overdue"] >= 1
    size = get(client, root, "/size", project=slug)
    assert size["totals"] == {"tasks": 1, "chars": 7}
    assert size["top"][0]["title"] == "abc"
