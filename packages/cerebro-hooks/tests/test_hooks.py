"""Hooks, scripts, previews, tests of a definition and what is never given back."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from .fixtures import client, net, root, tick, wait_run  # noqa: F401 - fixtures
from .helpers import command, make, sql, unique, webhook

SECRET = "Bearer s3cr3t-value-123"


def secret_header(value: str | None = SECRET) -> dict:
    return {"name": "Authorization", "secret": True, **({} if value is None else {"value": value})}


def later(**delta) -> str:
    return (datetime.now(UTC) + timedelta(**(delta or {"days": 1}))).isoformat()


def test_create_list_update_delete(client, root):
    hook = make(client, root, webhook(headers=[{"name": "X-A", "value": "1"}], body='{"a":1}'))
    assert hook["method"] == "POST" and hook["timeout_seconds"] == 30 and hook["retries"] == 0
    assert hook["next_run_at"] and hook["enabled"] and hook["last_run_status"] is None
    listed = client.get("/hooks", headers=root).json()
    assert listed["total"] == 1 and listed["items"][0]["name"] == hook["name"]
    assert "url" not in listed["items"][0]
    for ref in (hook["id"], hook["name"]):
        assert client.get(f"/hooks/{ref}", headers=root).json()["id"] == hook["id"]
    off = client.patch(f"/hooks/{hook['id']}", headers=root, json={"enabled": False}).json()
    assert not off["enabled"] and off["next_run_at"] is None and off["body"] == '{"a":1}'
    on = client.patch(f"/hooks/{hook['id']}", headers=root, json={"enabled": True, "timeout_seconds": 9}).json()
    assert on["next_run_at"] == hook["next_run_at"] and on["timeout_seconds"] == 9 and on["headers"] == hook["headers"]
    assert client.get("/hooks", headers=root, params={"kind": "command"}).json()["total"] == 0
    assert client.delete(f"/hooks/{hook['id']}", headers=root).status_code == 200
    assert client.get(f"/hooks/{hook['id']}", headers=root).status_code == 404


def test_names_are_unique_and_usable_in_a_path(client, root):
    body = webhook(name="Night backup")
    make(client, root, body)
    assert client.post("/hooks", headers=root, json=body).status_code == 409
    other = make(client, root, webhook())
    assert client.patch(f"/hooks/{other['id']}", headers=root, json={"name": "Night backup"}).status_code == 409
    for name in ("a/b", "a?b", "..", "00000000-0000-0000-0000-000000000000", " "):
        assert client.post("/hooks", headers=root, json=webhook(name=name)).status_code == 422, name


@pytest.mark.parametrize(
    "fields",
    [
        {"url": None},
        {"url": "ftp://x/y"},
        {"url": "http://user:pass@host/"},
        {"url": "not a url"},
        {"cron": None},
        {"run_at": "2999-01-01T00:00:00Z"},  # with a cron
        {"cron": None, "run_at": "2000-01-01T00:00:00Z"},
        {"cron": "* * * *"},
        {"timezone": "Mars/Base"},
        {"retries": 4},
        {"timeout_seconds": 0},
        {"command": "id"},
        {"headers": [{"name": "Bad Name", "value": "x"}]},
        {"headers": [{"name": "X-A", "value": "a\r\nb"}]},
        {"headers": [{"name": "X-A"}]},
        {"headers": [{"name": "X-A", "secret": True}]},
        {"headers": [{"name": "X-A", "value": "1"}, {"name": "x-a", "value": "2"}]},
        {"headers": [{"name": "Content-Length", "value": "1"}]},
        {"body": "a\u0000b"},
        {"unknown": 1},
    ],
)
def test_invalid_webhooks(client, root, fields):
    assert client.post("/hooks", headers=root, json=webhook(**fields)).status_code == 422


@pytest.mark.parametrize(
    "fields",
    [{"command": None}, {"script": "a.sh"}, {"command": None, "script": "missing.sh"}, {"args": ["x"]}, {"url": "http://x/"}, {"command": "  "}],
)
def test_invalid_commands(client, root, fields):
    assert client.post("/hooks", headers=root, json=command(**fields)).status_code == 422


def test_run_at_without_an_offset_is_read_in_the_zone(client, root):
    hook = make(client, root, webhook(cron=None, run_at="2999-07-01T09:00:00", timezone="Europe/Madrid"))
    assert hook["run_at"] == hook["next_run_at"] == "2999-07-01T07:00:00Z"
    moved = client.patch(f"/hooks/{hook['id']}", headers=root, json={"cron": "0 1 * * *"}).json()
    assert moved["run_at"] is None and moved["cron"] == "0 1 * * *"
    back = client.patch(f"/hooks/{hook['id']}", headers=root, json={"run_at": later()}).json()
    assert back["cron"] is None and back["run_at"] == back["next_run_at"]


def test_a_secret_is_stored_encrypted_and_never_returned(client, root, net, caplog):
    caplog.set_level("DEBUG")
    net.handler = lambda request: httpx.Response(500, text=f"echo {request.headers['authorization']} s3cr3t-value-123")
    created = make(client, root, webhook(headers=[secret_header(), {"name": "X-Plain", "value": "p"}]))
    assert created["headers"][0] == {"name": "Authorization", "value": None, "secret": True}
    stored = sql("SELECT headers FROM cerebro_hooks.hooks", fetch=True)[0]["headers"]
    assert "s3cr3t" not in stored
    run = client.post(f"/hooks/{created['id']}/run", headers=root).json()
    done = wait_run(client, root, created["id"], run["id"])
    assert net.requests[0].headers["authorization"] == SECRET
    assert done["output"] == "echo *** ***"
    seen = json.dumps([done, client.get(f"/hooks/{created['id']}", headers=root).json()])
    assert "s3cr3t" not in seen and "s3cr3t" not in caplog.text


def test_editing_keeps_a_secret_that_is_not_sent_again(client, root, net):
    hook = make(client, root, webhook(headers=[secret_header()]))
    path = f"/hooks/{hook['id']}"
    edited = client.patch(path, headers=root, json={"headers": [secret_header(None), {"name": "X-B", "value": "2"}]})
    assert edited.status_code == 200
    client.patch(path, headers=root, json={"description": "untouched headers"})
    wait_run(client, root, hook["id"], client.post(f"{path}/run", headers=root).json()["id"])
    assert net.requests[0].headers["authorization"] == SECRET and net.requests[0].headers["x-b"] == "2"
    # Turning the flag off never reveals the stored value.
    bare = client.patch(path, headers=root, json={"headers": [{"name": "Authorization"}]})
    assert bare.status_code == 422


def test_a_validation_error_does_not_echo_the_input(client, root):
    bad = client.post("/hooks", headers=root, json=webhook(headers=[secret_header("s3cr3t\nvalue")]))
    assert bad.status_code == 422 and "s3cr3t" not in bad.text


def test_moving_the_url_to_another_server_asks_for_the_secrets_again(client, root, net):
    hook = make(client, root, webhook(headers=[secret_header()]))
    path = f"/hooks/{hook['id']}"
    elsewhere = {"url": "http://elsewhere.test/in"}
    assert client.patch(path, headers=root, json=elsewhere).status_code == 422
    assert client.patch(path, headers=root, json={**elsewhere, "headers": [secret_header(None)]}).status_code == 422
    assert client.patch(path, headers=root, json={**elsewhere, "headers": [secret_header()]}).status_code == 200
    # Another path of the same server keeps them.
    assert client.patch(path, headers=root, json={"url": "http://elsewhere.test/other"}).status_code == 200


def test_secret_headers_need_the_key(client, root, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "hooks_secret_key", "")
    bad = client.post("/hooks", headers=root, json=webhook(headers=[secret_header()]))
    assert bad.status_code == 422 and "HOOKS_SECRET_KEY" in bad.text


def test_preview(client, root):
    body = {"cron": "0 9 * * *", "timezone": "Europe/Madrid"}
    found = client.post("/schedule/preview", headers=root, json=body).json()["next"]
    assert len(found) == 3 and found == sorted(found)
    once = client.post("/schedule/preview", headers=root, json={"run_at": "2999-01-01T00:00:00Z"}).json()
    assert once["next"] == ["2999-01-01T00:00:00Z"]
    for bad in ({}, {"cron": "bad"}, {"run_at": "2000-01-01T00:00:00Z"}):
        assert client.post("/schedule/preview", headers=root, json=bad).status_code == 422
    assert client.get("/hooks", headers=root).json()["total"] == 0


def test_test_runs_once_and_saves_nothing(client, root, net):
    net.handler = lambda request: httpx.Response(500, text="boom")
    result = client.post(
        "/hooks/test", headers=root, json={"kind": "webhook", "url": "http://target.test/", "retries": 3}
    ).json()
    assert result["status"] == "failed" and result["http_status"] == 500 and result["output"] == "boom"
    assert len(net.requests) == 1
    assert client.get("/hooks", headers=root).json()["total"] == 0
    assert sql("SELECT count(*) AS n FROM cerebro_hooks.runs", fetch=True)[0]["n"] == 0


def test_test_can_use_saved_secrets_only_for_the_same_origin(client, root, net):
    hook = make(client, root, webhook(headers=[secret_header()]))
    body = {"kind": "webhook", "url": "http://target.test/other", "headers": [secret_header(None)], "secrets_from": hook["name"]}
    assert client.post("/hooks/test", headers=root, json=body).json()["status"] == "success"
    assert net.requests[0].headers["authorization"] == SECRET
    elsewhere = client.post("/hooks/test", headers=root, json={**body, "url": "http://elsewhere.test/"})
    assert elsewhere.status_code == 422 and len(net.requests) == 1


def test_scripts(client, root):
    name = f"{unique('s')}.sh"
    created = client.post("/scripts", headers=root, json={"name": name, "content": "echo a\r\n"}).json()
    assert created["content"] == "echo a\n" and created["size_bytes"] == 7 and created["used_by"] == []
    assert client.post("/scripts", headers=root, json={"name": name, "content": "x"}).status_code == 409
    for bad in ({"name": "a.py", "content": "x"}, {"name": "../a.sh", "content": "x"}, {"name": "a.sh", "content": "\u00e9" * 40000}):
        assert client.post("/scripts", headers=root, json=bad).status_code == 422
    hook = make(client, root, command(command=None, script=name, args=["one", "two words"]))
    assert hook["script"] == name and hook["args"] == ["one", "two words"]
    assert client.get("/scripts", headers=root).json()["items"][0]["used_by"] == [hook["name"]]
    assert "content" not in client.get("/scripts", headers=root).json()["items"][0]
    refused = client.delete(f"/scripts/{name}", headers=root)
    assert refused.status_code == 409 and hook["name"] in refused.text
    replaced = client.put(f"/scripts/{created['id']}", headers=root, json={"content": "echo b"}).json()
    assert replaced["content"] == "echo b"
    # From a script to a command line and back.
    changed = client.patch(f"/hooks/{hook['id']}", headers=root, json={"command": "true"}).json()
    assert changed["command"] == "true" and changed["script"] is None and changed["args"] == []
    assert client.delete(f"/scripts/{name}", headers=root).status_code == 200
    assert client.get(f"/scripts/{name}", headers=root).status_code == 404


def test_a_command_goes_to_the_runner(client, root, net):
    net.handler = lambda request: httpx.Response(200, json={"exit_code": 3, "timed_out": False, "output": "no\n"})
    client.post("/scripts", headers=root, json={"name": "job.sh", "content": "exit 3"})
    hook = make(client, root, command(command=None, script="job.sh", args=["x"]))
    run = client.post(f"/hooks/{hook['id']}/run", headers=root).json()
    done = wait_run(client, root, hook["id"], run["id"])
    assert (done["status"], done["exit_code"], done["output"]) == ("failed", 3, "no\n")
    job = json.loads(net.requests[0].content)
    assert job["script"] == "exit 3" and job["args"] == ["x"] and "command" not in job
    assert net.requests[0].headers["authorization"].startswith("Bearer test-runner-secret")


def test_without_a_runner_a_command_can_be_saved_and_its_run_says_why(client, root, net):
    def refuse(request):
        raise httpx.ConnectError("no such host", request=request)

    net.handler = refuse
    runner = client.get("/runner", headers=root).json()
    assert runner["available"] is False and "not running" in runner["detail"]
    hook = make(client, root, command())
    done = wait_run(client, root, hook["id"], client.post(f"/hooks/{hook['id']}/run", headers=root).json()["id"])
    assert done["status"] == "failed" and "profile hooks-runner" in done["error"]
    net.handler = lambda request: httpx.Response(200, json={"status": "ok"})
    assert client.get("/runner", headers=root).json() == {"available": True, "detail": None}


def test_a_weak_runner_secret_counts_as_none(client, root, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "hooks_runner_secret", "short")
    assert "not configured" in client.get("/runner", headers=root).json()["detail"]


def test_stats(client, root, net):
    net.handler = lambda request: httpx.Response(404)
    failing = make(client, root, webhook())
    make(client, root, webhook(enabled=False))
    wait_run(client, root, failing["id"], client.post(f"/hooks/{failing['id']}/run", headers=root).json()["id"])
    stats = client.get("/stats", headers=root).json()
    assert stats == {"hooks": 2, "active": 1, "disabled": 1, "running": 0, "failures_24h": 1}
    listed = {h["id"]: h for h in client.get("/hooks", headers=root).json()["items"]}
    assert listed[failing["id"]]["last_run_status"] == "failed"
    sql("UPDATE cerebro_hooks.runs SET finished_at = now() - interval '25 hours'")
    assert client.get("/stats", headers=root).json()["failures_24h"] == 0
