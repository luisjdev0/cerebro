"""`cerebro size`: how big the stored content is, per module, as tables. One call per module
(`GET /size`), so a module the token cannot access is reported and the others still print."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from cerebro_clients import (
    CerebroAPIError,
    CerebroConnectionError,
    DocsClient,
    FlowsClient,
    MemoryClient,
    PlannerClient,
)
from rich.console import Console
from rich.markup import escape
from rich.table import Table

MODULES = ("memory", "docs", "flows", "planner")


def _table(title: str, columns: list[tuple[str, str]], rows: list[dict[str, Any]], totals: dict[str, Any] | None = None) -> Table:
    """`columns` are (header, field) pairs; integer fields are right-aligned."""
    table = Table(title=title, title_justify="left")
    for header, field in columns:
        numeric = bool(rows) and isinstance(rows[0].get(field), int)
        table.add_column(header, justify="right" if numeric else "left", overflow="fold")

    def cell(value: Any) -> str:
        return f"{value:,}" if isinstance(value, int) else escape(str(value))

    for row in rows:
        table.add_row(*(cell(row[field]) for _, field in columns))
    if totals is not None and len(rows) > 1:
        table.add_section()
        table.add_row("total", *(cell(totals[field]) for _, field in columns[1:]))
    return table


def _print_memory(console: Console, data: dict[str, Any]) -> None:
    columns = [
        ("context", "context"),
        ("memories", "active_memories"),
        ("chars", "active_chars"),
        ("inactive chars", "inactive_chars"),
    ]
    console.print(_table("memory", columns, data["contexts"], data["totals"]))


def _print_docs(console: Console, data: dict[str, Any]) -> None:
    columns = [
        ("category", "category"),
        ("documents", "documents"),
        ("chars", "chars"),
        ("archived", "archived_documents"),
        ("archived chars", "archived_chars"),
        ("history chars", "history_chars"),
    ]
    console.print(_table("docs", columns, data["categories"], data["totals"]))
    if data["top"]:
        columns = [("category", "category"), ("slug", "slug"), ("title", "title"), ("chars", "size_chars")]
        console.print(_table("largest documents", columns, data["top"]))


def _print_flows(console: Console, data: dict[str, Any]) -> None:
    columns = [("category", "category"), ("flows", "flows"), ("chars", "chars"), ("history chars", "history_chars")]
    console.print(_table("flows", columns, data["categories"], data["totals"]))
    if data["top"]:
        columns = [("code", "code"), ("name", "name"), ("chars", "size_chars")]
        console.print(_table("largest flows", columns, data["top"]))


def _print_planner(console: Console, data: dict[str, Any]) -> None:
    columns = [("project", "project"), ("tasks", "tasks"), ("chars", "chars")]
    console.print(_table("planner", columns, data["projects"], data["totals"]))
    if data["top"]:
        columns = [("project", "project"), ("id", "id"), ("title", "title"), ("chars", "size_chars")]
        console.print(_table("largest tasks", columns, data["top"]))


def cmd_size(args: argparse.Namespace, *, clients: dict[str, Any] | None = None) -> None:
    if args.scope is not None and args.module is None:
        print("Error: --scope requires --module.", file=sys.stderr)
        sys.exit(2)

    factories = {"memory": MemoryClient, "docs": DocsClient, "flows": FlowsClient, "planner": PlannerClient}
    printers = {"memory": _print_memory, "docs": _print_docs, "flows": _print_flows, "planner": _print_planner}
    console = Console()
    shown = 0
    for name in [args.module] if args.module else MODULES:
        client = clients[name] if clients else factories[name]()
        try:
            if name == "memory":
                data = client.size(context=args.scope)
            elif name == "planner":
                data = client.size(project=args.scope, top=args.top)
            else:
                data = client.size(category=args.scope, top=args.top)
        except CerebroConnectionError as exc:
            print(f"Could not connect to cerebro-{name}: {exc}", file=sys.stderr)
            continue
        except CerebroAPIError as exc:
            if exc.status_code == 403:
                print(f"{name}: no access ({exc.detail})", file=sys.stderr)
                if not args.module:
                    shown += 1  # an expected answer, not a failure of the command
            else:
                print(f"cerebro-{name} returned {exc.status_code}: {exc.detail}", file=sys.stderr)
            continue
        printers[name](console, data)
        shown += 1
    if not shown:
        sys.exit(1)
