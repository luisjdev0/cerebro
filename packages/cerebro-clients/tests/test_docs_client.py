"""`DocsClient` must route each method to the correct endpoint/verb/params of the
cerebro-docs API and must not leak any decision of its own -- same criterion as
test_memory_client.py (see its docstring), no live API needed."""

from __future__ import annotations

import pytest

from cerebro_clients.base import CerebroAPIError, CerebroConnectionError
from cerebro_clients.docs_client import DocsClient

from ._helpers import RaisingTransport, RecordingTransport


def make_client(transport, **kwargs) -> DocsClient:
    return DocsClient(base_url="http://test-docs", token="tok-abc", agent="test-agent", transport=transport, **kwargs)


def test_auth_and_agent_headers_are_set():
    transport = RecordingTransport()
    make_client(transport).health()
    headers = transport.last["headers"]
    assert headers["authorization"] == "Bearer tok-abc"
    assert headers["x-agent-name"] == "test-agent"


def test_health():
    transport = RecordingTransport(response_json={"status": "ok"})
    result = make_client(transport).health()
    assert transport.last["method"] == "GET"
    assert transport.last["path"] == "/health"
    assert result == {"status": "ok"}


class TestCategories:
    def test_create_category_minimal(self):
        transport = RecordingTransport()
        make_client(transport).create_category("eco", "Ecosistema")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/categories"
        assert transport.last["json"] == {"slug": "eco", "name": "Ecosistema", "hidden": False, "locked": False}

    def test_create_category_with_description(self):
        transport = RecordingTransport()
        make_client(transport).create_category("eco", "Ecosistema", description="algo")
        assert transport.last["json"] == {
            "slug": "eco",
            "name": "Ecosistema",
            "description": "algo",
            "hidden": False,
            "locked": False,
        }

    def test_create_category_hidden_and_locked(self):
        transport = RecordingTransport()
        make_client(transport).create_category("eco", "Ecosistema", hidden=True, locked=True)
        assert transport.last["json"] == {
            "slug": "eco",
            "name": "Ecosistema",
            "hidden": True,
            "locked": True,
        }

    def test_update_category_can_toggle_hidden(self):
        transport = RecordingTransport()
        make_client(transport).update_category("eco", hidden=True)
        assert transport.last["json"] == {"hidden": True}

    def test_list_categories(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_categories()
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/categories"

    def test_update_category_only_sends_given_fields(self):
        transport = RecordingTransport()
        make_client(transport).update_category("eco", new_slug="ecosistema-nuevo")
        assert transport.last["method"] == "PATCH"
        assert transport.last["path"] == "/categories/eco"
        assert transport.last["json"] == {"slug": "ecosistema-nuevo"}

    def test_update_category_all_fields(self):
        transport = RecordingTransport()
        make_client(transport).update_category("eco", new_slug="eco2", name="N", description="D")
        assert transport.last["json"] == {"slug": "eco2", "name": "N", "description": "D"}

    def test_delete_category(self):
        transport = RecordingTransport()
        make_client(transport).delete_category("eco", force=True)
        assert transport.last["method"] == "DELETE"
        assert transport.last["path"] == "/categories/eco"
        assert transport.last["params"] == {"force": "true"}


class TestDocuments:
    def test_create_document_minimal(self):
        transport = RecordingTransport()
        make_client(transport).create_document("Titulo", "contenido", "eco")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/documents"
        assert transport.last["json"] == {"title": "Titulo", "content": "contenido", "category": "eco"}

    def test_create_document_with_explicit_slug(self):
        transport = RecordingTransport()
        make_client(transport).create_document("Titulo", "contenido", "eco", slug="mi-slug")
        assert transport.last["json"]["slug"] == "mi-slug"

    def test_get_document_outline_and_section(self):
        transport = RecordingTransport()
        client = make_client(transport)
        client.get_document("eco", "mi-doc", view="outline")
        assert transport.last["params"] == {"view": "outline"}
        client.get_document("eco", "mi-doc", section="## A & B")
        assert transport.last["params"] == {"section": "## A & B"}

    def test_get_document_versions_params(self):
        transport = RecordingTransport(response_json=[])
        client = make_client(transport)
        client.get_document_versions("d1")
        assert transport.last["path"] == "/documents/d1/versions"
        assert transport.last["params"] == {}
        client.get_document_versions("d1", view="summary")
        assert transport.last["params"] == {"view": "summary"}
        client.get_document_versions("d1", version=3)
        assert transport.last["params"] == {"version": "3"}

    def test_get_document(self):
        transport = RecordingTransport()
        make_client(transport).get_document("eco", "mi-doc")
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/documents/eco/mi-doc"

    def test_list_documents_defaults(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_documents()
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/documents"
        assert transport.last["params"] == {"limit": "20", "offset": "0"}

    def test_list_documents_with_category_and_q_is_the_same_endpoint_as_search(self):
        # docs_list and docs_search (cerebro-mcp/cerebro-cli) are two surfaces over
        # THIS same method/endpoint - there's no duplicated business logic here.
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_documents(category="eco", q="busqueda", limit=5, offset=10)
        params = transport.last["params"]
        assert params == {"limit": "5", "offset": "10", "category": "eco", "q": "busqueda"}

    def test_update_document(self):
        transport = RecordingTransport()
        make_client(transport).update_document("doc-1", "Nuevo titulo", "nuevo contenido", "otra-cat")
        assert transport.last["method"] == "PATCH"
        assert transport.last["path"] == "/documents/doc-1"
        assert transport.last["json"] == {
            "title": "Nuevo titulo",
            "content": "nuevo contenido",
            "category": "otra-cat",
        }

    def test_update_document_with_slug(self):
        transport = RecordingTransport()
        make_client(transport).update_document("doc-1", "T", "C", "cat", slug="nuevo-slug")
        assert transport.last["json"]["slug"] == "nuevo-slug"

    def test_patch_section_defaults(self):
        transport = RecordingTransport()
        make_client(transport).patch_section("doc-1", "## Intro", "replace")
        assert transport.last["method"] == "PATCH"
        assert transport.last["path"] == "/documents/doc-1/section"
        assert transport.last["json"] == {
            "heading": "## Intro",
            "operation": "replace",
            "body": "",
            "create_if_missing": False,
            "new_heading_level": 2,
        }

    def test_patch_section_full(self):
        transport = RecordingTransport()
        make_client(transport).patch_section(
            "doc-1", "New section", "append", body="new text", create_if_missing=True, new_heading_level=3
        )
        assert transport.last["json"] == {
            "heading": "New section",
            "operation": "append",
            "body": "new text",
            "create_if_missing": True,
            "new_heading_level": 3,
        }

    def test_delete_document(self):
        transport = RecordingTransport()
        make_client(transport).delete_document("doc-1")
        assert transport.last["method"] == "DELETE"
        assert transport.last["path"] == "/documents/doc-1"

    def test_archive_document(self):
        transport = RecordingTransport()
        make_client(transport).archive_document("doc-1")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/documents/doc-1/archive"

    def test_unarchive_document(self):
        transport = RecordingTransport()
        make_client(transport).unarchive_document("doc-1")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/documents/doc-1/unarchive"

    def test_list_archived_documents_defaults(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_archived_documents()
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/documents/archived"
        assert transport.last["params"] == {"limit": "20", "offset": "0"}

    def test_list_archived_documents_with_category(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_archived_documents(category="eco")
        assert transport.last["params"]["category"] == "eco"

    def test_listings_send_view_only_when_not_full(self):
        transport = RecordingTransport(response_json=[])
        client = make_client(transport)
        client.list_documents(view="summary")
        assert transport.last["params"]["view"] == "summary"
        client.list_archived_documents(view="summary")
        assert transport.last["params"]["view"] == "summary"
        client.list_documents(view="full")
        assert "view" not in transport.last["params"]

    def test_get_document_versions(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).get_document_versions("doc-1")
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/documents/doc-1/versions"


def test_get_stats():
    transport = RecordingTransport(response_json={"categories": 0, "documents": 0, "versions": 0})
    make_client(transport).get_stats()
    assert transport.last["method"] == "GET"
    assert transport.last["path"] == "/stats"


class TestErrorPropagation:
    def test_http_error_raises_cerebro_api_error_with_detail(self):
        transport = RecordingTransport(response_json={"detail": "category does not exist"}, status_code=404)
        client = make_client(transport)
        with pytest.raises(CerebroAPIError) as exc_info:
            client.create_document("T", "C", "no-existe")
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "category does not exist"

    def test_connection_failure_raises_cerebro_connection_error(self):
        client = make_client(RaisingTransport())
        with pytest.raises(CerebroConnectionError):
            client.health()


def test_size_routes_to_endpoint():
    transport = RecordingTransport(response_json={})
    client = DocsClient(base_url="http://test", token="t", agent="a", transport=transport)
    client.size()
    assert (transport.last["method"], transport.last["path"], transport.last["params"]) == ("GET", "/size", {"top": "10"})
    client.size(category="c1", top=3)
    assert transport.last["params"] == {"top": "3", "category": "c1"}
