"""A project's status and each person's own order of the list."""

from __future__ import annotations

from .helpers import make_project, person
from .test_planner import client, get, root  # noqa: F401 - fixtures


def slugs(client, headers, **params) -> list[str]:
    return [p["slug"] for p in get(client, headers, "/projects", **params)["items"]]


def test_status_starts_active_changes_and_filters(client):
    owner, _ = person()
    project = make_project(client, owner)
    assert project["status"] == "active"
    resp = client.patch(f"/projects/{project['slug']}", headers=owner, json={"status": "paused"})
    assert resp.status_code == 200 and resp.json()["status"] == "paused"
    assert slugs(client, owner, status="paused") == [project["slug"]]
    assert slugs(client, owner, status="active") == []
    for wrong in ("stopped", None):
        assert client.patch(f"/projects/{project['slug']}", headers=owner, json={"status": wrong}).status_code == 422


def test_only_who_may_modify_changes_the_status(client, root):  # noqa: F811
    owner, _ = person()
    project = make_project(client, owner)
    other, _ = person()
    resp = client.patch(f"/projects/{project['slug']}", headers=other, json={"status": "done"})
    assert resp.status_code in (403, 404)
    assert client.patch(f"/projects/{project['slug']}", headers=root, json={"status": "done"}).status_code == 200


def test_the_order_of_the_list_is_each_persons(client, root):  # noqa: F811
    owner, _ = person()
    first, second, third = (make_project(client, owner)["slug"] for _ in range(3))
    assert slugs(client, owner) == [first, second, third]
    assert client.post(f"/projects/{third}/rank", headers=owner, json={"before_slug": first}).status_code == 204
    assert slugs(client, owner) == [third, first, second]
    assert client.post(f"/projects/{third}/rank", headers=owner, json={}).status_code == 204
    assert slugs(client, owner) == [first, second, third]
    client.post(f"/projects/{second}/rank", headers=owner, json={"before_slug": first})
    assert [s for s in slugs(client, root, limit=100) if s in (first, second)] in ([first, second], [])
    assert client.post(f"/projects/{first}/rank", headers=owner, json={"before_slug": first}).status_code == 422
    assert client.post(f"/projects/{first}/rank", headers=owner, json={"before_slug": "nope"}).status_code == 409
