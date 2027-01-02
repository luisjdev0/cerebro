"""`PlannerClient`: 1:1 wrapper over the cerebro-planner HTTP API.

Same criterion as the other clients: no business logic, each method makes one request and
returns the decoded JSON or lets `CerebroAPIError`/`CerebroConnectionError` propagate. The
`**fields` methods send exactly the fields given: a field set to None (or "") clears it.
"""

from __future__ import annotations

from typing import Any

import httpx

from cerebro_clients.base import BaseClient
from cerebro_clients.config import agent_name, planner_base_url, planner_token


def _given(**params: Any) -> dict[str, Any]:
    return {name: value for name, value in params.items() if value is not None and value is not False}


class PlannerClient(BaseClient):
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
            base_url or planner_base_url(),
            token if token is not None else planner_token(),
            agent or agent_name(),
            timeout=timeout,
            transport=transport,
        )

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    # --------------------------------------------------------------------- projects

    def create_project(self, slug: str, name: str, **fields: Any) -> dict[str, Any]:
        """`fields`: description, target_date, memory_context, docs_category, stages."""
        return self._request("POST", "/projects", json={"slug": slug, "name": name, **fields}).json()

    def list_projects(
        self, *, include_archived: bool = False, limit: int = 50, offset: int = 0, status: str | None = None
    ) -> dict[str, Any]:
        params = {"limit": limit, "offset": offset, **_given(include_archived=include_archived, status=status)}
        return self._request("GET", "/projects", params=params).json()

    def get_project(self, slug: str) -> dict[str, Any]:
        return self._request("GET", f"/projects/{slug}").json()

    def update_project(self, slug: str, **fields: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/projects/{slug}", json=fields).json()

    def archive_project(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/projects/{slug}/archive").json()

    def unarchive_project(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/projects/{slug}/unarchive").json()

    def get_deletion_preview(self, slug: str) -> dict[str, Any]:
        return self._request("GET", f"/projects/{slug}/deletion-preview").json()

    def delete_project(self, slug: str, *, force: bool = False) -> dict[str, Any]:
        return self._request("DELETE", f"/projects/{slug}", params=_given(force=force)).json()

    # --------------------------------------------------------------------- stages

    def add_stage(self, slug: str, name: str, **fields: Any) -> dict[str, Any]:
        """`fields`: start_date, target_date, position."""
        return self._request("POST", f"/projects/{slug}/stages", json={"name": name, **fields}).json()

    def update_stage(self, slug: str, stage_id: str, **fields: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/projects/{slug}/stages/{stage_id}", json=fields).json()

    def delete_stage(self, slug: str, stage_id: str, *, force: bool = False) -> dict[str, Any]:
        return self._request("DELETE", f"/projects/{slug}/stages/{stage_id}", params=_given(force=force)).json()

    # --------------------------------------------------------------------- views

    def get_board(self, slug: str, *, stage: str | None = None, limit: int = 100) -> dict[str, Any]:
        return self._request("GET", f"/projects/{slug}/board", params={"limit": limit, **_given(stage=stage)}).json()

    def get_stage_view(self, slug: str, *, limit: int = 100) -> dict[str, Any]:
        return self._request("GET", f"/projects/{slug}/stages", params={"limit": limit}).json()

    def get_timeline(self, *, project: str | None = None) -> dict[str, Any]:
        return self._request("GET", "/timeline", params=_given(project=project)).json()

    # --------------------------------------------------------------------- tasks

    def create_task(self, slug: str, title: str, **fields: Any) -> dict[str, Any]:
        """`fields`: description, stage, status, blocked_reason, start_date, due_date, start_time,
        due_time (HH:MM), timezone (IANA, required with a time)."""
        return self._request("POST", f"/projects/{slug}/tasks", json={"title": title, **fields}).json()

    def list_tasks(
        self,
        *,
        project: str | None = None,
        stage: str | None = None,
        status: list[str] | None = None,
        due: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        params = {"limit": limit, "offset": offset, **_given(project=project, stage=stage, status=status, due=due)}
        return self._request("GET", "/tasks", params=params).json()

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"/tasks/{task_id}").json()

    def update_task(self, task_id: str, **fields: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/tasks/{task_id}", json=fields).json()

    def move_task(
        self, task_id: str, *, status: str | None = None, before_id: str | None = None, blocked_reason: str | None = None
    ) -> dict[str, Any]:
        body = _given(status=status, before_id=before_id, blocked_reason=blocked_reason)
        return self._request("POST", f"/tasks/{task_id}/move", json=body).json()

    def delete_task(self, task_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/tasks/{task_id}").json()

    # --------------------------------------------------------------------- insights

    def size(self, *, project: str | None = None, top: int = 10) -> dict[str, Any]:
        return self._request("GET", "/size", params={"top": top, **_given(project=project)}).json()

    def get_stats(self) -> dict[str, Any]:
        return self._request("GET", "/stats").json()
