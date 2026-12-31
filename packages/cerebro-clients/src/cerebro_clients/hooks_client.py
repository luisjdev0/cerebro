"""`HooksClient`: 1:1 wrapper over the cerebro-hooks HTTP API.

Same criterion as the other clients: no business logic, each method makes one request and
returns the decoded JSON or lets `CerebroAPIError`/`CerebroConnectionError` propagate. The
`**fields` methods send exactly the fields given: a field set to None (or "") clears it.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from cerebro_clients.base import BaseClient
from cerebro_clients.config import agent_name, hooks_base_url, hooks_token

# A test of a definition holds its request open while it runs.
TEST_GRACE_SECONDS = 30.0
MAX_TEST_SECONDS = 300


def _ref(value: str) -> str:
    """A name or id as one path segment."""
    return quote(value, safe="")


class HooksClient(BaseClient):
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        agent: str | None = None,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ):
        super().__init__(
            base_url or hooks_base_url(),
            token if token is not None else hooks_token(),
            agent or agent_name(),
            timeout=timeout,
            transport=transport,
        )

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    def get_stats(self) -> dict[str, Any]:
        return self._request("GET", "/stats").json()

    def get_runner(self) -> dict[str, Any]:
        return self._request("GET", "/runner").json()

    def preview_schedule(
        self, *, cron: str | None = None, run_at: str | None = None, timezone: str | None = None
    ) -> dict[str, Any]:
        body = {"cron": cron, "run_at": run_at, "timezone": timezone}
        return self._request("POST", "/schedule/preview", json={k: v for k, v in body.items() if v is not None}).json()

    # --------------------------------------------------------------------- hooks

    def list_hooks(self, *, kind: str | None = None, enabled: bool | None = None) -> dict[str, Any]:
        params = {k: v for k, v in {"kind": kind, "enabled": enabled}.items() if v is not None}
        return self._request("GET", "/hooks", params=params).json()

    def get_hook(self, hook: str) -> dict[str, Any]:
        return self._request("GET", f"/hooks/{_ref(hook)}").json()

    def create_hook(self, name: str, kind: str, **fields: Any) -> dict[str, Any]:
        """`fields`: description, enabled, cron, run_at, timezone, timeout_seconds; webhook: method,
        url, headers, body, retries; command: command, script, args."""
        return self._request("POST", "/hooks", json={"name": name, "kind": kind, **fields}).json()

    def update_hook(self, hook: str, **fields: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/hooks/{_ref(hook)}", json=fields).json()

    def delete_hook(self, hook: str) -> dict[str, Any]:
        return self._request("DELETE", f"/hooks/{_ref(hook)}").json()

    def test_hook(self, kind: str, **fields: Any) -> dict[str, Any]:
        """Runs a definition once without saving it, and waits for the result. `fields`: the ones of
        `create_hook` that say what runs, and `secrets_from`."""
        wait = min(fields.get("timeout_seconds") or MAX_TEST_SECONDS, MAX_TEST_SECONDS) + TEST_GRACE_SECONDS
        return self._request("POST", "/hooks/test", json={"kind": kind, **fields}, timeout=wait).json()

    # --------------------------------------------------------------------- runs

    def run_hook(self, hook: str) -> dict[str, Any]:
        return self._request("POST", f"/hooks/{_ref(hook)}/run").json()

    def list_runs(self, hook: str, *, limit: int = 20) -> dict[str, Any]:
        return self._request("GET", f"/hooks/{_ref(hook)}/runs", params={"limit": limit}).json()

    def get_run(self, hook: str, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/hooks/{_ref(hook)}/runs/{_ref(run_id)}").json()

    # --------------------------------------------------------------------- scripts

    def list_scripts(self) -> dict[str, Any]:
        return self._request("GET", "/scripts").json()

    def get_script(self, script: str) -> dict[str, Any]:
        return self._request("GET", f"/scripts/{_ref(script)}").json()

    def create_script(self, name: str, content: str) -> dict[str, Any]:
        return self._request("POST", "/scripts", json={"name": name, "content": content}).json()

    def replace_script(self, script: str, content: str) -> dict[str, Any]:
        return self._request("PUT", f"/scripts/{_ref(script)}", json={"content": content}).json()

    def delete_script(self, script: str) -> dict[str, Any]:
        return self._request("DELETE", f"/scripts/{_ref(script)}").json()
