"""Category export and import tools: a file path over stdio, a single-use link over HTTP, and
never the file's content in what the model sees."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from cerebro_mcp import server


@pytest.fixture
def docs(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(server, "_docs", fake)
    monkeypatch.setattr(server, "HTTP_MODE", False)
    return fake


@pytest.fixture
def remote(monkeypatch, docs):
    monkeypatch.setattr(server, "HTTP_MODE", True)
    monkeypatch.setenv("CEREBRO_PUBLIC_URL", "https://brain.example/")
    return docs


def _report(items):
    return {
        "dry_run": False, "category": {"slug": "eco"}, "items": items,
        "create": len(items), "replace": 0, "skip": 0, "reject": 0, "source": {},
    }


def test_export_writes_a_file_and_returns_its_path(docs, tmp_path):
    docs.export_category.side_effect = lambda slug, dest: dest.write_bytes(b"PKsecret")
    dest = tmp_path / "eco.zip"
    out = server.docs_export_category("eco", path=str(dest))
    assert out == {"path": str(dest), "size_bytes": 8}
    assert "already exists" in server.docs_export_category("eco", path=str(dest))["error"]
    assert server.docs_export_category("eco", path=str(dest), overwrite=True)["path"] == str(dest)
    assert "error" in server.docs_export_category("eco", path=str(tmp_path / "eco.sh"))


def test_import_reads_only_a_zip(docs, tmp_path):
    archive = tmp_path / "eco.zip"
    archive.write_bytes(b"PK content")
    docs.import_category.return_value = _report([{"identifier": "a", "title": "t", "action": "create"}])
    out = server.docs_import_category(path=str(archive), existing="replace", dry_run=True)
    docs.import_category.assert_called_once_with(
        b"PK content", slug=None, name=None, existing="replace", dry_run=True
    )
    assert out["items"] == [{"identifier": "a", "action": "create"}]

    docs.import_category.reset_mock()
    other = tmp_path / "notes.txt"
    other.write_bytes(b"PK secret")
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"secret")
    for path in (None, str(other), str(fake), str(tmp_path / "missing.zip")):
        assert "error" in server.docs_import_category(path=path)
    docs.import_category.assert_not_called()


def test_remote_answers_with_links_and_takes_no_path(remote, tmp_path):
    remote.create_export_link.return_value = {"path": "/transfers/abc", "expires_at": "soon"}
    remote.create_import_link.return_value = {"path": "/transfers/def", "expires_at": "soon"}
    assert server.docs_export_category("eco")["download_url"] == "https://brain.example/api/docs/transfers/abc"
    out = server.docs_import_category(slug="other", dry_run=True)
    assert out["upload_url"] == "https://brain.example/api/docs/transfers/def" and out["method"] == "PUT"
    remote.create_import_link.assert_called_once_with(slug="other", name=None, existing="skip", dry_run=True)

    secret = tmp_path / "server.zip"
    secret.write_bytes(b"PK")
    assert "error" in server.docs_import_category(path=str(secret))
    assert "error" in server.docs_export_category("eco", path=str(tmp_path / "out.zip"))
    remote.import_category.assert_not_called()
    remote.export_category.assert_not_called()
