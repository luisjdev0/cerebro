"""`cerebro hooks` commands call the client with what was typed, and print what it answers."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from cerebro_clients import CerebroAPIError

from cerebro_cli import hooks_commands as commands
from cerebro_cli.main import build_parser

HOOK = {
    "id": "h1", "name": "n", "kind": "webhook", "enabled": True, "cron": "0 3 * * *", "run_at": None,
    "timezone": "UTC", "next_run_at": "2027-01-01T03:00:00Z", "last_run_status": "failed", "description": None,
    "method": "POST", "url": "http://x/", "retries": 0, "timeout_seconds": 30, "body": None, "command": None,
    "script": None, "args": [], "headers": [{"name": "X-Key", "value": None, "secret": True}],
}  # fmt: skip


def run(*argv, client=None):
    client = client or MagicMock()
    args = build_parser().parse_args(["hooks", *argv])
    args.func(args, client=client)
    return client


def test_create_a_webhook(capsys, monkeypatch):
    client = MagicMock()
    client.create_hook.return_value = HOOK
    monkeypatch.setattr(commands.getpass, "getpass", lambda prompt: "typed")
    run(
        "create", "n", "--url", "http://x/", "--cron", "0 3 * * *", "--header", "X-A: 1:2",
        "--secret-header", "X-Key", "--retries", "2", "--disabled", client=client,
    )  # fmt: skip
    client.create_hook.assert_called_once_with(
        "n",
        "webhook",
        cron="0 3 * * *",
        url="http://x/",
        retries=2,
        headers=[{"name": "X-A", "secret": False, "value": "1:2"}, {"name": "X-Key", "secret": True, "value": "typed"}],
        enabled=False,
    )
    out = capsys.readouterr().out
    assert "[webhook] n" in out and "X-Key: (secret)" in out


def test_create_a_command_with_a_script():
    client = MagicMock()
    client.create_hook.return_value = {**HOOK, "kind": "command", "script": "a.sh", "args": ["-v"]}
    run("create", "n", "--script", "a.sh", "--arg=-v", "--at", "2027-01-01T09:00:00", "--timeout", "60", client=client)
    client.create_hook.assert_called_once_with(
        "n", "command", script="a.sh", run_at="2027-01-01T09:00:00", timeout_seconds=60, args=["-v"]
    )


def test_update_keeps_a_secret_named_without_a_value():
    client = MagicMock()
    client.update_hook.return_value = HOOK
    run("update", "n", "--secret-header", "X-Key", client=client)
    client.update_hook.assert_called_once_with("n", headers=[{"name": "X-Key", "secret": True}])


@pytest.mark.parametrize(("verb", "enabled"), [("enable", True), ("disable", False)])
def test_enable_and_disable(verb, enabled):
    client = MagicMock()
    client.update_hook.return_value = HOOK
    run(verb, "n", client=client)
    client.update_hook.assert_called_once_with("n", enabled=enabled)


def test_run_and_wait_exits_1_when_it_fails(monkeypatch, capsys):
    monkeypatch.setattr(commands.time, "sleep", lambda s: None)
    client = MagicMock()
    client.run_hook.return_value = {"id": "r", "status": "running"}
    client.get_run.return_value = {"status": "failed", "exit_code": 2, "http_status": None, "error": "exit code 2", "output": "boom\n"}
    with pytest.raises(SystemExit):
        run("run", "n", "--wait", client=client)
    assert "failed  exit code 2" in capsys.readouterr().out


def test_upload_replaces_only_when_asked(tmp_path, capsys):
    path = tmp_path / "a.sh"
    path.write_text("echo hi\n")
    client = MagicMock()
    client.create_script.side_effect = CerebroAPIError(409, "exists", response=MagicMock())
    client.replace_script.return_value = {"name": "a.sh", "size_bytes": 8}
    with pytest.raises(SystemExit):
        run("script", "upload", str(path), client=client)
    client.replace_script.assert_not_called()
    run("script", "upload", str(path), "--replace", client=client)
    client.replace_script.assert_called_once_with("a.sh", "echo hi\n")
    assert "replaced" in capsys.readouterr().out


def test_what_to_run_is_required(capsys):
    with pytest.raises(SystemExit):
        run("create", "n", "--cron", "* * * * *")
    assert "--url" in capsys.readouterr().err
