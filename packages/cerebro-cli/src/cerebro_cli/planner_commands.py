"""`cerebro planner <subcommand>`: projects, stages and tasks via `PlannerClient`, with no
business logic of its own beyond formatting console output."""

from __future__ import annotations

import argparse
import sys
from contextlib import contextmanager
from typing import Any, Iterator

from cerebro_clients import CerebroAPIError, CerebroConnectionError, PlannerClient

STATUSES = ("pending", "in_progress", "blocked", "done")
CLEARABLE = 'pass "" to clear it'


def _client() -> PlannerClient:
    return PlannerClient()


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-planner: {exc}", file=sys.stderr)
        sys.exit(1)
    except CerebroAPIError as exc:
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
        sys.exit(1)


def _given(args: argparse.Namespace, *names: str) -> dict[str, Any]:
    """The options the user passed; an empty string is sent as is and clears the field."""
    return {name: getattr(args, name) for name in names if getattr(args, name, None) is not None}


def _progress(progress: dict[str, int]) -> str:
    return f"{progress['done']}/{progress['total']}"


PROJECT_STATUSES = ("active", "paused", "done", "cancelled")


def _print_summary(project: dict[str, Any]) -> None:
    current = project["current_stage"]
    extra = [f"stage: {current['name']}" if current else "no open stage"]
    extra += [f"{project[key]} {key}" for key in ("blocked", "overdue") if project[key]]
    if project["target_date"]:
        extra.append(f"target {project['target_date']}")
    if project.get("status", "active") != "active":
        extra.insert(0, project["status"])
    if project["archived_at"]:
        extra.append("archived")
    print(f"[{project['slug']}] {project['name']}  {_progress(project['progress'])} done, {', '.join(extra)}")


def _print_project(project: dict[str, Any]) -> None:
    _print_summary(project)
    if project["description"]:
        print(f"  description: {project['description']}")
    for key, owned in (("memory_context", "owns_memory_context"), ("docs_category", "owns_docs_category")):
        if project[key]:
            note = " (the project's own)" if project.get(owned) else " (linked)"
            print(f"  {key}: {project[key]}{note}")
    for stage in project["stages"]:
        dates = " - ".join(d or "?" for d in (stage["start_date"], stage["target_date"]))
        dated = f", {dates}" if stage["start_date"] or stage["target_date"] else ""
        print(f"  {stage['position'] + 1}. {stage['name']}  {_progress(stage['progress'])} {stage['state']}{dated}  ({stage['id']})")


def _task_line(task: dict[str, Any]) -> str:
    due = f"  due {task['due_date']}" if task["due_date"] else ""
    if task.get("due_time"):
        due += f" {task['due_time']} ({task['timezone']})"
    reason = f"  ({task['blocked_reason']})" if task["blocked_reason"] else ""
    return f"[{task['status']}] {task['title']}{due}{reason}  {task['id']}"


def _print_task(task: dict[str, Any]) -> None:
    print(_task_line(task))
    print(f"  project: {task['project']['slug']}, stage: {task['stage']['name']}")
    if task.get("start_date"):
        at = f" {task['start_time']} ({task['timezone']})" if task.get("start_time") else ""
        print(f"  start_date: {task['start_date']}{at}")
    for key in ("started_at", "completed_at", "description"):
        if task.get(key):
            print(f"  {key}: {task[key]}")


# --------------------------------------------------------------------------- projects


def cmd_project_list(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_projects(include_archived=args.include_archived, limit=args.limit, offset=args.offset, status=args.status)
    for project in page["items"]:
        _print_summary(project)
    print(f"({len(page['items'])} of {page['total']} projects)")


def cmd_project_show(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        _print_project(client.get_project(args.slug))


def cmd_project_create(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    fields = _given(args, "description", "target_date", "memory_context", "docs_category")
    if args.stage:
        fields["stages"] = [{"name": name} for name in args.stage]
    with _errors():
        _print_project(client.create_project(args.slug, args.name or args.slug, **fields))


def cmd_project_update(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        fields = _given(args, "name", "description", "target_date", "memory_context", "docs_category", "status")
        _print_project(client.update_project(args.slug, **fields))


def cmd_project_archive(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.archive_project(args.slug)
    print(f"Project '{args.slug}' archived, with its own memory context and document category. Nothing was deleted.")


def cmd_project_unarchive(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.unarchive_project(args.slug)
    print(f"Project '{args.slug}' restored.")


def cmd_project_delete(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        result = client.delete_project(args.slug, force=args.force)
    deleted = [f"{result['tasks_deleted']} tasks"]
    for key, label in (("memories_deleted", "memories"), ("documents_deleted", "documents")):
        if result.get(key):
            deleted.append(f"{result[key]} {label}")
    print(f"Project '{args.slug}' deleted ({', '.join(deleted)}).")


def cmd_project_delete_preview(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        preview = client.get_deletion_preview(args.slug)
    print(f"Deleting project '{args.slug}' would permanently delete:")
    for key, label in (("tasks", "tasks"), ("memories", "memories"), ("documents", "documents")):
        print(f"  {preview[key]} {label} ({preview[key + '_by_others']} created by other people)")
    for key in ("memory_context", "docs_category"):
        if preview[key]:
            print(f"  {key}: {preview[key]}")


def cmd_board(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        board = client.get_board(args.slug, stage=args.stage, limit=args.limit)
    _print_summary(board["project"])
    for column in board["columns"]:
        print(f"\n{column['status']} ({column['total']})")
        for task in column["tasks"]:
            print(f"  {_task_line(task)}")


# --------------------------------------------------------------------------- stages


def cmd_stage_add(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        _print_project(client.add_stage(args.slug, args.name, **_given(args, "start_date", "target_date", "position")))


def cmd_stage_update(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        fields = _given(args, "name", "start_date", "target_date", "position")
        _print_project(client.update_stage(args.slug, args.stage_id, **fields))


def cmd_stage_delete(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        result = client.delete_stage(args.slug, args.stage_id, force=args.force)
    print(f"Stage deleted ({result['tasks_deleted']} tasks).")


# --------------------------------------------------------------------------- tasks


def cmd_task_list(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_tasks(
            project=args.project, stage=args.stage, status=args.status, due=args.due, limit=args.limit, offset=args.offset
        )
    for task in page["items"]:
        print(f"{task['project']['slug']}: {_task_line(task)}")
    print(f"({len(page['items'])} of {page['total']} tasks)")


def cmd_task_show(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        _print_task(client.get_task(args.task_id))


def cmd_task_add(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    fields = _given(args, "description", "stage", "status", "blocked_reason", "start_date", "due_date", "start_time", "due_time", "timezone")
    with _errors():
        _print_task(client.create_task(args.slug, args.title, **fields))


def cmd_task_update(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    fields = _given(args, "title", "description", "stage", "status", "blocked_reason", "start_date", "due_date", "start_time", "due_time", "timezone")
    with _errors():
        _print_task(client.update_task(args.task_id, **fields))


def cmd_task_move(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        task = client.move_task(
            args.task_id, status=args.status, before_id=args.before, blocked_reason=args.blocked_reason
        )
    _print_task(task)


def cmd_task_delete(args: argparse.Namespace, *, client: PlannerClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.delete_task(args.task_id)
    print("Task deleted.")


# --------------------------------------------------------------------------- parser


def add_subparser(sub: argparse._SubParsersAction) -> None:
    planner = sub.add_parser("planner", help="cerebro-planner subcommands").add_subparsers(
        dest="planner_command", required=True
    )

    def command(group: argparse._SubParsersAction, name: str, func: Any, text: str) -> argparse.ArgumentParser:
        parser = group.add_parser(name, help=text)
        parser.set_defaults(func=func)
        return parser

    def project_fields(parser: argparse.ArgumentParser, clear: bool) -> None:
        note = f" ({CLEARABLE})" if clear else ""
        parser.add_argument("--description", default=None, help=f"what the project is{note}")
        parser.add_argument("--target-date", default=None, help=f"YYYY-MM-DD{note}")
        omitted = "" if clear else "; omitted: the project gets its own"
        parser.add_argument("--memory-context", default=None, help=f"slug of an existing memory context to link{omitted}{note}")
        parser.add_argument("--docs-category", default=None, help=f"slug of an existing document category to link{omitted}{note}")

    projects = planner.add_parser("project", help="Manage projects").add_subparsers(
        dest="project_command", required=True
    )
    p = command(projects, "list", cmd_project_list, "List projects and where each stands")
    p.add_argument("--include-archived", action="store_true", help="also list archived projects")
    p.add_argument("--status", choices=PROJECT_STATUSES, default=None, help="only projects with this status")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--offset", type=int, default=0)
    command(projects, "show", cmd_project_show, "Show a project and its stages").add_argument("slug")
    p = command(projects, "create", cmd_project_create, "Create a project")
    p.add_argument("slug")
    p.add_argument("--name", default=None, help="human-readable name (default: the slug)")
    project_fields(p, clear=False)
    p.add_argument("--stage", action="append", help="a stage; repeat it, in order")
    p = command(projects, "update", cmd_project_update, "Edit a project (the slug is fixed)")
    p.add_argument("slug")
    p.add_argument("--name", default=None)
    p.add_argument("--status", choices=PROJECT_STATUSES, default=None, help="where it stands; it hides and locks nothing")
    project_fields(p, clear=True)
    command(projects, "archive", cmd_project_archive, "Archive a project and its own context and category (nothing is deleted)").add_argument("slug")
    command(projects, "unarchive", cmd_project_unarchive, "Restore an archived project").add_argument("slug")
    p = command(projects, "delete", cmd_project_delete, "Delete a project, with its own context and category")
    p.add_argument("slug")
    p.add_argument("--force", action="store_true", help="also delete its tasks, memories and documents")
    command(projects, "delete-preview", cmd_project_delete_preview, "Show what deleting a project would delete").add_argument("slug")

    p = command(planner, "board", cmd_board, "Show the kanban board of a project")
    p.add_argument("slug")
    p.add_argument("--stage", default=None, help="only this stage (id or name)")
    p.add_argument("--limit", type=int, default=100, help="most tasks per column")

    stages = planner.add_parser("stage", help="Manage the stages of a project").add_subparsers(
        dest="stage_command", required=True
    )

    def stage_fields(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--start-date", default=None, help="YYYY-MM-DD")
        parser.add_argument("--target-date", default=None, help="YYYY-MM-DD")
        parser.add_argument("--position", type=int, default=None, help="place among the stages, from 0")

    p = command(stages, "add", cmd_stage_add, "Add a stage")
    p.add_argument("slug")
    p.add_argument("name")
    stage_fields(p)
    p = command(stages, "update", cmd_stage_update, "Rename, date or reorder a stage")
    p.add_argument("slug")
    p.add_argument("stage_id")
    p.add_argument("--name", default=None)
    stage_fields(p)
    p = command(stages, "delete", cmd_stage_delete, "Delete a stage")
    p.add_argument("slug")
    p.add_argument("stage_id")
    p.add_argument("--force", action="store_true", help="also delete its tasks")

    tasks = planner.add_parser("task", help="Manage tasks").add_subparsers(dest="task_command", required=True)

    def task_fields(parser: argparse.ArgumentParser, clear: bool) -> None:
        note = f" ({CLEARABLE})" if clear else ""
        parser.add_argument("--description", default=None, help=f"details{note}")
        parser.add_argument("--stage", default=None, help="id or name of the stage")
        parser.add_argument("--status", choices=STATUSES, default=None)
        parser.add_argument("--blocked-reason", default=None, help="why it is blocked")
        parser.add_argument("--start-date", default=None, help=f"YYYY-MM-DD{note}")
        parser.add_argument("--due-date", default=None, help=f"YYYY-MM-DD{note}")
        parser.add_argument("--start-time", default=None, help=f"HH:MM; all day without it{note}")
        parser.add_argument("--due-time", default=None, help=f"HH:MM; all day without it{note}")
        parser.add_argument("--timezone", default=None, help="IANA zone of the times, e.g. Europe/Madrid; required with a time")

    p = command(tasks, "list", cmd_task_list, "List tasks across projects")
    p.add_argument("--project", default=None, help="project slug")
    p.add_argument("--stage", default=None, help="id or name of a stage; needs --project")
    p.add_argument("--status", choices=STATUSES, action="append", help="repeat it for several")
    p.add_argument("--due", choices=["overdue", "this_week", "none"], default=None)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--offset", type=int, default=0)
    command(tasks, "show", cmd_task_show, "Show a task").add_argument("task_id")
    p = command(tasks, "add", cmd_task_add, "Add a task to a project")
    p.add_argument("slug")
    p.add_argument("title")
    task_fields(p, clear=False)
    p = command(tasks, "update", cmd_task_update, "Edit a task")
    p.add_argument("task_id")
    p.add_argument("--title", default=None)
    task_fields(p, clear=True)
    p = command(tasks, "move", cmd_task_move, "Move a task on the board")
    p.add_argument("task_id")
    p.add_argument("--status", choices=STATUSES, default=None, help="column (default: the current one)")
    p.add_argument("--before", default=None, metavar="TASK_ID", help="place it above this task (default: at the end)")
    p.add_argument("--blocked-reason", default=None, help="why it is blocked")
    command(tasks, "delete", cmd_task_delete, "Delete a task").add_argument("task_id")
