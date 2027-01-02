"""The timeline read: the same rules of who sees and changes what as the other views."""

from __future__ import annotations

from .helpers import group, make_project, make_task, person
from .test_planner import client, get, root  # noqa: F401 - fixtures


def timeline(client, headers, **params) -> dict:
    return get(client, headers, "/timeline", **params)


def project_of(client, headers, slug: str) -> dict:
    return timeline(client, headers, project=slug)["projects"][0]


def test_it_carries_projects_stages_and_task_dates(client, root):
    slug = make_project(client, root, target_date="2027-03-01")["slug"]
    task = make_task(client, root, slug, "Draw", start_date="2027-01-05", due_date="2027-01-09")
    body = timeline(client, root, project=slug)
    assert body["truncated"] is False
    (project,) = body["projects"]
    assert project["slug"] == slug and project["target_date"] == "2027-03-01" and project["can_edit"] is True
    assert [s["name"] for s in project["stages"]] == ["Design", "Build"]
    (found,) = project["stages"][0]["tasks"]
    assert found["id"] == task["id"] and found["start_date"] == "2027-01-05" and found["due_date"] == "2027-01-09"
    assert found["can_edit"] is True and "description" not in found


def test_archived_projects_are_left_out_unless_named_and_are_fixed(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug)
    assert client.post(f"/projects/{slug}/archive", headers=root).status_code == 200
    assert slug not in {p["slug"] for p in timeline(client, root)["projects"]}
    project = project_of(client, root, slug)
    assert project["can_edit"] is False
    assert project["stages"][0]["tasks"][0]["can_edit"] is False


def test_a_user_gets_their_own_and_edits_only_what_is_theirs(client, root):
    creator, _ = person()
    slug = make_project(client, creator)["slug"]
    theirs = make_task(client, creator, slug, "theirs")["id"]

    stranger, stranger_id = person()
    assert slug not in {p["slug"] for p in timeline(client, stranger)["projects"]}
    assert project_of(client, stranger, slug)["stages"][0]["tasks"] == []

    # A group that names the project: read everything in it, change only their own.
    group(stranger_id, projects=[slug])
    own = make_task(client, stranger, slug, "mine")["id"]
    project = next(p for p in timeline(client, stranger)["projects"] if p["slug"] == slug)
    assert project["can_edit"] is False
    assert {t["id"]: t["can_edit"] for t in project["stages"][0]["tasks"]} == {theirs: False, own: True}
    assert project["progress"] == {"done": 0, "total": 2}
    assert project_of(client, creator, slug)["can_edit"] is True


def test_a_read_only_token_edits_nothing(client, root):
    slug = make_project(client, root)["slug"]
    make_task(client, root, slug)
    reader, _ = person("admin", scopes=("read",))
    project = project_of(client, reader, slug)
    assert project["can_edit"] is False
    assert project["stages"][0]["tasks"][0]["can_edit"] is False


def test_project_scopes_narrow_it(client, root):
    inside = make_project(client, root)["slug"]
    outside = make_project(client, root)["slug"]
    me, my_id = person("owner")
    group(my_id, projects=[inside])
    assert {p["slug"] for p in timeline(client, me)["projects"]} == {inside}
    assert client.get("/timeline", headers=me, params={"project": outside}).status_code == 403
    assert client.get("/timeline", headers=root, params={"project": "nope"}).status_code == 404
    assert client.get("/timeline").status_code == 401
