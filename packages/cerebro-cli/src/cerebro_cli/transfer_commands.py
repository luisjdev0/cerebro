"""Category export and import, the same for `cerebro docs` and `cerebro flow`: the API does the
work, this reads and writes the `.zip` and prints the result."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from cerebro_clients import CerebroAPIError, CerebroConnectionError

_MARKS = {"create": "+", "replace": "~", "skip": "=", "reject": "x"}


def _printable(value: Any) -> str:
    """Text from an imported file, without what could drive the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(value))


def _fail(service: str, exc: Exception) -> None:
    if isinstance(exc, CerebroConnectionError):
        print(f"Could not connect to {service}: {exc}", file=sys.stderr)
    elif isinstance(exc, CerebroAPIError):
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
    else:
        print(f"Error: {exc}", file=sys.stderr)
    sys.exit(1)


def export_category(args: argparse.Namespace, client: Any, service: str) -> None:
    dest = Path(args.output or f"{args.slug}.zip")
    if dest.exists() and not args.force:
        print(f"Error: '{dest}' already exists (use --force to overwrite it)", file=sys.stderr)
        sys.exit(1)
    try:
        client.export_category(args.slug, dest)
    except (CerebroConnectionError, CerebroAPIError, OSError) as exc:
        _fail(service, exc)
    print(f"Category '{args.slug}' exported to {dest}.")


def import_category(args: argparse.Namespace, client: Any, service: str, **extra: Any) -> None:
    try:
        data = Path(args.file).read_bytes()
        result = client.import_category(
            data, slug=args.slug, name=args.name, existing=args.existing, dry_run=args.dry_run, **extra
        )
    except (CerebroConnectionError, CerebroAPIError, OSError) as exc:
        _fail(service, exc)
    category = result["category"]
    if category.get("problem"):
        print(f"Nothing can be imported: {_printable(category['problem'])}", file=sys.stderr)
        sys.exit(1)
    state = "existing" if category["exists"] else "new"
    prefix = "[dry run] " if result["dry_run"] else ""
    print(f"{prefix}Category '{_printable(category['slug'])}' ({state}):")
    for item in result["items"]:
        identifier = item.get("code") or item["identifier"]
        if identifier != item["identifier"]:
            identifier = f"{item['identifier']} -> {identifier}"
        reason = f"  ({_printable(item['reason'])})" if item.get("reason") else ""
        print(
            f"  {_MARKS[item['action']]} {item['action']:<8} {_printable(identifier)}  "
            f"\"{_printable(item['title'])}\"{reason}"
        )
    print(
        f"{prefix}Create: {result['create']}  Replace: {result['replace']}  "
        f"Skip: {result['skip']}  Rejected: {result['reject']}"
    )
