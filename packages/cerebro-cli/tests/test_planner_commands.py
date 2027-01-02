"""`cerebro planner` commands call the client with what was typed, and print what it answers."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from cerebro_clients import CerebroAPIError

from cerebro_cli import planner_commands as commands
from cerebro_cli.main import build_parser

PROJECT = {
    "slug": "web",
    "name": "Web",
    "description": None,
    "memory_context": "web",
    "docs_category": None,
    "target_date": "2027-01-01",
    "archived_at": None,
    "progress": {"done": 1, "total": 2},
    "current_stage": {"id": "s1", "name": "Build", "target_date": None},
    "blocked": 0,
    "overdue": 1,
    "stages": [{"id": "s1", "name": "Build", "position": 0, "state": "in_progress", "start_date": None,
                "target_date": None, "progress": {"done": 1, "total": 2}}],
}
TASK = {
    "id": "t1",
    "title": "Task",
    "status": "blocked",
    "blocked_reason": "waiting",
    "due_date": "2027-01-01",
    "description": "text",
    "project": {"slug": "web", "name": "Web"},
    "stage": {"id": "s1", "name": "Build"},
}


PREVIEW = {
    "slug": "web",
    "memory_context": "web",
    "docs_category": None,
    "tasks": 2,
    "tasks_by_others": 1,
    "memories": 3,
    "memories_by_others": 2,
    "documents": 0,
    "documents_by_others": 0,
}


def run(*argv: str) -> MagicMock:
    client = MagicMock()
    client.get_project.return_value = client.create_project.return_value = PROJECT
    client.update_project.return_value = client.add_stage.return_value = client.update_stage.return_value = PROJECT
    client.list_projects.return_value = {"items": [PROJECT], "total": 1}
    client.get_board.return_value = {"project": PROJECT, "columns": [{"status": "blocked", "total": 1, "tasks": [TASK]}]}
    client.list_tasks.return_value = {"items": [TASK], "total": 1}
    client.get_task.return_value = client.create_task.return_value = TASK
    client.update_task.return_value = client.move_task.return_value = TASK
    client.delete_project.return_value = client.delete_stage.return_value = {"tasks_deleted": 0}
    client.get_deletion_preview.return_value = PREVIEW
    args = build_parser().parse_args(["planner", *argv])
    args.func(args, client=client)
    return client


def test_project_commands(capsys):
    run("project", "list")
    assert "[web] Web  1/2 done, stage: Build, 1 overdue, target 2027-01-01" in capsys.readouterr().out
    run("project", "show", "web")
    assert "1. Build  1/2 in_progress" in capsys.readouterr().out
    client = run("project", "create", "web", "--stage", "A", "--stage", "B")
    client.create_project.assert_called_once_with("web", "web", stages=[{"name": "A"}, {"name": "B"}])
    client = run("project", "update", "web", "--target-date", "")
    client.update_project.assert_called_once_with("web", target_date="")
    run("project", "archive", "web").archive_project.assert_called_once_with("web")
    run("project", "unarchive", "web").unarchive_project.assert_called_once_with("web")
    run("project", "delete", "web", "--force").delete_project.assert_called_once_with("web", force=True)


def test_board_and_stages(capsys):
    run("board", "web")
    assert "blocked (1)" in capsys.readouterr().out
    run("stage", "add", "web", "QA", "--position", "0").add_stage.assert_called_once_with("web", "QA", position=0)
    client = run("stage", "update", "web", "s1", "--name", "X")
    client.update_stage.assert_called_once_with("web", "s1", name="X")
    run("stage", "delete", "web", "s1").delete_stage.assert_called_once_with("web", "s1", force=False)


def test_task_commands(capsys):
    client = run("task", "list", "--status", "pending", "--status", "blocked", "--due", "overdue")
    assert client.list_tasks.call_args.kwargs["status"] == ["pending", "blocked"]
    assert "web: [blocked] Task  due 2027-01-01  (waiting)  t1" in capsys.readouterr().out
    run("task", "show", "t1")
    assert "description: text" in capsys.readouterr().out
    client = run("task", "add", "web", "T", "--due-date", "2027-01-01")
    client.create_task.assert_called_once_with("web", "T", due_date="2027-01-01")
    client = run("task", "update", "t1", "--due-time", "10:00", "--timezone", "Europe/Madrid")
    client.update_task.assert_called_once_with("t1", due_time="10:00", timezone="Europe/Madrid")
    client = run("task", "update", "t1", "--status", "done")
    client.update_task.assert_called_once_with("t1", status="done")
    client = run("task", "move", "t1", "--before", "t2")
    client.move_task.assert_called_once_with("t1", status=None, before_id="t2", blocked_reason=None)
    run("task", "delete", "t1").delete_task.assert_called_once_with("t1")


def test_api_errors_exit_with_the_reason(capsys):
    client = MagicMock()
    client.get_project.side_effect = CerebroAPIError(404, "project 'x' not found", response=MagicMock())
    args = build_parser().parse_args(["planner", "project", "show", "x"])
    with pytest.raises(SystemExit):
        commands.cmd_project_show(args, client=client)
    assert "project 'x' not found" in capsys.readouterr().err


def test_delete_preview_lists_what_would_go(capsys):
    client = run("project", "delete-preview", "web")
    client.get_deletion_preview.assert_called_once_with("web")
    out = capsys.readouterr().out
    assert "3 memories (2 created by other people)" in out and "memory_context: web" in out


def test_delete_reports_memories_and_documents(capsys):
    client = MagicMock()
    client.delete_project.return_value = {"tasks_deleted": 1, "memories_deleted": 3, "documents_deleted": 0}
    args = build_parser().parse_args(["planner", "project", "delete", "web", "--force"])
    args.func(args, client=client)
    assert "deleted (1 tasks, 3 memories)" in capsys.readouterr().out
