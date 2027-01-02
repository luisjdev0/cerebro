"""PlannerClient sends exactly one request per method, as the API expects it."""

from __future__ import annotations

import json

import httpx
import pytest

from cerebro_clients import CerebroAPIError, PlannerClient


def client_and_requests(status: int = 200):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"detail": "no"} if status >= 400 else {})

    return PlannerClient("http://planner.test", "tok", transport=httpx.MockTransport(handler)), seen


CALLS = [
    (lambda c: c.create_project("web", "Web", stages=[{"name": "A"}]), "POST", "/projects", {},
     {"slug": "web", "name": "Web", "stages": [{"name": "A"}]}),
    (lambda c: c.list_projects(), "GET", "/projects", {"limit": "50", "offset": "0"}, None),
    (lambda c: c.list_projects(include_archived=True, limit=2), "GET", "/projects",
     {"limit": "2", "offset": "0", "include_archived": "true"}, None),
    (lambda c: c.get_project("web"), "GET", "/projects/web", {}, None),
    (lambda c: c.update_project("web", target_date=""), "PATCH", "/projects/web", {}, {"target_date": ""}),
    (lambda c: c.archive_project("web"), "POST", "/projects/web/archive", {}, None),
    (lambda c: c.unarchive_project("web"), "POST", "/projects/web/unarchive", {}, None),
    (lambda c: c.delete_project("web", force=True), "DELETE", "/projects/web", {"force": "true"}, None),
    (lambda c: c.add_stage("web", "A", position=0), "POST", "/projects/web/stages", {}, {"name": "A", "position": 0}),
    (lambda c: c.update_stage("web", "s1", position=0), "PATCH", "/projects/web/stages/s1", {}, {"position": 0}),
    (lambda c: c.delete_stage("web", "s1"), "DELETE", "/projects/web/stages/s1", {}, None),
    (lambda c: c.get_board("web", stage="A"), "GET", "/projects/web/board", {"limit": "100", "stage": "A"}, None),
    (lambda c: c.get_stage_view("web"), "GET", "/projects/web/stages", {"limit": "100"}, None),
    (lambda c: c.get_timeline(), "GET", "/timeline", {}, None),
    (lambda c: c.get_timeline(project="web"), "GET", "/timeline", {"project": "web"}, None),
    (lambda c: c.create_task("web", "T", status="done"), "POST", "/projects/web/tasks", {}, {"title": "T", "status": "done"}),
    (lambda c: c.list_tasks(due="overdue"), "GET", "/tasks", {"limit": "50", "offset": "0", "due": "overdue"}, None),
    (lambda c: c.get_task("t1"), "GET", "/tasks/t1", {}, None),
    (lambda c: c.update_task("t1", due_date=""), "PATCH", "/tasks/t1", {}, {"due_date": ""}),
    (lambda c: c.move_task("t1", status="done"), "POST", "/tasks/t1/move", {}, {"status": "done"}),
    (lambda c: c.delete_task("t1"), "DELETE", "/tasks/t1", {}, None),
    (lambda c: c.size(project="web"), "GET", "/size", {"top": "10", "project": "web"}, None),
    (lambda c: c.get_stats(), "GET", "/stats", {}, None),
]


@pytest.mark.parametrize(("call", "method", "path", "params", "body"), CALLS)
def test_requests(call, method, path, params, body):
    client, seen = client_and_requests()
    call(client)
    [request] = seen
    assert (request.method, request.url.path, dict(request.url.params)) == (method, path, params)
    assert request.headers["Authorization"] == "Bearer tok"
    assert (json.loads(request.content) if request.content else None) == body


def test_several_statuses_are_repeated():
    client, seen = client_and_requests()
    client.list_tasks(status=["pending", "blocked"])
    assert seen[0].url.params.get_list("status") == ["pending", "blocked"]


def test_errors_are_raised():
    client, _ = client_and_requests(409)
    with pytest.raises(CerebroAPIError) as error:
        client.get_project("web")
    assert error.value.status_code == 409
