"""Temporary export and import links: single use, expiry and the maker's permissions when used."""

from __future__ import annotations

import asyncio
import logging
import uuid

import pytest

from cerebro_docs import links
from cerebro_docs.auth import hash_token
from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _connect,
    _make_category,
    _make_document,
    _make_user_token,
    client,
    root_headers,
)
from .test_category_transfer import _item, _slug, _user, _zip


def _sql(query: str, *args):
    async def run():
        conn = await _connect(get_settings().database_url)
        try:
            return await conn.fetch(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def _export_link(client, headers, category) -> str:
    resp = client.post(f"/categories/{category}/export-link", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["path"]


def _import_link(client, headers, **body) -> str:
    resp = client.post("/categories/import-link", json=body, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["path"]


def test_a_link_works_once_and_only_for_its_action(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    _make_document(client, owner, category, slug="a", content="mine")
    path = _export_link(client, owner, category)
    assert client.put(path, content=b"x").status_code == 404  # not an upload link
    first = client.get(path)
    assert first.status_code == 200 and first.content.startswith(b"PK")
    assert first.headers["cache-control"] == "no-store"
    assert client.get(path).status_code == 404

    upload = _import_link(client, owner, slug=_slug())
    assert client.get(upload).status_code == 404
    done = client.put(upload, content=first.content)
    assert done.status_code == 200, done.text
    assert done.json()["create"] == 1
    assert client.put(upload, content=first.content).status_code == 404


def test_the_link_does_what_its_maker_may_do(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    other, _ = _user()
    _make_document(client, owner, category, slug="theirs", content="secret")
    assert client.post(f"/categories/{category}/export-link", headers=other).status_code == 404
    upload = _import_link(client, other, slug=category, existing="replace")
    body = client.put(upload, content=_zip([_item("theirs")], {"documents/theirs.md": "stolen"})).json()
    assert (body["reject"], body["replace"]) == (1, 0)

    reader, _ = _user(scopes=("read",))
    assert client.post("/categories/import-link", json={}, headers=reader).status_code == 403
    limited, _ = _user(categories=["elsewhere"])
    assert client.post("/categories/import-link", json={"slug": category}, headers=limited).status_code == 403


def test_a_dry_run_link_writes_nothing(client, root_headers):
    target = _slug()
    upload = _import_link(client, root_headers, slug=target, dry_run=True)
    body = client.put(upload, content=_zip([_item("a")], {"documents/a.md": "x"})).json()
    assert (body["dry_run"], body["create"]) == (True, 1)
    assert client.get(f"/categories/{target}/export", headers=root_headers).status_code == 404


def test_an_expired_link_is_dead(client, root_headers):
    category = _make_category(client, root_headers)
    path = _export_link(client, root_headers, category)
    _sql("UPDATE cerebro_docs.transfer_links SET expires_at = now() - interval '1 second'")
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    "ending",
    ["revoked_at = now()", "disabled_at = now()", "expires_at = now() - interval '1 second'"],
)
def test_a_link_dies_with_its_token(client, root_headers, ending):
    category = _make_category(client, root_headers)
    token, _ = _make_user_token(
        get_settings().database_url, access_level="admin", scopes=["read", "write"]
    )
    headers = {"Authorization": f"Bearer {token}"}
    path = _export_link(client, headers, category)
    upload = _import_link(client, headers)
    _sql(f"UPDATE cerebro_auth.api_tokens SET {ending} WHERE token_hash = $1", hash_token(token))
    assert client.get(path).status_code == 404
    assert client.put(upload, content=b"x").status_code == 404


def test_only_hashes_are_stored_and_logs_hide_the_secret(client, root_headers):
    category = _make_category(client, root_headers)
    secret = _export_link(client, root_headers, category).rsplit("/", 1)[1]
    assert not any(secret in str(dict(row)) for row in _sql("SELECT * FROM cerebro_docs.transfer_links"))
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s"', ("1.2.3.4", "GET", f"/transfers/{secret}"), None
    )
    assert links.RedactLinks().filter(record)
    assert secret not in record.getMessage() and "/transfers/[redacted]" in record.getMessage()


def test_the_upload_keeps_the_body_limit(client, root_headers, monkeypatch):
    monkeypatch.setattr("cerebro_docs.transfer.MAX_ZIP_BYTES", 10)
    upload = _import_link(client, root_headers)
    assert client.put(upload, content=b"x" * 100).status_code == 413
