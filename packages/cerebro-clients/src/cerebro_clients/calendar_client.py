"""`CalendarClient`: 1:1 wrapper over the cerebro-calendar HTTP API.

Same criterion as the other clients: no business logic, each method makes one request and
returns the decoded JSON or lets `CerebroAPIError`/`CerebroConnectionError` propagate. The
`**fields` methods send exactly the fields given. The feed itself (`GET /feed/{token}.ics`) has no
method: it is for calendar applications.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from cerebro_clients.base import BaseClient
from cerebro_clients.config import agent_name, calendar_base_url, calendar_token

# Importing or refreshing waits for the source to answer.
SYNC_TIMEOUT_SECONDS = 90.0


def _ref(value: str) -> str:
    """An id as one path segment."""
    return quote(value, safe="")


class CalendarClient(BaseClient):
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
            base_url or calendar_base_url(),
            token if token is not None else calendar_token(),
            agent or agent_name(),
            timeout=timeout,
            transport=transport,
        )

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    # --------------------------------------------------------------------- calendars

    def list_calendars(self) -> dict[str, Any]:
        return self._request("GET", "/calendars").json()

    def get_calendar(self, calendar_id: str) -> dict[str, Any]:
        return self._request("GET", f"/calendars/{_ref(calendar_id)}").json()

    def create_calendar(self, name: str, **fields: Any) -> dict[str, Any]:
        return self._request("POST", "/calendars", json={"name": name, **fields}).json()

    def import_calendar(self, name: str, url: str, **fields: Any) -> dict[str, Any]:
        body = {"name": name, "url": url, **fields}
        return self._request("POST", "/calendars/import", json=body, timeout=SYNC_TIMEOUT_SECONDS).json()

    def update_calendar(self, calendar_id: str, **fields: Any) -> dict[str, Any]:
        return self._request(
            "PATCH", f"/calendars/{_ref(calendar_id)}", json=fields, timeout=SYNC_TIMEOUT_SECONDS
        ).json()

    def delete_calendar(self, calendar_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/calendars/{_ref(calendar_id)}").json()

    def sync_calendar(self, calendar_id: str) -> dict[str, Any]:
        return self._request("POST", f"/calendars/{_ref(calendar_id)}/sync", timeout=SYNC_TIMEOUT_SECONDS).json()

    # --------------------------------------------------------------------- items and events

    def list_items(
        self,
        *,
        start: str | None = None,
        end: str | None = None,
        timezone: str | None = None,
        sources: list[str] | None = None,
        calendar_id: str | None = None,
        q: str | None = None,
        mine: bool = False,
    ) -> dict[str, Any]:
        given = {
            "start": start, "end": end, "timezone": timezone, "sources": sources,
            "calendar_id": calendar_id, "q": q, "mine": True if mine else None,
        }  # fmt: skip
        return self._request("GET", "/items", params={k: v for k, v in given.items() if v is not None}).json()

    def get_event(self, event_id: str) -> dict[str, Any]:
        return self._request("GET", f"/events/{_ref(event_id)}").json()

    def create_event(self, title: str, start: str, **fields: Any) -> dict[str, Any]:
        return self._request("POST", "/events", json={"title": title, "start": start, **fields}).json()

    def update_event(self, event_id: str, **fields: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/events/{_ref(event_id)}", json=fields).json()

    def delete_event(self, event_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/events/{_ref(event_id)}").json()

    # --------------------------------------------------------------------- feed

    def get_feed(self) -> dict[str, Any]:
        return self._request("GET", "/feed").json()

    def set_feed(self, **fields: Any) -> dict[str, Any]:
        return self._request("PUT", "/feed", json=fields).json()

    def rotate_feed(self) -> dict[str, Any]:
        return self._request("POST", "/feed/rotate").json()

    def delete_feed(self) -> dict[str, Any]:
        return self._request("DELETE", "/feed").json()

    # --------------------------------------------------------------------- connected accounts

    def list_providers(self) -> dict[str, Any]:
        return self._request("GET", "/providers").json()

    def list_connections(self) -> dict[str, Any]:
        return self._request("GET", "/connections").json()

    def start_connection(self, provider: str) -> dict[str, Any]:
        return self._request("POST", "/connections/oauth/start", json={"provider": provider}).json()

    def complete_connection(self, **fields: Any) -> dict[str, Any]:
        """`callback_url`, or `code` and `state`."""
        return self._request("POST", "/connections/oauth/complete", json=fields, timeout=SYNC_TIMEOUT_SECONDS).json()

    def connect_caldav(self, server_url: str, username: str, password: str) -> dict[str, Any]:
        body = {"server_url": server_url, "username": username, "password": password}
        return self._request("POST", "/connections/caldav", json=body, timeout=SYNC_TIMEOUT_SECONDS).json()

    def list_account_calendars(self, connection_id: str) -> dict[str, Any]:
        path = f"/connections/{_ref(connection_id)}/calendars"
        return self._request("GET", path, timeout=SYNC_TIMEOUT_SECONDS).json()

    def add_account_calendar(self, connection_id: str, remote_id: str, **fields: Any) -> dict[str, Any]:
        body = {"remote_id": remote_id, **fields}
        path = f"/connections/{_ref(connection_id)}/calendars"
        return self._request("POST", path, json=body, timeout=SYNC_TIMEOUT_SECONDS).json()

    def sync_connection(self, connection_id: str) -> dict[str, Any]:
        path = f"/connections/{_ref(connection_id)}/sync"
        return self._request("POST", path, timeout=SYNC_TIMEOUT_SECONDS).json()

    def delete_connection(self, connection_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/connections/{_ref(connection_id)}", timeout=SYNC_TIMEOUT_SECONDS).json()

    # --------------------------------------------------------------------- integrations (administrators)

    def list_integrations(self) -> dict[str, Any]:
        return self._request("GET", "/integrations").json()

    def set_integration(self, provider: str, client_id: str, **fields: Any) -> dict[str, Any]:
        body = {"client_id": client_id, **fields}
        return self._request("PUT", f"/integrations/{_ref(provider)}", json=body).json()

    def delete_integration(self, provider: str) -> dict[str, Any]:
        return self._request("DELETE", f"/integrations/{_ref(provider)}").json()

    def create_certificate(self) -> dict[str, Any]:
        return self._request("POST", "/integrations/microsoft/certificate").json()

    def get_certificate(self, *, pending: bool = False) -> str:
        params = {"pending": "true"} if pending else {}
        return self._request("GET", "/integrations/microsoft/certificate", params=params).text

    def activate_certificate(self) -> dict[str, Any]:
        return self._request("POST", "/integrations/microsoft/certificate/activate").json()
