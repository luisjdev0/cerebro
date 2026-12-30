"""`MemoryClient`: 1:1 wrapper over the cerebro-memory HTTP API.

Extracted from the httpx calls that used to be scattered between
`cerebro_memory.mcp_server` and `cerebro_memory.cli` -- with no business logic
of its own (no `type` validation, no disambiguation learning "last
ambiguous -> next resolution", no formatting of messages for an LLM: all of that is
presentation and lives in `cerebro-mcp`/`cerebro-cli`). Each method makes a request and
returns the already-decoded JSON (`response.json()`), or lets
`CerebroAPIError`/`CerebroConnectionError` propagate (see `base.py`).
"""

from __future__ import annotations

from typing import Any

import httpx

from cerebro_clients.base import BaseClient
from cerebro_clients.config import agent_name, memory_base_url, memory_token


class MemoryClient(BaseClient):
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
            base_url or memory_base_url(),
            token if token is not None else memory_token(),
            agent or agent_name(),
            timeout=timeout,
            transport=transport,
        )

    # --------------------------------------------------------------------- health

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    # --------------------------------------------------------------------- memories

    def search_memories(
        self,
        query: str,
        *,
        context: str | None = None,
        scope: str | None = None,
        type: str | None = None,  # noqa: A002 - aligned with the API
        limit: int = 5,
        include_superseded: bool = False,
        expand: bool = False,
        include_expired: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"q": query, "limit": limit}
        if include_expired:
            params["include_expired"] = True
        if context is not None:
            params["context"] = context
        if scope is not None:
            params["scope"] = scope
        if type is not None:
            params["type"] = type
        if include_superseded:
            params["include_superseded"] = True
        if expand:
            params["expand"] = True
        return self._request("GET", "/memories/search", params=params).json()

    def create_memory(
        self,
        content: str,
        context: str,
        type: str,  # noqa: A002
        *,
        title: str | None = None,
        importance: float | None = None,
        occurred_at: str | None = None,
        source: str | None = None,
        short_term: bool = False,
        expires_in_days: int | None = None,
        expires_at: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"content": content, "context": context, "type": type}
        if short_term:
            body["short_term"] = True
        if expires_in_days is not None:
            body["expires_in_days"] = expires_in_days
        if expires_at is not None:
            body["expires_at"] = expires_at
        if title is not None:
            body["title"] = title
        if importance is not None:
            body["importance"] = importance
        if occurred_at is not None:
            body["occurred_at"] = occurred_at
        if source is not None:
            body["source"] = source
        return self._request("POST", "/memories", json=body).json()

    def update_memory(
        self,
        memory_id: str,
        content: str | None = None,
        *,
        title: str | None = None,
        type: str | None = None,
        importance: float | None = None,
        confidence: float | None = None,
        occurred_at: str | None = None,
        expires_in_days: int | None = None,
        expires_at: str | None = None,
        permanent: bool = False,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            k: v
            for k, v in {
                "content": content,
                "title": title,
                "type": type,
                "importance": importance,
                "confidence": confidence,
                "occurred_at": occurred_at,
                "expires_at": expires_at,
            }.items()
            if v is not None
        }
        if permanent:
            body["expires_in_days"] = None  # an explicit null clears the expiry
        elif expires_in_days is not None:
            body["expires_in_days"] = expires_in_days
        return self._request("PATCH", f"/memories/{memory_id}", json=body).json()

    def delete_memory(self, memory_id: str, *, hard: bool = False) -> dict[str, Any]:
        return self._request("DELETE", f"/memories/{memory_id}", params={"hard": hard}).json()

    # --------------------------------------------------------------------- Context Engine

    def resolve_disambiguation(self, disambiguation_id: str, context: str) -> dict[str, Any]:
        return self._request(
            "POST", f"/disambiguations/{disambiguation_id}/resolve", json={"context": context}
        ).json()

    def export_disambiguations(self, *, resolved_only: bool = False) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if resolved_only:
            params["resolved_only"] = True
        return self._request("GET", "/disambiguations/export", params=params).json()

    # --------------------------------------------------------------------- graph (Phase 3)

    def create_edge(
        self, from_memory_id: str, to_memory_id: str, relation: str, *, note: str | None = None
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/memories/{from_memory_id}/edges",
            json={"to_memory": to_memory_id, "relation": relation, "note": note},
        ).json()

    def delete_edge(self, memory_id: str, edge_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/memories/{memory_id}/edges/{edge_id}").json()

    def get_related(
        self, memory_id: str, *, relation: str | None = None, include_expired: bool = False
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if include_expired:
            params["include_expired"] = True
        if relation is not None:
            params["relation"] = relation
        return self._request("GET", f"/memories/{memory_id}/related", params=params).json()

    def get_timeline(
        self,
        *,
        context: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 50,
        include_expired: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit}
        if include_expired:
            params["include_expired"] = True
        if context is not None:
            params["context"] = context
        if from_date is not None:
            params["from"] = from_date
        if to_date is not None:
            params["to"] = to_date
        return self._request("GET", "/timeline", params=params).json()

    # --------------------------------------------------------------------- contexts

    def compaction_batch(self, slug: str, *, limit: int | None = None, after: str | None = None) -> dict[str, Any]:
        params = {k: v for k, v in {"limit": limit, "after": after}.items() if v is not None}
        return self._request("GET", f"/contexts/{slug}/compaction", params=params).json()

    def compact(self, slug: str, summaries: list[dict[str, Any]], *, dry_run: bool = False) -> dict[str, Any]:
        body = {"summaries": summaries, "dry_run": dry_run}
        return self._request("POST", f"/contexts/{slug}/compaction", json=body).json()

    def get_compaction(self, slug: str, compaction_id: str) -> dict[str, Any]:
        return self._request("GET", f"/contexts/{slug}/compaction/{compaction_id}").json()

    def undo_compaction(self, slug: str, compaction_id: str) -> dict[str, Any]:
        return self._request("POST", f"/contexts/{slug}/compaction/{compaction_id}/undo").json()

    def list_contexts(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        params = {"include_archived": True} if include_archived else None
        return self._request("GET", "/contexts", params=params).json()

    def archive_context(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/contexts/{slug}/archive").json()

    def unarchive_context(self, slug: str) -> dict[str, Any]:
        return self._request("POST", f"/contexts/{slug}/unarchive").json()

    def create_context(
        self,
        slug: str,
        name: str,
        kind: str,
        *,
        description: str | None = None,
        expires_at: str | None = None,
        expires_in_days: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"slug": slug, "name": name, "kind": kind}
        optional = {"description": description, "expires_at": expires_at, "expires_in_days": expires_in_days}
        body.update({k: v for k, v in optional.items() if v is not None})
        return self._request("POST", "/contexts", json=body).json()

    def update_context(
        self,
        slug: str,
        *,
        name: str | None = None,
        kind: str | None = None,
        description: str | None = None,
        expires_at: str | None = None,
        expires_in_days: int | None = None,
        permanent: bool = False,
    ) -> dict[str, Any]:
        fields = {
            "name": name,
            "kind": kind,
            "description": description,
            "expires_at": expires_at,
            "expires_in_days": expires_in_days,
        }
        body = {k: v for k, v in fields.items() if v is not None}
        if permanent:
            body["expires_at"] = None  # an explicit null clears the expiry
        return self._request("PATCH", f"/contexts/{slug}", json=body).json()

    def delete_context(self, slug: str, *, force: bool = False) -> dict[str, Any]:
        return self._request("DELETE", f"/contexts/{slug}", params={"force": force}).json()

    # --------------------------------------------------------------------- stats

    def get_stats(self) -> dict[str, Any]:
        return self._request("GET", "/stats").json()

    def size(self, *, context: str | None = None) -> dict[str, Any]:
        params = {} if context is None else {"context": context}
        return self._request("GET", "/size", params=params).json()
