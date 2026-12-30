# Document commands

`cerebro docs`.

## Categories

```bash
cerebro docs category list [--include-archived]
cerebro docs category create <slug> [--name TEXT] [--description TEXT] [--hidden] [--locked]
cerebro docs category rename <slug> <new_slug> [--name TEXT] [--description TEXT] [--hidden | --visible]
cerebro docs category archive <slug>
cerebro docs category unarchive <slug>
cerebro docs category delete <slug> [--force]
```

## Read

```bash
cerebro docs list [--category SLUG] [--archived] [--limit N] [--offset N]
cerebro docs search <query> [--category SLUG] [--limit N] [--offset N]
cerebro docs get <category> <slug>
cerebro docs history <document_id>
cerebro docs stats
```

`get` prints the content, so you can redirect it to a file.

## Write

```bash
cerebro docs save <category> <title> [--content-file FILE] [--slug SLUG]
cerebro docs update <document_id> <title> <category> [--content-file FILE] [--slug SLUG]
cerebro docs archive <document_id>
cerebro docs unarchive <document_id>
cerebro docs delete <document_id> [--yes]
```

Without `--content-file` the content is read from standard input. `delete` cannot be undone and asks first unless you add `--yes`.

## Edit one section

```bash
cerebro docs patch-section <document_id> <heading> replace --body-file notes.md
```

The operation is `replace`, `append`, `insert_after`, `insert_before` or `delete`. The text comes from `--body` or `--body-file`. `--create-if-missing` adds the heading if it does not exist, at the level of `--new-heading-level` (2).

## Import a folder

```bash
cerebro docs import-markdown <file or folder> --category <slug> --dry-run
```

One document per file, with the text unchanged. The title is the first `# heading` or the file name, and the identifier comes from the file name. Existing documents are skipped unless you add `--update`.
