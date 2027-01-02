"""Category export and import: round trip, who may read and replace what, and hostile files."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest

from cerebro_docs import transfer
from cerebro_docs.config import get_settings

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _make_category,
    _make_document,
    _make_user_token,
    client,
    root_headers,
)


def _user(*, categories: list[str] | None = None, scopes=("read", "write")) -> tuple[dict[str, str], uuid.UUID]:
    token, user_id = _make_user_token(
        get_settings().database_url,
        access_level="user",
        scopes=list(scopes),
        allowed_modules=["docs"],
        module_scopes={"docs": {"categories": categories}} if categories is not None else None,
    )
    return {"Authorization": f"Bearer {token}"}, user_id


def _slug() -> str:
    return f"x-{uuid.uuid4().hex[:10]}"


def _export(client, headers, category: str) -> bytes:
    resp = client.get(f"/categories/{category}/export", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/zip"
    return resp.content


def _import(client, headers, data: bytes, **params):
    return client.post(
        "/categories/import", params=params, content=data, headers={**headers, "Content-Type": "application/zip"}
    )


def _files(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {name: zf.read(name).decode() for name in zf.namelist()}


def _zip(items: list[dict] | None = None, files: dict[str, bytes | str] | None = None, **manifest) -> bytes:
    body = {
        "format": "cerebro-category",
        "version": 1,
        "kind": "documents",
        "category": {"slug": _slug(), "name": "Imported", "description": None, "hidden": False},
        "items": items or [],
        **manifest,
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("category.json", json.dumps(body))
        for name, content in (files or {}).items():
            zf.writestr(name, content)
    return out.getvalue()


def _item(identifier: str, file: str | None = None, title: str = "T") -> dict:
    return {"identifier": identifier, "title": title, "file": file or f"documents/{identifier}.md"}


def _document(client, headers, category, slug):
    return client.get(f"/documents/{category}/{slug}", headers=headers)


def test_round_trip_into_a_new_category(client, root_headers):
    source = _make_category(client, root_headers)
    _make_document(client, root_headers, source, slug="one", title="One", content="# One\n\naccent é")
    _make_document(client, root_headers, source, slug="with/slash", title="Two", content="two")
    gone = _make_document(client, root_headers, source, slug="gone", title="Gone", content="old")
    assert client.post(f"/documents/{gone['id']}/archive", headers=root_headers).status_code == 200

    data = _export(client, root_headers, source)
    files = _files(data)
    manifest = json.loads(files["category.json"])
    assert (manifest["format"], manifest["version"], manifest["kind"]) == ("cerebro-category", 1, "documents")
    assert {i["identifier"] for i in manifest["items"]} == {"one", "with/slash"}  # nothing archived
    assert files["documents/one.md"] == "# One\n\naccent é"
    assert all(".." not in name and name.count("/") <= 1 for name in files)

    target = _slug()
    preview = _import(client, root_headers, data, slug=target, name="Copy", dry_run=True).json()
    assert (preview["create"], preview["category"]["exists"], preview["category"]["name"]) == (2, False, "Copy")
    assert client.get(f"/categories/{target}/export", headers=root_headers).status_code == 404  # nothing written

    done = _import(client, root_headers, data, slug=target, name="Copy")
    assert done.status_code == 200, done.text
    assert (done.json()["create"], done.json()["reject"]) == (2, 0)
    assert _document(client, root_headers, target, "one").json()["content"] == "# One\n\naccent é"


def test_existing_documents_are_skipped_or_replaced_with_history(client, root_headers):
    category = _make_category(client, root_headers)
    owner, owner_id = _user()
    doc = _make_document(client, owner, category, slug="a", title="A", content="first")
    data = _export(client, owner, category)
    client.patch(
        f"/documents/{doc['id']}", json={"title": "A", "content": "second", "category": category}, headers=owner
    )
    before = client.get("/categories", headers=root_headers).json()

    skipped = _import(client, owner, data, name="Renamed").json()
    assert (skipped["skip"], skipped["replace"], skipped["items"][0]["existing_title"]) == (1, 0, "A")
    assert _document(client, owner, category, "a").json()["content"] == "second"

    replaced = _import(client, owner, data, existing="replace", name="Renamed").json()
    assert replaced["replace"] == 1
    now = _document(client, owner, category, "a").json()
    assert (now["content"], now["id"], now["owner_user_id"]) == ("first", doc["id"], str(owner_id))
    versions = client.get(f"/documents/{doc['id']}/versions", headers=owner).json()
    assert versions[0]["content"] == "second"
    # Importing into a category never changes it.
    assert client.get("/categories", headers=root_headers).json() == before


def test_export_holds_only_what_the_caller_reads(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    other, _ = _user()
    _make_document(client, owner, category, slug="mine", content="mine")
    _make_document(client, other, category, slug="theirs", content="secret")

    assert set(_files(_export(client, owner, category))) == {"category.json", "documents/mine.md"}
    outsider, _ = _user()
    assert client.get(f"/categories/{category}/export", headers=outsider).status_code == 404
    limited, _ = _user(categories=[_make_category(client, root_headers)])
    assert client.get(f"/categories/{category}/export", headers=limited).status_code == 403


def test_import_cannot_touch_or_reveal_what_belongs_to_someone_else(client, root_headers):
    category = _make_category(client, root_headers)
    owner, _ = _user()
    intruder, _ = _user()
    _make_document(client, owner, category, slug="theirs", title="Private title", content="secret")
    data = _zip([_item("theirs", title="stolen")], {"documents/theirs.md": "stolen"}, category={"slug": category, "name": "n"})

    for existing in ("skip", "replace"):
        resp = _import(client, intruder, data, existing=existing)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert (body["reject"], body["items"][0]["existing_title"], body["category"]["name"]) == (1, None, None)
        assert "Private" not in resp.text and "secret" not in resp.text
    assert _document(client, owner, category, "theirs").json()["content"] == "secret"


def test_import_needs_write_and_the_token_scope(client, root_headers):
    data = _zip([_item("a")], {"documents/a.md": "x"})
    reader, _ = _user(scopes=("read",))
    assert _import(client, reader, data, dry_run=True).status_code == 403
    limited, _ = _user(categories=["somewhere-else"])
    preview = _import(client, limited, data, dry_run=True).json()
    assert preview["category"]["problem"] and preview["items"] == []
    assert _import(client, limited, data).status_code == 403
    assert client.post("/categories/import", content=data).status_code == 401


def test_archived_category_takes_nothing(client, root_headers):
    category = _make_category(client, root_headers)
    assert client.post(f"/categories/{category}/archive", headers=root_headers).status_code == 200
    data = _zip([_item("a")], {"documents/a.md": "x"})
    assert _import(client, root_headers, data, slug=category).status_code == 409


def test_items_that_cannot_be_imported_are_reported_and_the_rest_saved(client, root_headers):
    target = _slug()
    items = [
        _item("good"),
        _item("empty"),
        _item("missing"),
        _item("nul"),
        _item("binary"),
        _item("long", title="t" * 600),
        _item("good", file="documents/again.md"),
    ]
    files = {
        "documents/good.md": "fine",
        "documents/empty.md": "",
        "documents/nul.md": "a\x00b",
        "documents/binary.md": b"\xff\xfe\x00",
        "documents/long.md": "x",
        "documents/again.md": "x",
        "../../escape.md": "never read",
    }
    body = _import(client, root_headers, _zip(items, files), slug=target).json()
    assert (body["create"], body["reject"]) == (1, 6)
    assert all(i["reason"] for i in body["items"] if i["action"] == "reject")
    assert _document(client, root_headers, target, "good").json()["content"] == "fine"


def test_the_token_of_a_file_is_not_trusted(client, root_headers):
    for data in (
        b"not a zip",
        _zip(kind="flows"),
        _zip(version=2),
        _zip(format="other"),
        _zip(items="nope"),
        _zip([_item("a", file="documents/x.md"), _item("b", file="documents/x.md")], {"documents/x.md": "x"}),
    ):
        resp = _import(client, root_headers, data, dry_run=True)
        assert resp.status_code == 422, resp.text


@pytest.mark.parametrize("name", ["MAX_ITEMS", "MAX_TOTAL_BYTES", "MAX_ZIP_BYTES"])
def test_limits(client, root_headers, monkeypatch, name):
    category = _make_category(client, root_headers)
    _make_document(client, root_headers, category, slug="a", content="x" * 100)
    _make_document(client, root_headers, category, slug="b", content="y" * 100)
    data = _export(client, root_headers, category)
    monkeypatch.setattr(transfer, name, 1)
    assert client.get(f"/categories/{category}/export", headers=root_headers).status_code == 413
    assert _import(client, root_headers, data, dry_run=True).status_code == 413


def test_an_oversized_entry_is_not_expanded(monkeypatch):
    monkeypatch.setattr(transfer, "MAX_ENTRY_BYTES", 1000)
    package = transfer.read_zip(_zip([_item("bomb")], {"documents/bomb.md": "0" * 100_000}))
    assert package.items[0].text is None and "larger" in package.items[0].error


def test_a_new_category_follows_the_rules_of_creation(client, root_headers):
    data = _zip()
    for params in ({"slug": ""}, {"slug": "a/b"}, {"slug": _slug(), "name": ""}):
        assert _import(client, root_headers, data, **params).status_code == 422
