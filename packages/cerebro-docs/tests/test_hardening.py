"""Scope narrowing, cost of section parsing and write limits."""

from __future__ import annotations

import asyncio
import time

import asyncpg
import pytest

from cerebro_docs.auth import _narrow_module_scopes
from cerebro_docs.config import get_settings
from cerebro_docs.sections import apply_section_patch, find_headings, outline, read_section

from .test_documents import _make_category, _make_document, auth_headers, client  # noqa: F401

MAX = 1_000_000


@pytest.mark.parametrize("token_value", [None, "a", {"a": 1}])
def test_a_token_value_that_is_not_a_list_never_widens_the_group_list(token_value):
    base = {"docs": {"categories": ["a", "b"]}}
    categories = _narrow_module_scopes(base, {"docs": {"categories": token_value}})["docs"]["categories"]
    assert set(categories) <= {"a", "b"}


def test_heading_ranges_and_sizes():
    doc = "intro\n# A\ntext\n## B  \n### C\n## D\n# E\n"
    assert [(h.title, h.level, h.start_line, h.end_line) for h in find_headings(doc)] == [
        ("A", 1, 1, 6), ("B", 2, 3, 5), ("C", 3, 4, 5), ("D", 2, 5, 6), ("E", 1, 6, 7)
    ]
    preamble, entries = outline(doc)
    assert preamble == 6 and [e["size_chars"] for e in entries] == [len(read_section(doc, h)) for h in "ABCDE"]


@pytest.mark.parametrize(
    "document",
    ["# h\n" * 60_000, "###### h\n" * 30_000, "# a" + " " * 100_000 + "b\n"],
    ids=["many-headings", "many-deep-headings", "long-whitespace"],
)
def test_section_parsing_is_linear(document):
    start = time.perf_counter()
    outline(document)
    apply_section_patch(document, heading="absent", operation="append", body="x", create_if_missing=True)
    assert time.perf_counter() - start < 3.0


def test_document_limits_on_create_update_and_section_patch(client, auth_headers):
    category = _make_category(client, auth_headers)
    doc = _make_document(client, auth_headers, category, content="# S\n" + "a" * (MAX - 4))
    url = f"/documents/{doc['id']}"
    base = {"category": category, "title": "t", "content": "ok"}

    for too_long in ({"content": "a" * (MAX + 1)}, {"title": "t" * 501}):
        assert client.post("/documents", headers=auth_headers, json={**base, **too_long}).status_code == 422
        assert client.patch(url, headers=auth_headers, json={**base, **too_long}).status_code == 422
    r = client.patch(f"{url}/section", headers=auth_headers, json={"heading": "S", "operation": "append", "body": "more"})
    assert r.status_code == 422 and "limit" in r.text, r.text
    r = client.patch(f"{url}/section", headers=auth_headers, json={"heading": "S", "operation": "replace", "body": "short"})
    assert r.status_code == 200, r.text


def test_an_existing_document_over_the_limit_stays_readable(client, auth_headers):
    category = _make_category(client, auth_headers)
    doc = _make_document(client, auth_headers, category)

    async def grow() -> None:
        conn = await asyncpg.connect(dsn=get_settings().database_url)
        try:
            await conn.execute(
                "UPDATE cerebro_docs.documents SET content = $2, title = $3 WHERE id = $1",
                doc["id"], "# S\n" + "b " * 600_000, "t" * 600,
            )
        finally:
            await conn.close()

    asyncio.run(grow())
    got = client.get(f"/documents/{category}/{doc['slug']}", headers=auth_headers, params={"section": "S"})
    assert got.status_code == 200, got.text
    assert client.get(f"/documents?category={category}", headers=auth_headers).status_code == 200
