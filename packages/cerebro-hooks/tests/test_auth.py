"""The whole module is for administrators, and a token can still narrow itself out of it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from .fixtures import client, net, root  # noqa: F401 - fixtures
from .helpers import make, person, service_token, webhook

READS = ("/hooks", "/stats", "/runner", "/scripts")


def writes(client, headers, hook: str) -> set[int]:
    return {
        client.post("/hooks", headers=headers, json=webhook()).status_code,
        client.post("/hooks/test", headers=headers, json={"kind": "command", "command": "true"}).status_code,
        client.patch(f"/hooks/{hook}", headers=headers, json={"description": "x"}).status_code,
        client.post(f"/hooks/{hook}/run", headers=headers).status_code,
        client.delete(f"/hooks/{hook}", headers=headers).status_code,
        client.post("/scripts", headers=headers, json={"name": "a.sh", "content": "true"}).status_code,
        client.put("/scripts/a.sh", headers=headers, json={"content": "true"}).status_code,
        client.delete("/scripts/a.sh", headers=headers).status_code,
    }


@pytest.mark.parametrize("level", ["user", "owner"])
def test_only_administrators_get_in_even_with_the_module(client, root, level):
    hook = make(client, root, webhook())["name"]
    headers = person(level, modules=["hooks"])
    for path in (*READS, f"/hooks/{hook}", f"/hooks/{hook}/runs"):
        assert client.get(path, headers=headers).status_code == 403, path
    assert client.post("/schedule/preview", headers=headers, json={"cron": "* * * * *"}).status_code == 403
    assert writes(client, headers, hook) == {403}
    service = service_token("owner", ["hooks"])
    assert client.get("/hooks", headers=service).status_code == 403


def test_a_token_that_leaves_the_module_out_is_refused(client, root):
    for headers in (person(modules=["memory", "docs"]), service_token("admin", ["planner"])):
        for path in READS:
            assert client.get(path, headers=headers).status_code == 403, path
    for headers in (person(), person(modules=["hooks"]), service_token("admin", ["hooks"]), root):
        assert client.get("/hooks", headers=headers).status_code == 200


def test_writes_need_the_write_scope(client, root):
    hook = make(client, root, webhook())["name"]
    reader = person(scopes=("read",))
    for path in (*READS, f"/hooks/{hook}"):
        assert client.get(path, headers=reader).status_code == 200, path
    assert client.post("/schedule/preview", headers=reader, json={"cron": "* * * * *"}).status_code == 200
    assert writes(client, reader, hook) == {403}


def test_a_missing_wrong_or_expired_token_is_401(client):
    expired = person(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    for headers in ({}, {"Authorization": "Bearer nope"}, expired):
        assert client.get("/hooks", headers=headers).status_code == 401
    assert client.get("/health").status_code == 200


def test_the_author_is_recorded(client, root):
    assert make(client, {**root, "X-Agent-Name": "an-agent"}, webhook())["created_by"] == "an-agent"
    someone = make(client, {**person(), "X-Agent-Name": "an-agent"}, webhook())
    assert someone["created_by"].startswith("person-")
