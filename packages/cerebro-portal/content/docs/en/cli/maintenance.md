# Size, backup and restore

Commands about the whole instance.

## Size

```bash
cerebro size
cerebro size --module docs --top 20
cerebro size --module memory --scope my-project
```

Tells how many characters the content takes. `--scope` is a context or category and needs `--module`. `--top` is how many of the largest items to list, from 1 to 50.

## Backup

```bash
cerebro backup [--output FOLDER]
```

Downloads a full SQL copy of the database from your instance, as an administrator. It goes to `~/cerebro-backups/` unless you say otherwise, readable only by you.

## Restore

```bash
cerebro restore <file.sql> [--yes]
```

Runs the file against the database of a Docker Compose installation. It must be run on the server, from a copy of the repository installed from the source; the downloaded binary cannot do it.

> Restore into an empty database. See [backups](/docs/server/backups#restore) first.
