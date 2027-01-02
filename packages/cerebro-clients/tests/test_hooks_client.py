"""`HooksClient` makes the request each method says."""

from __future__ import annotations

import json

import httpx
import pytest

from cerebro_clients import CerebroAPIError, HooksClient


def client(handler):
    seen: list[httpx.Request] = []

    def capture(request):
        seen.append(request)
        return handler(request)

    return HooksClient("http://hooks", "tok", "agent", transport=httpx.MockTransport(capture)), seen


@pytest.mark.parametrize(
    ("call", "method", "path", "body"),
    [
        (lambda c: c.list_hooks(), "GET", "/hooks", None),
        (lambda c: c.get_hook("Night backup"), "GET", "/hooks/Night%20backup", None),
        (lambda c: c.create_hook("a", "webhook", url="u", cron="c"), "POST", "/hooks", {"name": "a", "kind": "webhook", "url": "u", "cron": "c"}),
        (lambda c: c.update_hook("a", description=None), "PATCH", "/hooks/a", {"description": None}),
        (lambda c: c.delete_hook("a"), "DELETE", "/hooks/a", None),
        (lambda c: c.test_hook("command", command="id"), "POST", "/hooks/test", {"kind": "command", "command": "id"}),
        (lambda c: c.run_hook("a"), "POST", "/hooks/a/run", None),
        (lambda c: c.list_runs("a"), "GET", "/hooks/a/runs?limit=20", None),
        (lambda c: c.get_run("a", "r"), "GET", "/hooks/a/runs/r", None),
        (lambda c: c.preview_schedule(cron="* * * * *"), "POST", "/schedule/preview", {"cron": "* * * * *"}),
        (lambda c: c.get_stats(), "GET", "/stats", None),
        (lambda c: c.get_runner(), "GET", "/runner", None),
        (lambda c: c.list_scripts(), "GET", "/scripts", None),
        (lambda c: c.get_script("a.sh"), "GET", "/scripts/a.sh", None),
        (lambda c: c.create_script("a.sh", "x"), "POST", "/scripts", {"name": "a.sh", "content": "x"}),
        (lambda c: c.replace_script("a.sh", "x"), "PUT", "/scripts/a.sh", {"content": "x"}),
        (lambda c: c.delete_script("a.sh"), "DELETE", "/scripts/a.sh", None),
    ],
)
def test_each_method(call, method, path, body):
    hooks, seen = client(lambda request: httpx.Response(200, json={}))
    call(hooks)
    [request] = seen
    assert (request.method, request.url.raw_path.decode()) == (method, path)
    assert (json.loads(request.content) if request.content else None) == body
    assert request.headers["authorization"] == "Bearer tok"


def test_errors_pass_through():
    hooks, _ = client(lambda request: httpx.Response(403, json={"detail": "no"}))
    with pytest.raises(CerebroAPIError) as caught:
        hooks.list_hooks()
    assert caught.value.status_code == 403 and caught.value.detail == "no"
