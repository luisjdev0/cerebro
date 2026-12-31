"""`cerebro size`: one `GET /size` per module, printed as tables."""

from __future__ import annotations

import argparse
from unittest.mock import MagicMock

import pytest
from cerebro_clients import CerebroAPIError, CerebroConnectionError

from cerebro_cli import main, size_commands


def _args(**kwargs):
    return argparse.Namespace(**{"module": None, "scope": None, "top": 10, **kwargs})


def _clients():
    memory, docs, flows = MagicMock(), MagicMock(), MagicMock()
    memory.size.return_value = {
        "contexts": [{"context": "work", "active_memories": 2, "active_chars": 1234, "inactive_chars": 0}],
        "totals": {"active_memories": 2, "active_chars": 1234, "inactive_chars": 0},
    }
    counts = {"documents": 1, "chars": 50, "archived_documents": 0, "archived_chars": 0, "history_chars": 0}
    docs.size.return_value = {
        "categories": [{"category": "notes", **counts}, {"category": "guides", **counts}],
        "totals": {**counts, "documents": 2, "chars": 100},
        "top": [{"category": "notes", "slug": "a-doc", "title": "[draft] T", "size_chars": 50}],
    }
    flows.size.return_value = {"categories": [], "totals": {"flows": 0, "chars": 0, "history_chars": 0}, "top": []}
    planner = MagicMock()
    planner.size.return_value = {
        "projects": [{"project": "web", "tasks": 3, "chars": 70}],
        "totals": {"tasks": 3, "chars": 70},
        "top": [{"project": "web", "id": "t1", "title": "Big task", "size_chars": 40}],
    }
    return {"memory": memory, "docs": docs, "flows": flows, "planner": planner}


def _api_error(status_code):
    return CerebroAPIError(status_code, "nope", response=MagicMock())


def test_prints_every_module(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    clients = _clients()
    size_commands.cmd_size(_args(top=3), clients=clients)
    out = capsys.readouterr().out
    for text in ("work", "1,234", "notes", "a-doc", "[draft] T", "total", "flows", "planner", "Big task"):
        assert text in out
    clients["memory"].size.assert_called_once_with(context=None)
    clients["docs"].size.assert_called_once_with(category=None, top=3)
    clients["planner"].size.assert_called_once_with(project=None, top=3)


def test_module_and_scope(capsys):
    clients = _clients()
    size_commands.cmd_size(_args(module="flows", scope="ops"), clients=clients)
    clients["flows"].size.assert_called_once_with(category="ops", top=10)
    clients["docs"].size.assert_not_called()


def test_inaccessible_module_is_reported_and_the_rest_printed(capsys):
    clients = _clients()
    clients["docs"].size.side_effect = _api_error(403)
    size_commands.cmd_size(_args(), clients=clients)
    captured = capsys.readouterr()
    assert "docs: no access" in captured.err and "work" in captured.out


@pytest.mark.parametrize("error", [_api_error(403), _api_error(500), CerebroConnectionError("http://x", RuntimeError())])
def test_single_module_failure_exits_1(error):
    clients = _clients()
    clients["docs"].size.side_effect = error
    with pytest.raises(SystemExit) as exc:
        size_commands.cmd_size(_args(module="docs"), clients=clients)
    assert exc.value.code == 1


def test_scope_needs_module():
    with pytest.raises(SystemExit) as exc:
        size_commands.cmd_size(_args(scope="x"), clients=_clients())
    assert exc.value.code == 2


def test_parser():
    args = main.build_parser().parse_args(["size", "--module", "docs", "--scope", "notes", "--top", "5"])
    assert (args.module, args.scope, args.top, args.func) == ("docs", "notes", 5, size_commands.cmd_size)
