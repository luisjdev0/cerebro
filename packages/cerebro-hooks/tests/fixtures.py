"""The app under test, against the ephemeral database, with the network replaced."""

from __future__ import annotations

import time

import httpx
import pytest
from cerebro_hooks.api import create_app
from cerebro_hooks.config import get_settings
from fastapi.testclient import TestClient

from .helpers import sql


class Network:
    """What webhooks and the runner answer. `handler` replaces the default 200."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.handler = lambda request: httpx.Response(200, text="ok")

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        self.requests.append(request)
        result = self.handler(request)
        if hasattr(result, "__await__"):
            result = await result
        return streaming(result)


def streaming(response: httpx.Response) -> httpx.Response:
    """As a network response arrives: unread. `MockTransport` hands them over already consumed."""
    return httpx.Response(response.status_code, headers=response.headers, stream=httpx.ByteStream(response.content))


@pytest.fixture()
def net() -> Network:
    return Network()


@pytest.fixture()
def client(net):
    with TestClient(create_app()) as client:
        sql("DELETE FROM cerebro_hooks.hooks")
        sql("DELETE FROM cerebro_hooks.scripts")
        scheduler = client.app.state.scheduler
        scheduler.webhook_transport = scheduler.runner_transport = httpx.MockTransport(net)
        yield client


@pytest.fixture()
def root() -> dict[str, str]:
    return {"Authorization": f"Bearer {get_settings().api_token}"}


def tick(client, now=None) -> int:
    """One scheduler pass, waiting for the runs it starts."""
    scheduler = client.app.state.scheduler

    async def run():
        started = await scheduler.tick(now)
        await scheduler.join()
        return started

    return client.portal.call(run)


def wait_run(client, headers, hook: str, run_id: str, timeout: float = 10) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(f"/hooks/{hook}/runs/{run_id}", headers=headers).json()
        if run["status"] != "running" or time.monotonic() > deadline:
            return run
        time.sleep(0.05)
