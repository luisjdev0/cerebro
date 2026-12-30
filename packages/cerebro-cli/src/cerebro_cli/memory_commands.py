"""`cerebro memory <subcommand>` subcommands -- a 1:1 port of the original
`cerebro_memory.cli`, replacing the direct httpx calls with `MemoryClient`
(`cerebro_clients`). The only logic of its own left here (outside the client) is the
Markdown importer's orchestration (`_collect_memories`/`_ensure_context`/
`_is_duplicate`), same as in the original: the pure parsing still lives in
`cerebro_memory.markdown_importer`, it isn't duplicated.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from cerebro_clients import CerebroAPIError, CerebroConnectionError, MemoryClient
from cerebro_memory.markdown_importer import ParsedMemory, iter_markdown_files, parse_markdown_file

# The RRF score of a hit that wins rank #1 in both vector search and full
# text search is ~2/(60+1) ~= 0.033 (see cerebro_memory.retrieval.reciprocal_rank_fusion,
# k=60 default). A near-exact duplicate of the same content should land there;
# we set the threshold a bit below that to tolerate minor variation without opening the
# door to false positives (the identical-title requirement, enforced separately, is the
# main safeguard).
DEDUP_SCORE_THRESHOLD = 0.02

DISAMBIGUATION_TRAINING_THRESHOLD = 500


def _client() -> MemoryClient:
    return MemoryClient()


def _fail(exc: Exception) -> None:
    if isinstance(exc, CerebroConnectionError):
        print(f"Could not connect to cerebro-memory: {exc}", file=sys.stderr)
    else:
        assert isinstance(exc, CerebroAPIError)
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
    sys.exit(1)


# --------------------------------------------------------------------------- update / contexts


def cmd_update(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    extra: dict[str, Any] = {}
    if getattr(args, "permanent", False):
        extra["permanent"] = True
    if getattr(args, "expires_in_days", None) is not None:
        extra["expires_in_days"] = args.expires_in_days
    if getattr(args, "expires_at", None) is not None:
        extra["expires_at"] = args.expires_at
    try:
        memory = client.update_memory(
            args.memory_id,
            args.content,
            title=args.title,
            type=args.type_,
            importance=args.importance,
            confidence=args.confidence,
            occurred_at=args.occurred_at,
            **extra,
        )
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Memory {memory['id']} updated ({memory['context']}/{memory['type']}, importance {memory['importance']:.2f}).")


def cmd_context_list(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        include_archived = getattr(args, "include_archived", False)
        contexts = client.list_contexts(include_archived=True) if include_archived else client.list_contexts()
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    if not contexts:
        print("(no contexts yet)")
        return
    print(f"{'slug':<30} {'kind':<10} description")
    print("-" * 80)
    for c in contexts:
        mark = "[archived] " if c.get("archived_at") else ""
        if not mark and c.get("expires_at"):
            mark = f"[expires {c['expires_at']}] "
        print(f"{c['slug']:<30} {c['kind']:<10} {mark}{c.get('description') or ''}")


def _expiry_args(args: argparse.Namespace) -> dict[str, Any]:
    """The expiry options of `context create` / `context update` that were given."""
    values = {name: getattr(args, name, None) for name in ("expires_at", "expires_in_days")}
    extra: dict[str, Any] = {k: v for k, v in values.items() if v is not None}
    if getattr(args, "permanent", False):
        extra["permanent"] = True
    return extra


def cmd_context_create(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        context = client.create_context(
            args.slug, args.name, args.kind, description=args.description, **_expiry_args(args)
        )
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Context '{context['slug']}' created.")


def cmd_context_update(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        context = client.update_context(
            args.slug, name=args.name, kind=args.kind, description=args.description, **_expiry_args(args)
        )
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Context '{context['slug']}' updated.")


def cmd_context_archive(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        context = client.archive_context(args.slug)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Context '{context['slug']}' archived.")


def cmd_context_unarchive(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        context = client.unarchive_context(args.slug)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Context '{context['slug']}' restored.")


def cmd_context_delete(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        result = client.delete_context(args.slug, force=args.force)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    print(f"Context '{args.slug}' deleted (memories deleted: {result.get('memories_deleted', 0)}).")


# --------------------------------------------------------------------------- compact


def cmd_compact(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    """Without --plan or --undo prints a batch as JSON; with --plan previews it, and --apply writes."""
    client = client or _client()
    summaries = None
    if args.plan:
        try:
            summaries = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"Error: could not read the plan '{args.plan}': {exc}", file=sys.stderr)
            sys.exit(1)
        if isinstance(summaries, dict):
            summaries = summaries.get("summaries")
    try:
        if args.undo:
            done = client.undo_compaction(args.slug, args.undo)
            print(f"Compaction undone: {done['restored']} memories restored, {done['archived']} summaries archived.")
            return
        if args.plan is None:
            print(json.dumps(client.compaction_batch(args.slug, after=args.after), indent=2, ensure_ascii=False))
            return
        result = client.compact(args.slug, summaries, dry_run=not args.apply)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        _fail(exc)
        return
    for summary in result["summaries"]:
        print(f"{summary['title']}")
        for replaced in summary["replaces"]:
            print(f"    - {replaced['id']}  {replaced['title']}")
    totals = (
        f"{result['replaced']} memories into {result['created']} "
        f"({result['chars_before']} -> {result['chars_after']} characters)"
    )
    if result["dry_run"]:
        print(f"Preview: {totals}. Nothing was written; repeat with --apply.")
    else:
        print(f"Compacted {totals}. Undo with --undo {result['compaction_id']}")


# --------------------------------------------------------------------------- stats


def cmd_stats(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        data = client.get_stats()
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-memory: {exc}", file=sys.stderr)
        sys.exit(1)
    except CerebroAPIError as exc:
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
        sys.exit(1)

    print("Memories by context")
    print("-" * 60)
    rows = data.get("memories_by_context", [])
    if not rows:
        print("  (no memories yet)")
    for row in rows:
        print(f"  {row['context']:<30} {row['status']:<12} {row['count']}")

    print()
    print("Disambiguations (Context Engine, Phase 2/4)")
    print("-" * 60)
    d = data.get("disambiguations", {})
    print(f"  total: {d.get('total', 0)}")
    print(f"    auto (deterministic scoring): {d.get('auto', 0)}")
    print(f"    local_model (Phase 4):        {d.get('local_model', 0)}")
    print(f"    agent (agent/MCP chose):      {d.get('agent', 0)}")
    print(f"    user:                         {d.get('user', 0)}")
    print(f"    unresolved:                   {d.get('unresolved', 0)}")

    print()
    print("Learned preferences (top 20 by weight)")
    print("-" * 60)
    prefs = data.get("preferences_learned", [])[:20]
    if not prefs:
        print("  (none yet)")
    for p in prefs:
        print(f"  {p['context']:<25} {p['term']:<20} weight={p['weight']:.2f}")


# --------------------------------------------------------------------------- export-disambiguations


def cmd_export_disambiguations(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    client = client or _client()
    try:
        rows = client.export_disambiguations(resolved_only=args.resolved_only)
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-memory: {exc}", file=sys.stderr)
        sys.exit(1)
    except CerebroAPIError as exc:
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output) if args.output else Path("disambiguations_export.jsonl")
    with open(out_path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    n = len(rows)
    print(f"Exported {n} disambiguations to {out_path}")
    print(
        f"({n}/{DISAMBIGUATION_TRAINING_THRESHOLD}) the plan suggests ~"
        f"{DISAMBIGUATION_TRAINING_THRESHOLD} recorded resolutions before considering "
        "fine-tuning a local classifier (Phase 4, plan_v2.md SS8)."
    )


# --------------------------------------------------------------------------- import-markdown


def _collect_memories(files: list[Path]) -> list[tuple[Path, ParsedMemory]]:
    collected: list[tuple[Path, ParsedMemory]] = []
    for f in files:
        try:
            memories = parse_markdown_file(f)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"  ! error reading {f}: {exc}", file=sys.stderr)
            continue
        for mem in memories:
            collected.append((f, mem))
    return collected


def _ensure_context(client: MemoryClient, args: argparse.Namespace) -> None:
    existing = {c["slug"] for c in client.list_contexts()}
    if args.context in existing:
        return
    # The list leaves out other people's contexts, which can still be written to by their slug.
    try:
        client.search_memories("import", context=args.context, limit=1)
        return
    except CerebroAPIError:
        pass

    if not args.create_context:
        print(
            f"Error: context '{args.context}' does not exist. Use --create-context "
            "to create it (optionally with --context-description).",
            file=sys.stderr,
        )
        sys.exit(1)

    description = args.context_description or f"Memories imported from Markdown files ({args.path})"
    try:
        client.create_context(args.context, args.context, "domain", description=description)
        print(f"Context '{args.context}' created.")
    except CerebroAPIError as exc:
        if exc.status_code != 409:
            print(f"Error creating context '{args.context}': {exc.detail}", file=sys.stderr)
            sys.exit(1)


def _is_duplicate(client: MemoryClient, mem: ParsedMemory, context: str) -> bool:
    try:
        data = client.search_memories(mem.content[:500], context=context, limit=1)
    except (CerebroConnectionError, CerebroAPIError):
        return False  # don't block the import over a one-off search failure

    results = data.get("results", [])
    if not results:
        return False
    top = results[0]
    return bool(top.get("score", 0.0) >= DEDUP_SCORE_THRESHOLD and top.get("title") == mem.title)


def cmd_import_markdown(args: argparse.Namespace, *, client: MemoryClient | None = None) -> None:
    root = Path(args.path)
    if not root.exists():
        print(f"Error: path '{root}' does not exist", file=sys.stderr)
        sys.exit(1)

    files = iter_markdown_files(root)
    if not files:
        print(f"No .md files found in '{root}'")
        return

    memories = _collect_memories(files)
    if not memories:
        print(f"Read {len(files)} file(s) but no importable memory was detected.")
        return

    if args.dry_run:
        print(f"[dry-run] {len(memories)} memory(ies) detected in {len(files)} file(s):")
        for f, mem in memories:
            mem_type = args.type_ or mem.type
            print(f"  - [{mem_type}] \"{mem.title}\" ({len(mem.content)} chars) <- {f}")
        return

    client = client or _client()
    try:
        _ensure_context(client, args)
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-memory: {exc}", file=sys.stderr)
        sys.exit(1)

    imported = duplicated = rejected = 0

    for f, mem in memories:
        mem_type = args.type_ or mem.type

        if _is_duplicate(client, mem, args.context):
            duplicated += 1
            print(f"  = duplicada: \"{mem.title}\"")
            continue

        try:
            client.create_memory(
                mem.content, args.context, mem_type, title=mem.title, importance=mem.importance
            )
        except CerebroConnectionError as exc:
            rejected += 1
            print(f"  x connection error: \"{mem.title}\" -> {exc}")
            continue
        except CerebroAPIError as exc:
            rejected += 1
            print(f"  x rejected ({exc.status_code}): \"{mem.title}\" -> {exc.detail}")
            continue

        imported += 1
        print(f"  + importada: \"{mem.title}\"")

    print()
    print(f"Summary: {imported} imported, {duplicated} duplicates (skipped), {rejected} rejected.")
