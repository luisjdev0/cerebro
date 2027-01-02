"""`cerebro docs|flow category export|import`: routing, files and what is printed."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest
from cerebro_clients import DocsClient, FlowsClient

from cerebro_cli import docs_commands, flow_commands
from cerebro_cli.main import build_parser


def _result(items, **category):
    return {
        "dry_run": True,
        "category": {"slug": "eco", "exists": False, "problem": None, **category},
        "items": items,
        "create": 1,
        "replace": 0,
        "skip": 0,
        "reject": 0,
    }


def test_import_routes_options(tmp_path, capsys):
    archive = tmp_path / "eco.zip"
    archive.write_bytes(b"data")
    args = build_parser().parse_args(
        ["flow", "category", "import", str(archive), "--slug", "s", "--code", "C", "--existing", "replace", "--dry-run"]
    )
    client = MagicMock()
    client.import_category.return_value = _result(
        [{"identifier": "OPS-1", "code": "C-1", "title": "Bad\x1b[31m", "action": "create", "reason": None}]
    )
    flow_commands.cmd_category_import(args, client=client)
    client.import_category.assert_called_once_with(
        b"data", slug="s", name=None, existing="replace", dry_run=True, code="C"
    )
    out = capsys.readouterr().out
    assert "OPS-1 -> C-1" in out and "\x1b" not in out and "[dry run]" in out


def test_import_fails_when_the_category_cannot_take_it(tmp_path, capsys):
    archive = tmp_path / "eco.zip"
    archive.write_bytes(b"data")
    args = build_parser().parse_args(["docs", "category", "import", str(archive)])
    client = MagicMock()
    client.import_category.return_value = _result([], problem="archived")
    with pytest.raises(SystemExit):
        docs_commands.cmd_category_import(args, client=client)
    assert "archived" in capsys.readouterr().err


def test_export_does_not_overwrite_without_force(tmp_path):
    dest = tmp_path / "eco.zip"
    dest.write_bytes(b"old")
    parse = build_parser().parse_args
    client = MagicMock()
    with pytest.raises(SystemExit):
        docs_commands.cmd_category_export(parse(["docs", "category", "export", "eco", "--output", str(dest)]), client=client)
    client.export_category.assert_not_called()
    docs_commands.cmd_category_export(
        parse(["docs", "category", "export", "eco", "--output", str(dest), "--force"]), client=client
    )
    client.export_category.assert_called_once_with("eco", dest)


@pytest.mark.parametrize("client_class", [DocsClient, FlowsClient])
def test_client_requests(client_class, tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.url.params), request.content))
        return httpx.Response(200, content=b"zip") if request.method == "GET" else httpx.Response(200, json={})

    client = client_class("http://api", "token", transport=httpx.MockTransport(handler))
    client.export_category("eco", tmp_path / "eco.zip")
    client.import_category(b"zip", slug="other", dry_run=True)
    assert (tmp_path / "eco.zip").read_bytes() == b"zip"
    assert seen == [
        ("GET", "/categories/eco/export", {}, b""),
        ("POST", "/categories/import", {"existing": "skip", "dry_run": "true", "slug": "other"}, b"zip"),
    ]
