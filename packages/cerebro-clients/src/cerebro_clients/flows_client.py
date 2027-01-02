"""`FlowsClient`: 1:1 wrapper over the cerebro-flows HTTP API.

Same criterion as `DocsClient`/`MemoryClient` (see their docstrings): zero business
logic, each method makes one request and returns the decoded JSON or lets
`CerebroAPIError`/`CerebroConnectionError` propagate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from cerebro_clients.base import BaseClient
from cerebro_clients.config import agent_name, flows_base_url, flows_token


class FlowsClient(BaseClient):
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
            base_url or flows_base_url(),
            token if token is not None else flows_token(),
            agent or agent_name(),
            timeout=timeout,
            transport=transport,
        )

    # --------------------------------------------------------------------- health

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    # --------------------------------------------------------------------- categories

    def create_category(self, slug: str, code: str, name: str, *, description: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"slug": slug, "code": code, "name": name}
        if description is not None:
            body["description"] = description
        return self._request("POST", "/categories", json=body).json()

    def list_categories(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        params = {"include_archived": True} if include_archived else None
        return self._request("GET", "/categories", params=params).json()

    def archive_category(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/categories/{slug}/archive").json()

    def unarchive_category(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/categories/{slug}/unarchive").json()

    def archive_flow(self, code: str) -> dict[str, Any]:
        return self._request("POST", f"/flows/{code}/archive").json()

    def unarchive_flow(self, code: str) -> dict[str, Any]:
        return self._request("POST", f"/flows/{code}/unarchive").json()

    def create_export_link(self, slug: str) -> dict[str, Any]:
        """A single-use link that downloads the export without a token: `path`, `expires_at`."""
        return self._request("POST", f"/categories/{slug}/export-link").json()

    def create_import_link(
        self,
        *,
        slug: str | None = None,
        name: str | None = None,
        code: str | None = None,
        existing: str = "skip",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """A single-use link that takes the `.zip` with `PUT` and imports it with these options."""
        body = {"slug": slug, "name": name, "code": code, "existing": existing, "dry_run": dry_run}
        return self._request("POST", "/categories/import-link", json=body).json()

    def export_category(self, slug: str, dest: Path) -> None:
        """Saves the category's `.zip` (flows the caller can read) to `dest`."""
        self._stream_to_file("GET", f"/categories/{slug}/export", dest)

    def import_category(
        self,
        data: bytes,
        *,
        slug: str | None = None,
        name: str | None = None,
        code: str | None = None,
        existing: str = "skip",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """`data` is the `.zip` of a category export; `existing` is `skip` or `replace`."""
        params: dict[str, Any] = {"existing": existing, "dry_run": dry_run}
        if slug is not None:
            params["slug"] = slug
        if name is not None:
            params["name"] = name
        if code is not None:
            params["code"] = code
        return self._request(
            "POST",
            "/categories/import",
            params=params,
            content=data,
            headers={"Content-Type": "application/zip"},
            timeout=300.0,  # a large category is saved in one request
        ).json()

    # --------------------------------------------------------------------- flow definitions

    def validate_flow(self, yaml_content: str) -> dict[str, Any]:
        return self._request("POST", "/flows/validate", json={"yaml_content": yaml_content}).json()

    def create_flow(self, category: str, yaml_content: str, *, code: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"category": category, "yaml_content": yaml_content}
        if code is not None:
            body["code"] = code
        return self._request("POST", "/flows", json=body).json()

    def get_flow(self, code: str) -> dict[str, Any]:
        return self._request("GET", f"/flows/{code}").json()

    def get_flow_diagram(self, code: str, *, version: int | None = None) -> dict[str, Any]:
        """Mermaid flowchart of the flow's complete definition (current version unless `version` is given)."""
        params: dict[str, Any] = {"format": "mermaid"}
        if version is not None:
            params["version"] = version
        return self._request("GET", f"/flows/{code}/diagram", params=params).json()

    def list_flows(
        self,
        *,
        category: str | None = None,
        limit: int = 20,
        offset: int = 0,
        view: str = "full",
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        """`view="summary"` returns `size_chars` instead of `yaml_content`."""
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if category is not None:
            params["category"] = category
        if view != "full":
            params["view"] = view
        if include_archived:
            params["include_archived"] = True
        return self._request("GET", "/flows", params=params).json()

    def update_flow(self, code: str, yaml_content: str) -> dict[str, Any]:
        return self._request("PATCH", f"/flows/{code}", json={"yaml_content": yaml_content}).json()

    def delete_flow(self, code: str) -> dict[str, Any]:
        return self._request("DELETE", f"/flows/{code}").json()

    # --------------------------------------------------------------------- execution engine

    def start_flow(self, code: str) -> dict[str, Any]:
        return self._request("POST", f"/flows/{code}/start").json()

    def next_step(self, run_id: str, *, decision: str | None = None) -> dict[str, Any]:
        return self._request("POST", f"/runs/{run_id}/next", json={"decision": decision}).json()

    def approve_checkpoint(self, run_id: str) -> dict[str, Any]:
        return self._request("POST", f"/runs/{run_id}/approve-checkpoint").json()

    def reject_checkpoint(self, run_id: str, reason: str) -> dict[str, Any]:
        return self._request("POST", f"/runs/{run_id}/reject-checkpoint", json={"reason": reason}).json()

    def abort_run(self, run_id: str, *, reason: str | None = None) -> dict[str, Any]:
        return self._request("POST", f"/runs/{run_id}/abort", json={"reason": reason}).json()

    def browse_runs(
        self,
        *,
        q: str | None = None,
        status: str = "all",
        awaiting: bool = False,
        flow: str | None = None,
        category: str | None = None,
        sort: str = "started_at",
        order: str = "desc",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        """`{items, total}` of the visible runs. `q` matches flow code, flow name or run id
        (case and accent insensitive)."""
        params: dict[str, Any] = {"status": status, "sort": sort, "order": order, "limit": limit, "offset": offset}
        if awaiting:
            params["awaiting"] = True
        for name, value in (("q", q), ("flow", flow), ("category", category)):
            if value is not None:
                params[name] = value
        return self._request("GET", "/runs", params=params).json()

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/runs/{run_id}").json()

    # --------------------------------------------------------------------- size

    def size(self, *, category: str | None = None, top: int = 10) -> dict[str, Any]:
        params: dict[str, Any] = {"top": top}
        if category is not None:
            params["category"] = category
        return self._request("GET", "/size", params=params).json()

    # --------------------------------------------------------------------- stats

    def get_stats(self) -> dict[str, Any]:
        return self._request("GET", "/stats").json()
