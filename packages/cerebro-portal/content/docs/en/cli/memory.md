# Memory commands

`cerebro memory`, for contexts and maintenance of memories.

## Contexts

```bash
cerebro memory context list [--include-archived]
cerebro memory context create <slug> <name> <kind> [--description TEXT]
                              [--expires-in-days N | --expires-at DATETIME]
cerebro memory context update <slug> [--name TEXT] [--kind KIND] [--description TEXT]
                              [--expires-in-days N | --expires-at DATETIME | --permanent]
cerebro memory context archive <slug>
cerebro memory context unarchive <slug>
cerebro memory context delete <slug> [--force]
```

`--expires-at` takes an ISO 8601 moment in the future with its time zone, such as `2027-01-06T18:00:00-06:00`; see [temporary contexts](/docs/concepts/contexts#temporary-contexts).

Deleting needs an administrator, and `--force` if the context holds memories.

## Memories

```bash
cerebro memory stats
cerebro memory update <memory_id> [--content TEXT] [--title TEXT] [--type TYPE]
                      [--importance N] [--confidence N] [--occurred-at DATE]
                      [--expires-in-days N | --expires-at DATETIME | --permanent]
```

Types are `semantic`, `episodic`, `procedural` and `decision`. To search and add memories, use the portal or an assistant.

## Compact

```bash
cerebro memory compact <slug>
cerebro memory compact <slug> --plan plan.json [--apply]
cerebro memory compact <slug> --undo <compaction_id>
```

Without options it prints a batch of memories as JSON. `--plan` takes a list of `{content, type, replaces}` and only previews it; `--apply` writes it. An assistant does the same with [`memory_compact`](/docs/agents/memory-tools#write).

## Import Markdown

```bash
cerebro memory import-markdown <file or folder> --context <slug> --dry-run
```

Turns `.md` files into memories, skipping duplicates. `--dry-run` shows what would be imported, `--type` forces the type, and `--create-context` creates the context, with `--context-description`. Code blocks of more than 30 lines are shortened: keep complete text as [documents](/docs/cli/documents#import-a-folder).

## Export disambiguations

```bash
cerebro memory export-disambiguations [--output FILE] [--resolved-only]
```

Writes the record of [ambiguous searches](/docs/concepts/contexts#searching-without-naming-a-context) as JSON lines. It needs the root token.
