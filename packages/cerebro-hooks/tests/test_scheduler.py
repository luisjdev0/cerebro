"""Claiming due hooks, several processes, restarts and history."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from cerebro_hooks.scheduler import INTERRUPTED, Scheduler

from .fixtures import client, net, root, tick, wait_run  # noqa: F401 - fixtures
from .helpers import make, sql, webhook


def overdue(hook: dict, **delta) -> None:
    sql(
        "UPDATE cerebro_hooks.hooks SET next_run_at = $2 WHERE id = $1",
        hook["id"],
        datetime.now(UTC) - timedelta(**(delta or {"seconds": 1})),
    )


def runs(client, root, hook: dict) -> list[dict]:
    return client.get(f"/hooks/{hook['id']}/runs", headers=root, params={"limit": 200}).json()["items"]


def read(client, root, hook: dict) -> dict:
    return client.get(f"/hooks/{hook['id']}", headers=root).json()


def test_a_missed_hook_runs_once_and_moves_on(client, root, net):
    hook = make(client, root, webhook(cron="* * * * *"))
    overdue(hook, days=3)
    assert tick(client) == 1 and tick(client) == 0
    [run] = runs(client, root, hook)
    assert run["trigger"] == "schedule" and run["status"] == "success" and run["scheduled_for"]
    assert datetime.fromisoformat(read(client, root, hook)["next_run_at"]) > datetime.now(UTC)


def test_a_one_off_disables_itself(client, root):
    hook = make(client, root, webhook(cron=None, run_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()))
    assert tick(client) == 0
    assert tick(client, datetime.now(UTC) + timedelta(hours=2)) == 1
    after = read(client, root, hook)
    assert after["enabled"] is False and after["next_run_at"] is None and after["last_run_status"] == "success"
    sql("UPDATE cerebro_hooks.hooks SET run_at = now() - interval '1 hour' WHERE id = $1", hook["id"])
    again = client.patch(f"/hooks/{hook['id']}", headers=root, json={"enabled": True})
    assert again.status_code == 422 and "future" in again.text


def test_a_disabled_hook_does_not_run(client, root):
    hook = make(client, root, webhook())
    overdue(hook)
    sql("UPDATE cerebro_hooks.hooks SET enabled = false")
    assert tick(client) == 0
    assert client.post(f"/hooks/{hook['id']}/run", headers=root).status_code == 202


def test_a_running_hook_does_not_overlap_and_others_go_on(client, root, net):
    release = {}

    async def slow(request):
        if request.url.path == "/slow":
            release["event"] = release.get("event") or asyncio.Event()
            await release["event"].wait()
        return httpx.Response(200)

    net.handler = slow
    held = make(client, root, webhook(url="http://target.test/slow", cron="* * * * *"))
    quick = make(client, root, webhook())
    run = client.post(f"/hooks/{held['id']}/run", headers=root).json()
    assert client.post(f"/hooks/{held['id']}/run", headers=root).status_code == 409
    overdue(held)
    overdue(quick)
    assert client.portal.call(client.app.state.scheduler.tick) == 1  # only the other one
    wait = client.get(f"/hooks/{quick['id']}/runs", headers=root).json()["items"][0]
    assert wait_run(client, root, quick["id"], wait["id"])["status"] == "success"
    assert len(runs(client, root, held)) == 1
    client.portal.call(lambda: _set(release))
    assert wait_run(client, root, held["id"], run["id"])["status"] == "success"
    assert tick(client) == 1  # now the missed one


async def _set(release):
    release["event"].set()


def test_several_processes_run_each_hook_once(client, root, net):
    hooks = [make(client, root, webhook()) for _ in range(12)]
    for hook in hooks:
        overdue(hook)
    state = client.app.state

    async def race():
        others = [Scheduler(state.pool, state.settings) for _ in range(4)]
        for other in others:
            other.webhook_transport = state.scheduler.webhook_transport
        started = 0
        while True:
            counts = await asyncio.gather(*(s.tick() for s in others))
            for scheduler in others:
                await scheduler.join()
            if not sum(counts):
                return started
            started += sum(counts)

    assert client.portal.call(race) == 12
    assert len(net.requests) == 12
    assert all(len(runs(client, root, h)) == 1 for h in hooks)


def test_concurrency_is_bounded(client, root, net, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "hooks_max_concurrent", 2)
    hooks = [make(client, root, webhook()) for _ in range(3)]
    for hook in hooks:
        overdue(hook)
    assert tick(client) == 2 and tick(client) == 1


def test_a_run_that_stopped_beating_is_marked_failed(client, root):
    hook = make(client, root, webhook())
    sql("INSERT INTO cerebro_hooks.runs (hook_id, trigger, heartbeat_at) VALUES ($1, 'manual', now() - interval '1 hour')", hook["id"])
    tick(client)
    [run] = runs(client, root, hook)
    assert run["status"] == "failed" and run["error"] == INTERRUPTED and run["finished_at"]


def test_stopping_the_service_fails_what_was_running(client, root, net):
    async def forever(request):
        await asyncio.Event().wait()

    net.handler = forever
    hook = make(client, root, webhook())
    client.post(f"/hooks/{hook['id']}/run", headers=root)
    client.portal.call(asyncio.sleep, 0.2)
    client.portal.call(client.app.state.scheduler.stop)
    [run] = runs(client, root, hook)
    assert run["status"] == "failed" and run["error"] == INTERRUPTED


def test_deleting_a_running_hook_gives_the_run_up(client, root, net, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "hooks_heartbeat_seconds", 0.05)

    async def forever(request):
        await asyncio.Event().wait()

    net.handler = forever
    hook = make(client, root, webhook())
    client.post(f"/hooks/{hook['id']}/run", headers=root)
    assert client.delete(f"/hooks/{hook['id']}", headers=root).status_code == 200
    client.portal.call(client.app.state.scheduler.join)
    assert not client.app.state.scheduler.tasks


def test_only_the_last_runs_are_kept(client, root, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "hooks_keep_runs", 3)
    hook = make(client, root, webhook())
    ids = []
    for _ in range(5):
        run = client.post(f"/hooks/{hook['id']}/run", headers=root).json()
        wait_run(client, root, hook["id"], run["id"])
        client.portal.call(client.app.state.scheduler.join)
        ids.append(run["id"])
    assert [r["id"] for r in runs(client, root, hook)] == ids[:1:-1]


def test_the_scheduler_loop_runs_by_itself(net):
    from cerebro_hooks.api import create_app
    from cerebro_hooks.config import get_settings
    from fastapi.testclient import TestClient

    settings = get_settings().model_copy(update={"hooks_scheduler": True, "hooks_tick_seconds": 0.05})
    root = {"Authorization": f"Bearer {settings.api_token}"}
    with TestClient(create_app(settings)) as client:
        sql("DELETE FROM cerebro_hooks.hooks")
        client.app.state.scheduler.webhook_transport = httpx.MockTransport(net)
        hook = make(client, root, webhook())
        overdue(hook)
        for _ in range(100):
            if read(client, root, hook)["last_run_status"] == "success":
                break
            client.portal.call(asyncio.sleep, 0.05)
        assert read(client, root, hook)["last_run_status"] == "success"
