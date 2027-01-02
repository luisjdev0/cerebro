"""The request a webhook sends: retries, redirects, limits."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from cerebro_hooks import execute, secretbox
from cerebro_hooks.config import get_settings

from .fixtures import streaming


def hook(**fields) -> dict:
    return {"method": "POST", "url": "http://a.test/x", "headers": [], "body": "b", "retries": 0, "timeout_seconds": 5, **fields}


def secret(name: str, value: str) -> dict:
    return {"name": name, "value": secretbox.encrypt(get_settings().hooks_secret_key, value), "secret": True}


def run(handler, **fields):
    seen: list[httpx.Request] = []

    async def capture(request):
        await request.aread()
        seen.append(request)
        result = handler(request)
        return streaming(await result if asyncio.iscoroutine(result) else result)

    outcome = asyncio.run(execute.run_webhook(hook(**fields), get_settings(), transport=httpx.MockTransport(capture)))
    return outcome, seen


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(execute.asyncio, "sleep", lambda seconds: real(0))


@pytest.mark.parametrize(("code", "attempts"), [(500, 3), (429, 3), (404, 1), (200, 1)])
def test_what_is_retried(code, attempts):
    outcome, seen = run(lambda r: httpx.Response(code), retries=2)
    assert len(seen) == outcome.attempts == attempts and outcome.http_status == code
    assert outcome.ok is (code == 200)


def test_a_connection_error_is_retried_and_reported():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    outcome, seen = run(refuse, retries=1)
    assert not outcome.ok and len(seen) == 2 and "ConnectError" in outcome.error


def test_the_timeout_covers_the_whole_attempt():
    async def slow(request):
        await asyncio.get_running_loop().create_future()

    outcome, _ = run(slow, timeout_seconds=0.1)
    assert not outcome.ok and "timed out" in outcome.error


@pytest.mark.parametrize("location", ["http://b.test/y", "https://a.test/y", "http://a.test:8080/y"])
def test_a_redirect_to_another_origin_loses_the_secret_headers(location):
    def handler(request):
        if request.url.path == "/x":
            return httpx.Response(307, headers={"location": location, "set-cookie": "s=1"})
        return httpx.Response(200)

    headers = [secret("X-Key", "k3y-value"), {"name": "Cookie", "value": "c=1", "secret": False}, {"name": "X-Ok", "value": "1", "secret": False}]
    outcome, seen = run(handler, headers=headers)
    assert outcome.ok and seen[0].headers["x-key"] == "k3y-value"
    assert "x-key" not in seen[1].headers and "cookie" not in seen[1].headers
    assert seen[1].headers["x-ok"] == "1" and seen[1].content == b"b"


def test_a_redirect_inside_the_origin_keeps_them():
    handler = lambda r: httpx.Response(302, headers={"location": "/y"}) if r.url.path == "/x" else httpx.Response(200)
    outcome, seen = run(handler, headers=[secret("X-Key", "k3y-value")])
    assert outcome.ok and seen[1].headers["x-key"] == "k3y-value"
    assert seen[1].method == "GET" and seen[1].content == b""


def test_redirects_end():
    outcome, seen = run(lambda r: httpx.Response(307, headers={"location": "/x"}))
    assert not outcome.ok and "TooManyRedirects" in outcome.error and len(seen) == execute.MAX_REDIRECTS + 1


def test_the_response_is_truncated():
    outcome, _ = run(lambda r: httpx.Response(200, content=b"a" * 200_000))
    assert outcome.output.endswith("[... truncated]") and len(outcome.output) < execute.MAX_OUTPUT_CHARS + 30


def test_a_secret_encrypted_with_another_key_is_not_sent():
    other = {"name": "X-Key", "value": secretbox.encrypt("another-key-0123456789abcdefghijklmnop", "v"), "secret": True}
    outcome, seen = run(lambda r: httpx.Response(200), headers=[other])
    assert not outcome.ok and not seen and "HOOKS_SECRET_KEY" in outcome.error
