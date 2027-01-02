"""cerebro-mcp is a thin adapter: each tool must call exactly the correct client
method (`_memory`/`_docs`, from `cerebro_clients`) with the correct arguments,
and translate client errors into `{"error": ...}` -- without adding its own
business logic (ecosistema-cerebro.md SS15). It's verified with client mocks, without
needing the live APIs or a real MCP client.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest
from cerebro_clients import CerebroAPIError, CerebroConnectionError

from cerebro_mcp import server


@pytest.fixture(autouse=True)
def fake_clients(monkeypatch):
    fake_memory = MagicMock()
    fake_docs = MagicMock()
    fake_flows = MagicMock()
    fake_auth = MagicMock()
    monkeypatch.setattr(server, "_planner", MagicMock())
    monkeypatch.setattr(server, "_memory", fake_memory)
    monkeypatch.setattr(server, "_docs", fake_docs)
    monkeypatch.setattr(server, "_flows", fake_flows)
    monkeypatch.setattr(server, "_auth", fake_auth)
    monkeypatch.setattr(server, "_last_disambiguation_ids", {})
    return fake_memory, fake_docs, fake_flows, fake_auth


def _api_error(status_code, detail="boom"):
    resp = MagicMock()
    return CerebroAPIError(status_code, detail, response=resp)


def _conn_error():
    return CerebroConnectionError("http://test", RuntimeError("refused"))


# =============================================================================== memory_*


class TestMemorySearch:
    def test_routes_to_client_with_given_args(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.search_memories.return_value = {
            "results": [{"id": "m1"}],
            "scope_decision": {"mode": "explicit", "context": "ctx"},
        }
        out = server.memory_search("query", context="ctx", type="semantic", limit=3, expand=True)
        fake_memory.search_memories.assert_called_once_with(
            "query", context="ctx", type="semantic", limit=3, expand=True
        )
        assert out["results"] == [{"id": "m1"}]
        assert out["ambiguous"] is False
        assert out["related"] == []  # expand=True but the API did not return 'related'

    def test_ambiguous_result_sets_message_and_disambiguation_slot(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.search_memories.return_value = {
            "results": [],
            "scope_decision": {
                "mode": "ambiguous",
                "disambiguation_id": "d1",
                "candidates": [{"slug": "a", "score": 0.6}],
                "results_by_candidate": {"a": []},
            },
        }
        out = server.memory_search("query")
        assert out["ambiguous"] is True
        assert "ambiguous" in out["message"]
        assert server._last_disambiguation_ids[""] == "d1"

    def test_next_call_with_context_resolves_pending_disambiguation(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        server._last_disambiguation_ids[""] = "pending-1"
        fake_memory.search_memories.return_value = {
            "results": [],
            "scope_decision": {"mode": "explicit", "context": "ctx"},
        }
        fake_memory.resolve_disambiguation.return_value = {"status": "resolved"}

        out = server.memory_search("query", context="ctx")

        fake_memory.resolve_disambiguation.assert_called_once_with("pending-1", "ctx")
        assert out["note"] is not None
        assert server._last_disambiguation_ids.get("") is None  # slot consumed

    def test_connection_error_becomes_error_dict(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.search_memories.side_effect = _conn_error()
        out = server.memory_search("query")
        assert "error" in out
        assert "cerebro-memory" in out["error"]

    def test_401_becomes_auth_error_message(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.search_memories.side_effect = _api_error(401)
        out = server.memory_search("query")
        assert "error" in out
        assert "401" in out["error"] or "autenticacion" in out["error"]


_STORED_MEMORY = {
    "id": "m1", "context": "ctx", "type": "decision", "title": "T", "content": "C", "importance": 0.5,
    "confidence": 0.800000011920929, "source": "claude", "status": "active", "superseded_by": None,
    "occurred_at": None, "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z",
}
_COMPACT_MEMORY = {
    "id": "m1", "context": "ctx", "type": "decision", "title": "T", "content": "C", "importance": 0.5,
    "created_at": "2026-01-02T00:00:00Z",
}


class TestCompactMemories:
    def test_search_results_and_related_drop_bookkeeping(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        neighbor = {
            "edge_id": "e1", "relation": "caused_by", "direction": "outgoing", "note": None,
            "created_by": "claude", "created_at": "2026-01-02T00:00:00Z", "virtual": False,
            "cross_context": False, "memory": _STORED_MEMORY,
        }
        fake_memory.search_memories.return_value = {
            "results": [{**_STORED_MEMORY, "score": 0.016393442}],
            "scope_decision": {"mode": "auto", "context": "ctx", "disambiguation_id": "d1", "candidates": None},
            "related": [neighbor],
        }
        out = server.memory_search("query", expand=True)
        assert out == {
            "results": [{**_COMPACT_MEMORY, "score": 0.0164}],
            "ambiguous": False,
            "scope_decision": {"mode": "auto", "context": "ctx"},
            "related": [
                {
                    "relation": "caused_by", "direction": "outgoing", "virtual": False,
                    "cross_context": False, "memory": _COMPACT_MEMORY,
                }
            ],
        }

    def test_non_default_values_are_kept_and_one_date_remains(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        stored = {
            **_STORED_MEMORY, "status": "superseded", "superseded_by": "m2", "confidence": 0.3,
            "occurred_at": "2026-01-01T00:00:00Z",
        }
        fake_memory.get_related.return_value = {
            "related": [{"relation": "supersedes", "direction": "incoming", "virtual": True, "memory": stored}]
        }
        memory = server.memory_related("m2")["related"][0]["memory"]
        assert memory["status"] == "superseded" and memory["superseded_by"] == "m2"
        assert memory["confidence"] == 0.3
        assert memory["occurred_at"] == "2026-01-01T00:00:00Z" and "created_at" not in memory

    def test_timeline_keeps_only_the_effective_date(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.get_timeline.return_value = {
            "items": [{**_STORED_MEMORY, "effective_date": "2026-01-02T00:00:00Z"}]
        }
        item = server.memory_timeline()["items"][0]
        assert item["effective_date"] == "2026-01-02T00:00:00Z"
        assert not {"created_at", "occurred_at", "updated_at", "source", "status"} & item.keys()

    def test_ambiguous_search_states_everything_once(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.search_memories.return_value = {
            "results": [],
            "scope_decision": {
                "mode": "ambiguous",
                "disambiguation_id": "d1",
                "candidates": [{"slug": "ctx", "name": "Ctx name", "description": "About ctx", "score": 0.6}],
                "results_by_candidate": {"ctx": [{**_STORED_MEMORY, "content": "x" * 500, "score": 0.5}]},
            },
        }
        out = server.memory_search("query")
        assert out["scope_decision"]["candidates"] == [{"slug": "ctx", "score": 0.6, "description": "About ctx"}]
        [evidence] = out["scope_decision"]["results_by_candidate"]["ctx"]
        assert evidence["content"] == "x" * 200 + "…"
        assert evidence["id"] == "m1" and "context" not in evidence
        assert "About ctx" not in out["message"] and "x" * 200 not in out["message"]


class TestToolDefinitions:
    def test_tools_are_small_and_text_only(self):
        tools = asyncio.run(server.mcp.list_tools())
        assert [t.name for t in tools if t.outputSchema is not None] == []
        assert all(t.description and not t.description.startswith(" ") for t in tools)
        assert sum(len(t.description) for t in tools) < 26_500


class TestMemoryRemember:
    def test_rejects_invalid_type_without_calling_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        out = server.memory_remember("c", "ctx", "not-a-type")
        assert "error" in out
        fake_memory.create_memory.assert_not_called()

    def test_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.create_memory.return_value = {"id": "m1"}
        out = server.memory_remember("contenido", "ctx", "semantic", title="T", importance=0.9)
        fake_memory.create_memory.assert_called_once_with(
            "contenido", "ctx", "semantic", title="T", importance=0.9
        )
        assert out == {"memory": {"id": "m1"}}

    def test_unknown_context_422_lists_available_contexts(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.create_memory.side_effect = _api_error(422, "unknown context 'ctx'")
        fake_memory.list_contexts.return_value = [{"slug": "a", "kind": "domain", "description": "x"}]
        out = server.memory_remember("c", "ctx", "semantic")
        assert "error" in out
        assert "ctx" in out["error"]
        assert "a" in out["error"]


class TestMemoryUpdate:
    def test_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.update_memory.return_value = {"id": "m2"}
        out = server.memory_update("m1", "nuevo")
        fake_memory.update_memory.assert_called_once_with(
            "m1", "nuevo", title=None, type=None, importance=None, confidence=None, occurred_at=None
        )
        assert out == {"memory": {"id": "m2"}}

    def test_metadata_only_and_invalid_type(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.update_memory.return_value = {"id": "m1"}
        server.memory_update("m1", importance=0.9)
        fake_memory.update_memory.assert_called_once_with(
            "m1", None, title=None, type=None, importance=0.9, confidence=None, occurred_at=None
        )
        assert "error" in server.memory_update("m1", type="bogus")


class TestMemoryContextEditing:
    def test_update_context_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.update_context.return_value = {"slug": "c", "name": "N"}
        out = server.memory_update_context("c", name="N")
        fake_memory.update_context.assert_called_once_with("c", name="N", kind=None, description=None)
        assert out == {"context": {"slug": "c", "name": "N"}}

    def test_update_context_403_keeps_the_reason(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        reason = "only the user who created context 'c', or an admin, can modify it"
        fake_memory.update_context.side_effect = _api_error(403, reason)
        assert server.memory_update_context("c", name="x") == {"error": f"The cerebro-memory API returned 403: {reason}"}

    def test_update_context_404_becomes_error(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.update_context.side_effect = _api_error(404)
        assert "error" in server.memory_update_context("missing", name="x")

    def test_delete_context_routes_and_maps_conflict(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.delete_context.return_value = {"slug": "c", "status": "deleted", "memories_deleted": 2}
        assert server.memory_delete_context("c", force=True)["memories_deleted"] == 2
        fake_memory.delete_context.assert_called_once_with("c", force=True)
        fake_memory.delete_context.side_effect = _api_error(409)
        assert "force" in server.memory_delete_context("c")["error"]

    def test_404_becomes_error(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.update_memory.side_effect = _api_error(404)
        out = server.memory_update("missing", "x")
        assert "error" in out


class TestMemoryForget:
    def test_routes_to_client_with_hard_flag(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.delete_memory.return_value = {"id": "m1", "hard": True, "status": "deleted"}
        out = server.memory_forget("m1", hard=True)
        fake_memory.delete_memory.assert_called_once_with("m1", hard=True)
        assert out["status"] == "deleted"


class TestMemoryLink:
    def test_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.create_edge.return_value = {"id": "e1"}
        out = server.memory_link("a", "b", "caused_by", note="porque")
        fake_memory.create_edge.assert_called_once_with("a", "b", "caused_by", note="porque")
        assert out == {"edge": {"id": "e1"}}


class TestMemoryRelated:
    def test_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.get_related.return_value = {"related": [{"memory": {"id": "m2"}}]}
        out = server.memory_related("m1", relation="supersedes")
        fake_memory.get_related.assert_called_once_with("m1", relation="supersedes")
        assert out["related"] == [{"memory": {"id": "m2"}}]


class TestMemoryTimeline:
    def test_routes_to_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        fake_memory.get_timeline.return_value = {"items": [{"id": "m1"}]}
        out = server.memory_timeline(context="ctx", limit=10)
        fake_memory.get_timeline.assert_called_once_with(context="ctx", from_date=None, to_date=None, limit=10)
        assert out["items"] == [{"id": "m1"}]


def test_memory_contexts_routes_to_client(fake_clients):
    fake_memory, _, _, _ = fake_clients
    fake_memory.list_contexts.return_value = [{"slug": "a"}]
    out = server.memory_contexts()
    fake_memory.list_contexts.assert_called_once_with()
    assert out == {"contexts": [{"slug": "a"}]}


def test_memory_create_context_routes_to_client(fake_clients):
    fake_memory, _, _, _ = fake_clients
    fake_memory.create_context.return_value = {"slug": "a"}
    out = server.memory_create_context("a", "Name", "domain", description="d")
    fake_memory.create_context.assert_called_once_with("a", "Name", "domain", description="d")
    assert out == {"context": {"slug": "a"}}


def test_memory_stats_routes_to_client(fake_clients):
    fake_memory, _, _, _ = fake_clients
    fake_memory.get_stats.return_value = {"memories_by_context": []}
    out = server.memory_stats()
    fake_memory.get_stats.assert_called_once_with()
    assert out == {"stats": {"memories_by_context": []}}


# =============================================================================== docs_*


def test_docs_create_category_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.create_category.return_value = {"slug": "eco"}
    out = server.docs_create_category("eco", "Ecosistema", description="d")
    fake_docs.create_category.assert_called_once_with("eco", "Ecosistema", description="d", hidden=False, locked=False)
    assert out == {"category": {"slug": "eco"}}

    fake_docs.create_category.side_effect = _api_error(409)
    out = server.docs_create_category("eco", "Ecosistema")
    assert "error" in out


def test_docs_create_category_hidden_locked_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.create_category.return_value = {"slug": "eco"}
    server.docs_create_category("eco", "Ecosistema", hidden=True, locked=True)
    fake_docs.create_category.assert_called_once_with("eco", "Ecosistema", description=None, hidden=True, locked=True)

    fake_docs.create_category.side_effect = _api_error(422, "locked requiere hidden")
    out = server.docs_create_category("eco", "Ecosistema", locked=True)
    assert "locked requiere hidden" in out["error"]


def test_docs_categories_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.list_categories.return_value = [{"slug": "eco"}]
    out = server.docs_categories()
    fake_docs.list_categories.assert_called_once_with()
    assert out == {"categories": [{"slug": "eco"}]}


class TestDocsSave:
    def test_routes_to_client(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.create_document.return_value = {"id": "d1"}
        out = server.docs_save("Titulo", "contenido", "eco", slug="mi-slug")
        fake_docs.create_document.assert_called_once_with("Titulo", "contenido", "eco", slug="mi-slug")
        assert out == {"document": {"id": "d1"}}

    def test_unknown_category_404_lists_available(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.create_document.side_effect = _api_error(404, "category does not exist")
        fake_docs.list_categories.return_value = [{"slug": "eco", "name": "Ecosistema"}]
        out = server.docs_save("T", "C", "no-existe")
        assert "error" in out
        assert "no-existe" in out["error"]
        assert "eco" in out["error"]

    def test_slug_collision_409_propagates_detail(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.create_document.side_effect = _api_error(409, "a document with slug 'x'")
        out = server.docs_save("T", "C", "eco")
        assert "a document with slug" in out["error"]


def test_docs_get_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document.return_value = {"id": "d1"}
    out = server.docs_get("eco", "mi-doc")
    fake_docs.get_document.assert_called_once_with("eco", "mi-doc", view="outline")
    assert out == {"document": {"id": "d1"}}

    fake_docs.get_document.side_effect = _api_error(404)
    out = server.docs_get("eco", "no-existe")
    assert "error" in out


def test_docs_get_alerts_model_on_redirect(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document.return_value = {
        "id": "d1",
        "category": "eco",
        "slug": "nuevo-slug",
        "redirected_from": {"category": "eco", "slug": "slug-viejo"},
    }
    out = server.docs_get("eco", "slug-viejo")
    assert "alert" in out
    assert "slug-viejo" in out["alert"]
    assert "eco/nuevo-slug" in out["alert"]
    assert out["document"]["slug"] == "nuevo-slug"


def test_docs_get_no_alert_without_redirect(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document.return_value = {"id": "d1", "category": "eco", "slug": "mi-doc"}
    out = server.docs_get("eco", "mi-doc")
    assert "alert" not in out


def _fake_reads(fake_docs, size_chars, headings=1, redirected=False):
    """`get_document` that answers each view like the API does."""

    def get_document(category, slug, *, view="full", section=None):
        base = {"id": "d1", "category": "eco", "slug": "nuevo" if redirected else slug}
        if redirected:
            base["redirected_from"] = {"category": category, "slug": slug}
        if view == "outline":
            entries = [{"heading": "A", "level": 2, "size_chars": 5}] * headings
            return {**base, "size_chars": size_chars, "preamble_chars": 0, "outline": entries}
        return {**base, "content": "part" if section else "whole"}

    fake_docs.get_document.side_effect = get_document


@pytest.mark.parametrize("size, headings", [(12_000, 3), (40_000, 0)])
def test_docs_get_returns_whole_content_when_short_or_without_headings(fake_clients, size, headings):
    _, fake_docs, _, _ = fake_clients
    _fake_reads(fake_docs, size, headings)
    out = server.docs_get("eco", "d")
    assert out["document"]["content"] == "whole"
    assert "note" not in out


def test_docs_get_returns_outline_of_a_long_document(fake_clients):
    _, fake_docs, _, _ = fake_clients
    _fake_reads(fake_docs, 12_001)
    out = server.docs_get("eco", "d")
    assert "content" not in out["document"]
    assert out["document"]["outline"]
    assert "section=" in out["note"] and "full=True" in out["note"]
    fake_docs.get_document.assert_called_once_with("eco", "d", view="outline")


def test_docs_get_full_and_section(fake_clients):
    _, fake_docs, _, _ = fake_clients
    _fake_reads(fake_docs, 40_000)
    assert server.docs_get("eco", "d", full=True)["document"]["content"] == "whole"
    fake_docs.get_document.assert_called_once_with("eco", "d")
    fake_docs.get_document.reset_mock()
    assert server.docs_get("eco", "d", section="A")["document"]["content"] == "part"
    fake_docs.get_document.assert_called_once_with("eco", "d", section="A")


@pytest.mark.parametrize("kwargs", [{}, {"section": "A"}, {"full": True}])
def test_docs_get_keeps_the_redirect_alert(fake_clients, kwargs):
    _, fake_docs, _, _ = fake_clients
    _fake_reads(fake_docs, 40_000, redirected=True)
    out = server.docs_get("eco", "viejo", **kwargs)
    assert "eco/nuevo" in out["alert"]
    assert ("note" in out) == (not kwargs)


@pytest.mark.parametrize("code", [404, 409])
def test_docs_get_section_errors_pass_the_available_headings(fake_clients, code):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document.side_effect = _api_error(code, "heading 'X' not found. Available headings: '## A'")
    assert "'## A'" in server.docs_get("eco", "d", section="X")["error"]


def test_docs_get_section_of_a_missing_document(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document.side_effect = _api_error(404, "document not found")
    assert server.docs_get("eco", "d", section="X") == {"error": "No document exists at 'eco/d'."}


def test_docs_search_routes_to_list_documents_with_q(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.list_documents.return_value = [{"id": "d1"}]
    out = server.docs_search("busqueda", category="eco", limit=5, offset=1)
    fake_docs.list_documents.assert_called_once_with(category="eco", q="busqueda", limit=5, offset=1, view="summary")
    assert out == {"documents": [{"id": "d1"}]}


def test_docs_list_routes_to_list_documents_without_q(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.list_documents.return_value = [{"id": "d1"}]
    out = server.docs_list(category="eco")
    fake_docs.list_documents.assert_called_once_with(category="eco", limit=20, offset=0, view="summary")
    assert out == {"documents": [{"id": "d1"}]}


class TestDocsUpdate:
    def test_routes_to_client(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.update_document.return_value = {"id": "d1"}
        out = server.docs_update("d1", "T", "C", "eco", slug="nuevo")
        fake_docs.update_document.assert_called_once_with("d1", "T", "C", "eco", slug="nuevo")
        assert out == {"document": {"id": "d1"}}

    def test_404_propagates_detail(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.update_document.side_effect = _api_error(404, "document not found")
        out = server.docs_update("missing", "T", "C", "eco")
        assert out["error"] == "document not found"


class TestDocsPatchSection:
    def test_rejects_invalid_operation_without_calling_client(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        out = server.docs_patch_section("d1", "## Intro", "not-an-operation")
        assert "error" in out
        fake_docs.patch_section.assert_not_called()

    def test_routes_to_client_with_all_args(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.patch_section.return_value = {"id": "d1"}
        out = server.docs_patch_section(
            "d1", "Intro", "append", body="texto", create_if_missing=True, new_heading_level=3
        )
        fake_docs.patch_section.assert_called_once_with(
            "d1", "Intro", "append", body="texto", create_if_missing=True, new_heading_level=3
        )
        assert out == {"document": {"id": "d1"}}

    def test_ambiguous_heading_409_propagates_detail(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.patch_section.side_effect = _api_error(409, "heading 'Intro' is ambiguous")
        out = server.docs_patch_section("d1", "Intro", "replace")
        assert "ambiguous" in out["error"]

    def test_heading_not_found_404_propagates_detail(self, fake_clients):
        _, fake_docs, _, _ = fake_clients
        fake_docs.patch_section.side_effect = _api_error(404, "heading 'X' not found")
        out = server.docs_patch_section("d1", "X", "replace")
        assert "not found" in out["error"]


def test_docs_delete_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.delete_document.return_value = {"id": "d1", "status": "deleted"}
    out = server.docs_delete("d1")
    fake_docs.delete_document.assert_called_once_with("d1")
    assert out == {"id": "d1", "status": "deleted"}

    fake_docs.delete_document.side_effect = _api_error(404)
    out = server.docs_delete("missing")
    assert "error" in out


# =============================================================================== flow_*


def test_flow_create_category_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.create_category.return_value = {"slug": "incident", "code": "INC"}
    out = server.flow_create_category("incident", "INC", "Incidencias", description="d")
    fake_flows.create_category.assert_called_once_with("incident", "INC", "Incidencias", description="d")
    assert out == {"category": {"slug": "incident", "code": "INC"}}

    fake_flows.create_category.side_effect = _api_error(409)
    out = server.flow_create_category("incident", "INC", "Incidencias")
    assert "error" in out


def test_flow_categories_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.list_categories.return_value = [{"slug": "incident", "code": "INC"}]
    out = server.flow_categories()
    fake_flows.list_categories.assert_called_once_with()
    assert out == {"categories": [{"slug": "incident", "code": "INC"}]}


class TestFlowValidate:
    def test_valid_returns_true(self, fake_clients):
        _, _, fake_flows, _ = fake_clients
        fake_flows.validate_flow.return_value = {"valid": True}
        out = server.flow_validate("metadata: {}")
        fake_flows.validate_flow.assert_called_once_with("metadata: {}")
        assert out == {"valid": True}

    def test_invalid_422_propagates_detail(self, fake_clients):
        _, _, fake_flows, _ = fake_clients
        fake_flows.validate_flow.side_effect = _api_error(422, "step 'a': falta 'next'")
        out = server.flow_validate("bad yaml")
        assert "falta 'next'" in out["error"]


class TestFlowSave:
    def test_routes_to_client(self, fake_clients):
        _, _, fake_flows, _ = fake_clients
        fake_flows.create_flow.return_value = {"code": "INC-1"}
        out = server.flow_save("incident", "metadata: {}", code="INC-1")
        fake_flows.create_flow.assert_called_once_with("incident", "metadata: {}", code="INC-1")
        assert out == {"flow": {"code": "INC-1"}}

    def test_unknown_category_404_lists_available(self, fake_clients):
        _, _, fake_flows, _ = fake_clients
        fake_flows.create_flow.side_effect = _api_error(404, "category does not exist")
        fake_flows.list_categories.return_value = [{"slug": "incident", "name": "Incidencias"}]
        out = server.flow_save("no-existe", "metadata: {}")
        assert "error" in out
        assert "no-existe" in out["error"]
        assert "incident" in out["error"]


def test_flow_get_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.get_flow.return_value = {"code": "INC-1"}
    out = server.flow_get("INC-1")
    fake_flows.get_flow.assert_called_once_with("INC-1")
    assert out == {"flow": {"code": "INC-1"}}

    fake_flows.get_flow.side_effect = _api_error(404)
    out = server.flow_get("missing")
    assert "error" in out


def test_flow_diagram_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.get_flow_diagram.return_value = {"code": "INC-1", "version": 1, "format": "mermaid", "diagram": "flowchart TD\n"}
    out = server.flow_diagram("INC-1", version=1)
    fake_flows.get_flow_diagram.assert_called_once_with("INC-1", version=1)
    assert out["diagram"].startswith("flowchart")

    fake_flows.get_flow_diagram.side_effect = _api_error(404)
    assert "error" in server.flow_diagram("missing")


def test_flow_list_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.list_flows.return_value = [{"code": "INC-1"}]
    out = server.flow_list(category="incident", limit=5, offset=1)
    fake_flows.list_flows.assert_called_once_with(category="incident", limit=5, offset=1, view="summary")
    assert out == {"flows": [{"code": "INC-1"}]}


def test_flow_update_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.update_flow.return_value = {"code": "INC-1", "current_version": 2}
    out = server.flow_update("INC-1", "metadata: {}")
    fake_flows.update_flow.assert_called_once_with("INC-1", "metadata: {}")
    assert out == {"flow": {"code": "INC-1", "current_version": 2}}

    fake_flows.update_flow.side_effect = _api_error(422, "step 'a': falta 'next'")
    out = server.flow_update("INC-1", "bad")
    assert "falta 'next'" in out["error"]


def test_flow_delete_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.delete_flow.return_value = {"code": "INC-1", "status": "deleted"}
    out = server.flow_delete("INC-1")
    fake_flows.delete_flow.assert_called_once_with("INC-1")
    assert out == {"code": "INC-1", "status": "deleted"}


def test_flow_start_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.start_flow.return_value = {"run_id": "r1", "status": "in_progress", "step": {"id": "a"}}
    out = server.flow_start("INC-1")
    fake_flows.start_flow.assert_called_once_with("INC-1")
    assert out["run_id"] == "r1"

    fake_flows.start_flow.side_effect = _api_error(404)
    out = server.flow_start("missing")
    assert "error" in out


def test_flow_next_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.next_step.return_value = {"run_id": "r1", "status": "in_progress", "step": {"id": "b"}}
    out = server.flow_next("r1", decision="sufficient")
    fake_flows.next_step.assert_called_once_with("r1", decision="sufficient")
    assert out["step"] == {"id": "b"}

    fake_flows.next_step.side_effect = _api_error(409, "checkpoint pendiente")
    out = server.flow_next("r1")
    assert "checkpoint pendiente" in out["error"]


def test_flow_approve_checkpoint_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.approve_checkpoint.return_value = {"run_id": "r1", "status": "in_progress"}
    out = server.flow_approve_checkpoint("r1")
    fake_flows.approve_checkpoint.assert_called_once_with("r1")
    assert out["run_id"] == "r1"


def test_flow_reject_checkpoint_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.reject_checkpoint.return_value = {"run_id": "r1", "step": {"id": "analyze"}}
    out = server.flow_reject_checkpoint("r1", "falta evidencia")
    fake_flows.reject_checkpoint.assert_called_once_with("r1", "falta evidencia")
    assert out["step"] == {"id": "analyze"}


def test_flow_abort_routes_to_client(fake_clients):
    _, _, fake_flows, _ = fake_clients
    fake_flows.abort_run.return_value = {"run_id": "r1", "status": "aborted"}
    out = server.flow_abort("r1", reason="ya no aplica")
    fake_flows.abort_run.assert_called_once_with("r1", reason="ya no aplica")
    assert out["status"] == "aborted"

    fake_flows.abort_run.side_effect = _api_error(409, "is already completed")
    out = server.flow_abort("r1")
    assert "is already completed" in out["error"]


def test_docs_archive_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.archive_document.return_value = {"id": "d1", "status": "archived"}
    out = server.docs_archive("d1")
    fake_docs.archive_document.assert_called_once_with("d1")
    assert out == {"document": {"id": "d1", "status": "archived"}}

    fake_docs.archive_document.side_effect = _api_error(404)
    out = server.docs_archive("missing")
    assert "error" in out


def test_docs_unarchive_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.unarchive_document.return_value = {"id": "d1", "status": "active"}
    out = server.docs_unarchive("d1")
    fake_docs.unarchive_document.assert_called_once_with("d1")
    assert out == {"document": {"id": "d1", "status": "active"}}


def test_docs_list_archived_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.list_archived_documents.return_value = [{"id": "d1"}]
    out = server.docs_list_archived(category="eco", limit=5, offset=1)
    fake_docs.list_archived_documents.assert_called_once_with(category="eco", limit=5, offset=1, view="summary")
    assert out == {"documents": [{"id": "d1"}]}


def test_docs_history_routes_to_client(fake_clients):
    _, fake_docs, _, _ = fake_clients
    fake_docs.get_document_versions.return_value = [{"version_number": 1}]
    out = server.docs_history("d1")
    fake_docs.get_document_versions.assert_called_once_with("d1", view="summary")
    assert out == {"versions": [{"version_number": 1}]}

    fake_docs.get_document_versions.reset_mock()
    server.docs_history("d1", version=1)
    fake_docs.get_document_versions.assert_called_once_with("d1", version=1)

    fake_docs.get_document_versions.side_effect = _api_error(404, "this document has no version 9")
    assert server.docs_history("d1", version=9) == {"error": "this document has no version 9"}

    fake_docs.get_document_versions.side_effect = _api_error(404)
    out = server.docs_history("missing")
    assert "error" in out


# =============================================================================== response sizes


@pytest.mark.parametrize(
    "method, call",
    [
        ("create_document", lambda: server.docs_save("T", "cuerpo", "eco")),
        ("update_document", lambda: server.docs_update("d1", "T", "cuerpo", "eco")),
        ("patch_section", lambda: server.docs_patch_section("d1", "Intro", "append", body="x")),
        ("archive_document", lambda: server.docs_archive("d1")),
        ("unarchive_document", lambda: server.docs_unarchive("d1")),
    ],
)
def test_document_writes_return_size_instead_of_content(fake_clients, method, call):
    _, fake_docs, _, _ = fake_clients
    getattr(fake_docs, method).return_value = {"id": "d1", "content": "cuerpo"}
    assert call() == {"document": {"id": "d1", "size_chars": 6}}


@pytest.mark.parametrize(
    "method, call",
    [
        ("create_flow", lambda: server.flow_save("incident", "metadata: {}")),
        ("update_flow", lambda: server.flow_update("INC-1", "metadata: {}")),
    ],
)
def test_flow_writes_return_size_instead_of_yaml(fake_clients, method, call):
    _, _, fake_flows, _ = fake_clients
    getattr(fake_flows, method).return_value = {"code": "INC-1", "yaml_content": "metadata: {}"}
    assert call() == {"flow": {"code": "INC-1", "size_chars": 12}}


def test_get_tools_keep_the_full_body(fake_clients):
    _, fake_docs, fake_flows, _ = fake_clients
    fake_docs.get_document.return_value = {"id": "d1", "content": "cuerpo"}
    fake_flows.get_flow.return_value = {"code": "INC-1", "yaml_content": "metadata: {}"}
    assert server.docs_get("eco", "d")["document"]["content"] == "cuerpo"
    assert server.flow_get("INC-1")["flow"]["yaml_content"] == "metadata: {}"


# =============================================================================== auth_*


def test_auth_create_user_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.create_user.return_value = {"name": "alice", "access_level": "owner"}
    out = server.auth_create_user("alice", email="alice@example.com", access_level="owner")
    fake_auth.create_user.assert_called_once_with("alice", email="alice@example.com", access_level="owner")
    assert out == {"user": {"name": "alice", "access_level": "owner"}}

    fake_auth.create_user.side_effect = _api_error(403, "admin required")
    out = server.auth_create_user("bob")
    assert "error" in out


def test_auth_list_users_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.list_users.return_value = [{"name": "alice"}]
    out = server.auth_list_users()
    fake_auth.list_users.assert_called_once_with()
    assert out == {"users": [{"name": "alice"}]}

    fake_auth.list_users.side_effect = _conn_error()
    out = server.auth_list_users()
    assert "error" in out
    assert "cerebro-auth" in out["error"]


def test_auth_create_group_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.create_group.return_value = {"slug": "eng-team"}
    out = server.auth_create_group("eng-team", "Engineering")
    fake_auth.create_group.assert_called_once_with("eng-team", "Engineering")
    assert out == {"group": {"slug": "eng-team"}}

    fake_auth.create_group.side_effect = _api_error(409)
    out = server.auth_create_group("eng-team", "Engineering")
    assert "error" in out


def test_auth_set_group_scopes_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.set_group_scopes.return_value = {"slug": "eng-team", "allowed_modules": ["memory"]}
    out = server.auth_set_group_scopes(
        "eng-team", ["memory", "docs"], module_scopes={"memory": {"contexts": ["proyecto-x"]}}
    )
    fake_auth.set_group_scopes.assert_called_once_with(
        "eng-team", ["memory", "docs"], module_scopes={"memory": {"contexts": ["proyecto-x"]}}
    )
    assert out == {"group": {"slug": "eng-team", "allowed_modules": ["memory"]}}

    fake_auth.set_group_scopes.side_effect = _api_error(404)
    out = server.auth_set_group_scopes("missing", ["memory"])
    assert "error" in out


def test_auth_add_group_member_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.add_group_member.return_value = {"slug": "eng-team", "members": ["alice"]}
    out = server.auth_add_group_member("eng-team", "alice")
    fake_auth.add_group_member.assert_called_once_with("eng-team", "alice")
    assert out == {"group": {"slug": "eng-team", "members": ["alice"]}}

    fake_auth.add_group_member.side_effect = _api_error(403, "admin required")
    out = server.auth_add_group_member("eng-team", "bob")
    assert "error" in out


class TestAuthCreateToken:
    def test_routes_to_client_with_all_args(self, fake_clients):
        _, _, _, fake_auth = fake_clients
        fake_auth.create_token.return_value = {"name": "svc-1", "value": "secret-once"}
        out = server.auth_create_token(
            "svc-1",
            ["read", "write"],
            allowed_modules=["memory"],
            module_scopes={"memory": {"contexts": ["proyecto-x"]}},
            user="alice",
            access_level=None,
        )
        fake_auth.create_token.assert_called_once_with(
            "svc-1",
            ["read", "write"],
            allowed_modules=["memory"],
            module_scopes={"memory": {"contexts": ["proyecto-x"]}},
            user="alice",
            access_level=None,
        )
        assert out == {"token": {"name": "svc-1", "value": "secret-once"}}

    def test_service_token_with_access_level_routes_to_client(self, fake_clients):
        _, _, _, fake_auth = fake_clients
        fake_auth.create_token.return_value = {"name": "root-token", "value": "secret"}
        out = server.auth_create_token("root-token", ["admin"], allowed_modules=["memory", "docs", "flows"], access_level="admin")
        fake_auth.create_token.assert_called_once_with(
            "root-token",
            ["admin"],
            allowed_modules=["memory", "docs", "flows"],
            module_scopes=None,
            user=None,
            access_level="admin",
        )
        assert out["token"]["value"] == "secret"

    def test_conflicting_user_and_access_level_422_propagates_detail(self, fake_clients):
        _, _, _, fake_auth = fake_clients
        fake_auth.create_token.side_effect = _api_error(422, "user and access_level are mutually exclusive")
        out = server.auth_create_token("t1", ["read"], user="alice", access_level="admin")
        assert "mutually exclusive" in out["error"]

    def test_connection_error_becomes_error_dict(self, fake_clients):
        _, _, _, fake_auth = fake_clients
        fake_auth.create_token.side_effect = _conn_error()
        out = server.auth_create_token("t1", ["read"])
        assert "error" in out
        assert "cerebro-auth" in out["error"]


def test_auth_list_tokens_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.list_tokens.return_value = [{"name": "t1", "scopes": ["read"]}]
    out = server.auth_list_tokens()
    fake_auth.list_tokens.assert_called_once_with()
    assert out == {"tokens": [{"name": "t1", "scopes": ["read"]}]}

    fake_auth.list_tokens.side_effect = _api_error(401)
    out = server.auth_list_tokens()
    assert "error" in out


def test_auth_revoke_token_routes_to_client(fake_clients):
    _, _, _, fake_auth = fake_clients
    fake_auth.revoke_token.return_value = {"name": "t1", "status": "revoked"}
    out = server.auth_revoke_token("t1")
    fake_auth.revoke_token.assert_called_once_with("t1")
    assert out == {"name": "t1", "status": "revoked"}

    fake_auth.revoke_token.side_effect = _api_error(404)
    out = server.auth_revoke_token("missing")
    assert "error" in out


# =============================================================================== tool registry


def test_all_60_tools_are_registered():
    """content_size + the 12 memory_* + category export/import (2 docs, 2 flows) + the 13 docs_* + the 14 flow_* (cerebro-flows engine:
    definition CRUD + execution) + the 8 new auth_* (cerebro-auth: users, groups,
    tokens) -- the exact inventory the user expects (ecosistema-cerebro.md SS10)."""
    tool_names = {
        "memory_search",
        "memory_remember",
        "memory_update",
        "memory_forget",
        "memory_link",
        "memory_related",
        "memory_timeline",
        "memory_contexts",
        "memory_create_context",
        "memory_update_context",
        "memory_delete_context",
        "memory_stats",
        "docs_export_category",
        "docs_import_category",
        "flow_export_category",
        "flow_import_category",
        "docs_create_category",
        "docs_categories",
        "docs_save",
        "docs_get",
        "docs_search",
        "docs_list",
        "docs_update",
        "docs_patch_section",
        "docs_delete",
        "docs_archive",
        "docs_unarchive",
        "docs_list_archived",
        "docs_history",
        "flow_create_category",
        "flow_categories",
        "flow_validate",
        "flow_save",
        "flow_get",
        "flow_diagram",
        "flow_list",
        "flow_update",
        "flow_delete",
        "flow_start",
        "flow_next",
        "flow_approve_checkpoint",
        "flow_reject_checkpoint",
        "flow_abort",
        "auth_create_user",
        "auth_list_users",
        "auth_create_group",
        "auth_set_group_scopes",
        "auth_add_group_member",
        "auth_create_token",
        "auth_list_tokens",
        "auth_revoke_token",
        "content_size",
        "planner_projects",
        "planner_tasks",
        "planner_create_project",
        "planner_update_project",
        "planner_stage",
        "planner_add_task",
        "planner_update_task",
        "planner_delete",
    }
    assert len(tool_names) == 60
    for name in tool_names:
        assert hasattr(server, name), f"falta la tool {name}"
        assert callable(getattr(server, name))


# =============================================================================== content_size


class TestContentSize:
    def test_all_modules_omit_zero_fields(self, fake_clients):
        memory, docs, flows, _ = fake_clients
        memory.size.return_value = {
            "contexts": [{"context": "c", "active_memories": 1, "active_chars": 5, "inactive_chars": 0}],
            "totals": {"active_memories": 1, "active_chars": 5, "inactive_chars": 0},
        }
        docs.size.return_value = {"categories": [], "totals": {"documents": 0, "chars": 0}, "top": []}
        flows.size.return_value = {"categories": [], "totals": {"flows": 2, "history_chars": 0}, "top": []}
        server._planner.size.return_value = {"projects": [], "totals": {"tasks": 0, "chars": 0}, "top": []}

        out = server.content_size(top=3)

        assert out == {
            "memory": {
                "contexts": [{"context": "c", "active_memories": 1, "active_chars": 5}],
                "totals": {"active_memories": 1, "active_chars": 5},
            },
            "docs": {},
            "flows": {"totals": {"flows": 2}},
            "planner": {},
        }
        memory.size.assert_called_once_with(context=None)
        docs.size.assert_called_once_with(category=None, top=3)
        flows.size.assert_called_once_with(category=None, top=3)

    def test_scope_goes_to_the_one_module(self, fake_clients):
        memory, docs, flows, _ = fake_clients
        docs.size.return_value = {"totals": {"chars": 4}}
        assert server.content_size(module="docs", scope="notes") == {"docs": {"totals": {"chars": 4}}}
        docs.size.assert_called_once_with(category="notes", top=10)
        memory.size.assert_not_called()
        flows.size.assert_not_called()

    def test_module_without_access_does_not_fail_the_call(self, fake_clients):
        memory, docs, flows, _ = fake_clients
        memory.size.return_value = {"totals": {"active_chars": 1}}
        docs.size.side_effect = _api_error(403, "not scoped to 'docs'")
        flows.size.side_effect = _conn_error()

        out = server.content_size()

        assert out["memory"] == {"totals": {"active_chars": 1}}
        assert out["docs"] == {"error": "No access: not scoped to 'docs'"}
        assert "cerebro-flows" in out["flows"]["error"]
        assert server.content_size(module="docs") == {"error": "No access: not scoped to 'docs'"}

    def test_rejects_bad_arguments(self, fake_clients):
        memory, docs, flows, _ = fake_clients
        assert "error" in server.content_size(module="auth")
        assert "error" in server.content_size(scope="notes")
        memory.size.assert_not_called()
        memory.size.side_effect = _api_error(401)
        assert set(server.content_size()) == {"error"}


def test_archiving_goes_through_the_existing_tools(fake_clients):
    memory, docs, flows, _ = fake_clients
    memory.archive_context.return_value = {"slug": "a", "archived_at": "2026-01-01T00:00:00Z"}
    assert server.memory_update_context("a", archived=True)["context"]["archived_at"]
    memory.update_context.assert_not_called()
    memory.unarchive_context.return_value = {"slug": "a", "archived_at": None}
    assert server.memory_update_context("a", archived=False) == {"context": {"slug": "a"}}

    docs.archive_category.return_value = {"slug": "c", "archived_at": "2026-01-01T00:00:00Z"}
    assert server.docs_archive(category="c")["category"]["slug"] == "c"
    assert "error" in server.docs_archive()
    assert "error" in server.docs_unarchive("id", category="c")

    flows.archive_flow.return_value = {"code": "A-1", "status": "archived", "yaml_content": "x"}
    assert server.flow_archive(code="A-1")["flow"]["size_chars"] == 1
    flows.unarchive_category.return_value = {"slug": "c", "archived_at": None}
    assert server.flow_archive(category="c", restore=True) == {"category": {"slug": "c"}}
    flows.archive_category.side_effect = _api_error(403, "only the creator")
    assert server.flow_archive(category="c") == {"error": "only the creator"}


def test_compaction_reads_previews_applies_and_undoes(fake_clients):
    memory, _, _, _ = fake_clients
    memory.compaction_batch.return_value = {
        "total": 1, "chars": 4, "next": None, "compactions": [],
        "items": [{"id": "1", "type": "semantic", "title": "fact", "content": "fact", "importance": 0.5,
                   "owner": None, "occurred_at": None, "created_at": "2026-01-02T00:00:00Z"}],
    }
    assert server.memory_compact("a")["items"] == [
        {"id": "1", "type": "semantic", "content": "fact", "importance": 0.5, "date": "2026-01-02"}
    ]
    plan = [{"content": "s", "type": "semantic", "replaces": ["1"]}]
    server.memory_compact("a", summaries=plan)
    memory.compact.assert_called_with("a", plan, dry_run=True)
    server.memory_compact("a", summaries=plan, apply=True)
    memory.compact.assert_called_with("a", plan, dry_run=False)
    server.memory_compact("a", undo="k")
    memory.undo_compaction.assert_called_with("a", "k")
    memory.compact.side_effect = _api_error(409, "not active")
    assert "not active" in server.memory_compact("a", summaries=plan)["error"]


def test_short_term_goes_through_the_existing_tools(fake_clients):
    memory, _, _, _ = fake_clients
    memory.create_memory.return_value = {"id": "1"}
    server.memory_remember("x", "a", "semantic", short_term=True)
    memory.create_memory.assert_called_with("x", "a", "semantic", title=None, importance=None, short_term=True)
    memory.update_memory.return_value = {"id": "1"}
    server.memory_update("1", permanent=True)
    assert memory.update_memory.call_args.kwargs["permanent"] is True
    memory.search_memories.return_value = {"results": [], "scope_decision": {"mode": "explicit"}}
    server.memory_search("q", context="a", include_expired=True)
    assert memory.search_memories.call_args.kwargs["include_expired"] is True


class TestExpiry:
    def test_exact_expiry_reaches_the_client(self, fake_clients):
        fake_memory, _, _, _ = fake_clients
        at = "2027-01-06T18:00:00-06:00"
        fake_memory.create_memory.return_value = {"id": "m"}
        server.memory_remember("c", "ctx", "semantic", expires_at=at)
        assert fake_memory.create_memory.call_args.kwargs["expires_at"] == at
        fake_memory.update_context.return_value = {"slug": "ctx", "archived_at": None, "expires_at": None}
        out = server.memory_update_context("ctx", permanent=True)
        fake_memory.update_context.assert_called_once_with(
            "ctx", name=None, kind=None, description=None, permanent=True
        )
        assert out == {"context": {"slug": "ctx"}}


# =============================================================================== planner_*

_PROJECT = {
    "id": "p1",
    "slug": "web",
    "name": "Web",
    "description": None,
    "target_date": None,
    "memory_context": None,
    "docs_category": None,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
    "archived_at": None,
    "progress": {"done": 0, "total": 2},
    "current_stage": {"id": "s1", "name": "Build", "target_date": None},
    "blocked": 0,
    "overdue": 1,
}
_TASK = {
    "id": "t1",
    "title": "Task",
    "excerpt": "d",
    "description": "d",
    "status": "pending",
    "blocked_reason": None,
    "start_date": None,
    "due_date": "2026-02-01",
    "completed_at": None,
    "created_by": "me",
    "position": 3,
    "owner_user_id": "u1",
    "project": {"slug": "web", "name": "Web"},
    "stage": {"id": "s1", "name": "Build"},
}


class TestPlanner:
    def test_overview_is_small(self):
        server._planner.list_projects.return_value = {"items": [_PROJECT], "total": 1}
        assert server.planner_projects() == {
            "projects": [{"slug": "web", "name": "Web", "progress": "0/2", "current_stage": "Build", "overdue": 1}],
            "total": 1,
        }
        server._planner.list_projects.assert_called_once_with(include_archived=False, limit=20, offset=0)

    def test_one_project_lists_its_stages(self):
        stage = {"id": "s1", "name": "Build", "position": 0, "state": "pending", "start_date": None,
                 "target_date": None, "progress": {"done": 0, "total": 2}}
        server._planner.get_project.return_value = {**_PROJECT, "stages": [stage]}
        out = server.planner_projects("web")["project"]
        assert out["stages"] == [{"id": "s1", "name": "Build", "state": "pending", "progress": "0/2"}]

    def test_tasks_are_the_open_ones_and_compact(self):
        server._planner.list_tasks.return_value = {"items": [_TASK], "total": 1}
        out = server.planner_tasks()
        assert out["tasks"] == [{"id": "t1", "title": "Task", "status": "pending", "due_date": "2026-02-01",
                                 "stage": "Build", "project": "web"}]
        assert server._planner.list_tasks.call_args.kwargs["status"] == ["pending", "in_progress", "blocked"]
        assert "project" not in server.planner_tasks("web", status=["done"])["tasks"][0]
        assert server._planner.list_tasks.call_args.kwargs["status"] == ["done"]

    def test_one_task_has_its_description(self):
        server._planner.get_task.return_value = _TASK
        assert server.planner_tasks(task_id="t1")["task"]["description"] == "d"

    def test_create_and_update_project(self):
        server._planner.create_project.return_value = _PROJECT
        server.planner_create_project("web", "Web", stages=["A"], target_date="2026-03-01")
        server._planner.create_project.assert_called_once_with(
            "web", "Web", target_date="2026-03-01", stages=[{"name": "A"}]
        )
        server._planner.update_project.return_value = _PROJECT
        server._planner.archive_project.return_value = _PROJECT
        server.planner_update_project("web", target_date="", archived=True)
        server._planner.update_project.assert_called_once_with("web", target_date="")
        server._planner.archive_project.assert_called_once_with("web")
        assert "error" in server.planner_update_project("web")

    def test_stage_add_edit_delete(self):
        server._planner.add_stage.return_value = _PROJECT
        server._planner.update_stage.return_value = _PROJECT
        server._planner.delete_stage.return_value = {"status": "deleted"}
        server.planner_stage("web", name="QA", position=1)
        server._planner.add_stage.assert_called_once_with("web", "QA", position=1)
        server.planner_stage("web", "s1", name="QA2")
        server._planner.update_stage.assert_called_once_with("web", "s1", name="QA2")
        assert server.planner_stage("web", "s1", delete=True) == {"status": "deleted"}
        assert "error" in server.planner_stage("web", delete=True)
        assert "error" in server.planner_stage("web")

    def test_add_and_update_task(self):
        server._planner.create_task.return_value = _TASK
        server.planner_add_task("web", "Task", due_date="2026-02-01")
        server._planner.create_task.assert_called_once_with("web", "Task", due_date="2026-02-01")
        server._planner.update_task.return_value = _TASK
        server.planner_update_task("t1", status="done")
        server._planner.update_task.assert_called_once_with("t1", status="done")
        server._planner.move_task.return_value = _TASK
        server.planner_update_task("t1", before_id="t2")
        server._planner.move_task.assert_called_once_with("t1", status=None, before_id="t2", blocked_reason=None)
        assert "error" in server.planner_update_task("t1", before_id="t2", title="x")
        assert "error" in server.planner_update_task("t1", before_id="t2", due_time="10:00")
        server._planner.update_task.reset_mock()
        server.planner_update_task("t1", due_time="10:00", timezone="Europe/Madrid")
        server._planner.update_task.assert_called_once_with("t1", due_time="10:00", timezone="Europe/Madrid")
        server._planner.create_task.reset_mock()
        timed = {"due_date": "2026-02-01", "due_time": "10:00", "timezone": "Europe/Madrid"}
        server._planner.create_task.return_value = {**_TASK, **timed}
        assert server.planner_add_task("web", "Task", **timed)["task"]["due_time"] == "10:00"
        server._planner.create_task.assert_called_once_with("web", "Task", **timed)
        assert "error" in server.planner_update_task("t1")

    def test_delete_takes_one_target(self):
        assert "error" in server.planner_delete()
        assert "error" in server.planner_delete("t1", "web")
        server.planner_delete(project="web", force=True)
        server._planner.delete_project.assert_called_once_with("web", force=True)

    def test_errors_are_translated(self):
        server._planner.get_project.side_effect = _api_error(404, "project 'x' not found")
        assert server.planner_projects("x") == {"error": "project 'x' not found"}
        server._planner.get_task.side_effect = _conn_error()
        assert "cerebro-planner" in server.planner_tasks(task_id="t")["error"]


# =============================================================================== hooks_*


@pytest.fixture()
def hooks(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(server, "_hooks", fake)
    return fake


def test_hooks_list_and_detail(hooks):
    hooks.list_hooks.return_value = {"items": [{"name": "a", "enabled": False, "cron": None}], "total": 1}
    assert server.hooks_list() == {"hooks": [{"name": "a", "enabled": False}]}
    hooks.get_hook.return_value = {"name": "a"}
    hooks.list_runs.return_value = {"items": [{"id": "r", "exit_code": 0, "error": None}], "total": 1}
    assert server.hooks_list("a") == {"hook": {"name": "a"}, "runs": [{"id": "r", "exit_code": 0}]}
    server.hooks_list("a", run_id="r")
    hooks.get_run.assert_called_once_with("a", "r")


def test_hooks_save_creates_with_the_kind_of_what_it_runs(hooks):
    hooks.create_hook.return_value = {"name": "a"}
    server.hooks_save(name="a", url="http://x/", cron="* * * * *", headers={"X-A": "1"})
    hooks.create_hook.assert_called_once_with(
        "a", "webhook", cron="* * * * *", url="http://x/", headers=[{"name": "X-A", "value": "1"}]
    )
    server.hooks_save(name="b", command="id", run_at="2999-01-01T00:00:00Z")
    hooks.create_hook.assert_called_with("b", "command", run_at="2999-01-01T00:00:00Z", command="id")
    assert "error" in server.hooks_save(name="c") and "error" in server.hooks_save(command="id")


def test_hooks_save_updates_and_never_sends_a_secret_value(hooks):
    hooks.update_hook.return_value = {"name": "a"}
    server.hooks_save(hook="a", enabled=False, headers={"Authorization": None})
    hooks.update_hook.assert_called_once_with("a", enabled=False, headers=[{"name": "Authorization", "secret": True}])


def test_hooks_save_test_saves_nothing(hooks):
    hooks.test_hook.return_value = {"status": "success"}
    assert server.hooks_save(command="id", test=True, cron="* * * * *") == {"result": {"status": "success"}}
    hooks.test_hook.assert_called_once_with("command", command="id")
    hooks.create_hook.assert_not_called()


def test_hooks_run_waits_for_the_result(hooks, monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    hooks.run_hook.return_value = {"id": "r", "status": "running"}
    hooks.get_run.return_value = {"id": "r", "status": "success"}
    assert server.hooks_run("a") == {"run": {"id": "r", "status": "success"}}


def test_hooks_script_and_delete(hooks):
    hooks.create_script.side_effect = CerebroAPIError(409, "exists", response=MagicMock())
    hooks.replace_script.return_value = {"name": "a.sh", "content": "true"}
    assert server.hooks_script("a.sh", content="true") == {"script": {"name": "a.sh", "size_chars": 4}}
    server.hooks_script("a.sh", delete=True)
    hooks.delete_script.assert_called_once_with("a.sh")
    assert "error" in server.hooks_script(delete=True)
    hooks.delete_hook.side_effect = _api_error(403, "hooks are for administrators only")
    assert server.hooks_delete("a") == {"error": "hooks are for administrators only"}


def test_calendar_tools_are_thin():
    with patch.object(server, "_calendar") as calendar:
        calendar.create_event.return_value = {"id": "e", "title": "t", "location": None}
        assert server.calendar_save(title="t", start="2027-01-01") == {"event": {"id": "e", "title": "t"}}
        calendar.create_event.assert_called_once_with(title="t", start="2027-01-01")
        calendar.list_items.return_value = {
            "items": [{"id": "e", "title": "t", "color": "#000000", "editable": False}], "truncated": False, "unavailable": [],
        }  # fmt: skip
        assert server.calendar_items(start="2027-01-01") == {"items": [{"id": "e", "title": "t", "editable": False}]}
        assert "required" in server.calendar_save(title="t")["error"]
