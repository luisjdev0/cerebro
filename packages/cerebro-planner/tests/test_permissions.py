"""Who sees and changes what: module and project scopes, ownership, sharing, project creators."""

from __future__ import annotations

import pytest

from .helpers import group, make_project, make_task, person, unique
from .test_planner import client, get, root  # noqa: F401 - fixtures


def slugs(client, headers) -> set[str]:
    return {p["slug"] for p in get(client, headers, "/projects", limit=100)["items"]}


def ids(client, headers, **params) -> set[str]:
    return {t["id"] for t in get(client, headers, "/tasks", limit=100, **params)["items"]}


def writes(client, headers, task: dict) -> set[int]:
    path = f"/tasks/{task['id']}"
    return {
        client.patch(path, headers=headers, json={"title": "x"}).status_code,
        client.post(f"{path}/move", headers=headers, json={}).status_code,
        client.delete(path, headers=headers).status_code,
    }


def test_the_module_must_be_allowed(client):
    for level, modules in (("user", ["docs"]), ("owner", None)):  # an owner with no group has nothing
        headers, _ = person(level, modules=modules)
        assert client.get("/projects", headers=headers).status_code == 403
    admin, _ = person("admin", modules=["docs"], projects=[])  # administrators are never scoped
    assert client.get("/projects", headers=admin).status_code == 200


def test_a_read_only_token_changes_nothing(client, root):
    slug = make_project(client, root)["slug"]
    reader, _ = person("admin", scopes=("read",))
    assert client.get(f"/projects/{slug}", headers=reader).status_code == 200
    assert client.post(f"/projects/{slug}/tasks", headers=reader, json={"title": "x"}).status_code == 403


def test_project_scopes_narrow_everything(client, root):
    inside = make_project(client, root)["slug"]
    outside = make_project(client, root)["slug"]
    task = make_task(client, root, outside)
    me, my_id = person("owner")
    group(my_id, projects=[inside])
    assert slugs(client, me) == {inside}
    for path in (f"/projects/{outside}", f"/projects/{outside}/board", f"/projects/{outside}/stages"):
        assert client.get(path, headers=me).status_code == 403, path
    assert client.get("/tasks", headers=me, params={"project": outside}).status_code == 403
    assert client.get(f"/tasks/{task['id']}", headers=me).status_code == 404
    assert client.get("/size", headers=me, params={"project": outside}).status_code == 403
    assert client.post("/projects", headers=me, json={"slug": unique("p"), "name": "x"}).status_code == 403


def test_a_user_sees_only_their_own_tasks(client, root):
    creator, _ = person()
    project = make_project(client, creator)
    slug = project["slug"]
    mine = make_task(client, creator, slug, "mine", status="done")
    me, _ = person()
    assert slug not in slugs(client, me)  # not mine, not shared, nothing of mine in it
    theirs = get(client, me, f"/projects/{slug}")  # but its exact slug works
    assert theirs["progress"] == {"done": 0, "total": 0}
    assert client.get(f"/tasks/{mine['id']}", headers=me).status_code == 404
    assert writes(client, me, mine) == {404}
    own = make_task(client, me, slug, "own")  # adding content is not modifying the project
    assert slug in slugs(client, me)
    assert ids(client, me) == {own["id"]}
    assert get(client, me, "/stats")["tasks"] == 1
    # the creator of the project does not see it either: tasks follow the ownership gate
    assert ids(client, creator, project=slug) == {mine["id"]}
    # someone else's task cannot be used to place one's own
    assert client.post(f"/tasks/{own['id']}/move", headers=me, json={"before_id": mine["id"]}).status_code == 404


def test_a_group_naming_a_project_shares_it_read_only_with_a_user(client, root):
    project = make_project(client, root)
    slug = project["slug"]
    task = make_task(client, root, slug)
    me, my_id = person()
    group(my_id, projects=[slug])
    assert slug in slugs(client, me)
    assert ids(client, me) == {task["id"]}
    assert get(client, me, f"/tasks/{task['id']}")["id"] == task["id"]
    assert get(client, me, f"/projects/{slug}")["progress"]["total"] == 1
    assert writes(client, me, task) == {403}
    own = make_task(client, me, slug, "own")
    assert client.patch(f"/tasks/{own['id']}", headers=me, json={"status": "done"}).status_code == 200
    # a shared card can be the place to drop one's own on
    assert client.post(f"/tasks/{own['id']}/move", headers=me, json={"status": "pending", "before_id": task["id"]}).status_code == 200


@pytest.mark.parametrize("projects", [None, []])
def test_a_whole_module_grant_shares_nothing_with_a_user(client, root, projects):
    slug = make_project(client, root)["slug"]
    task = make_task(client, root, slug)
    me, my_id = person()
    group(my_id, projects=projects)
    assert client.get(f"/tasks/{task['id']}", headers=me).status_code == 404


def test_an_owner_reaches_the_tasks_of_their_group(client, root):
    creator, creator_id = person("owner")
    mate, mate_id = person("owner")
    stranger, stranger_id = person("owner")
    group(creator_id, mate_id)
    group(stranger_id)
    slug = make_project(client, creator)["slug"]
    task = make_task(client, creator, slug)
    assert get(client, mate, f"/tasks/{task['id']}")["title"] == "Task"
    assert client.patch(f"/tasks/{task['id']}", headers=mate, json={"status": "done"}).status_code == 200
    assert client.get(f"/tasks/{task['id']}", headers=stranger).status_code == 404
    assert get(client, stranger, f"/projects/{slug}")["progress"]["total"] == 0
    admin, _ = person("admin")
    assert client.patch(f"/tasks/{task['id']}", headers=admin, json={"title": "x"}).status_code == 200
    # group access does not extend to the project itself
    for method, path, body in (
        ("PATCH", f"/projects/{slug}", {"name": "x"}),
        ("POST", f"/projects/{slug}/archive", None),
        ("DELETE", f"/projects/{slug}?force=true", None),
        ("POST", f"/projects/{slug}/stages", {"name": "x"}),
    ):
        assert client.request(method, path, headers=mate, json=body).status_code == 403, path
    assert client.patch(f"/projects/{slug}", headers=creator, json={"name": "mine"}).status_code == 200
    assert client.patch(f"/projects/{slug}", headers=admin, json={"name": "admin"}).status_code == 200
    assert client.delete(f"/projects/{slug}", headers=creator, params={"force": True}).status_code == 200


def test_a_project_without_creator_is_admin_only(client, root):
    slug = make_project(client, root)["slug"]
    me, _ = person()
    assert client.patch(f"/projects/{slug}", headers=me, json={"name": "x"}).status_code == 403


def test_a_slug_named_by_a_group_is_reserved(client, root):
    slug = unique("p")
    group(projects=[slug])
    me, _ = person()
    assert client.post("/projects", headers=me, json={"slug": slug, "name": "x"}).status_code == 409
    admin, _ = person("admin")
    assert client.post("/projects", headers=admin, json={"slug": slug, "name": "x"}).status_code == 201
