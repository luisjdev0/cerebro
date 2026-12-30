# Memory commands

`cerebro memory`, for contexts and maintenance of memories.

## Contexts

```bash
cerebro memory context list
cerebro memory context create <slug> <name> <kind> [--description TEXT]
cerebro memory context update <slug> [--name TEXT] [--kind KIND] [--description TEXT]
cerebro memory context delete <slug> [--force]
```

Deleting needs an administrator, and `--force` if the context holds memories.

## Memories

```bash
cerebro memory stats
cerebro memory update <memory_id> [--content TEXT] [--title TEXT] [--type TYPE]
                      [--importance N] [--confidence N] [--occurred-at DATE]
```

Types are `semantic`, `episodic`, `procedural` and `decision`. To search and add memories, use the portal or an assistant.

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

> `cerebro memory token` is left from an older version and does not work. Use [`cerebro token`](/docs/cli/access#tokens).
