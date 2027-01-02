# Backups and restore

One PostgreSQL database holds all the content, so one dump covers memory, documents, flows, the planner, hooks and their scripts, and access. Redis only keeps the current position of runs in progress.

> The secret headers of hooks are stored encrypted with `HOOKS_SECRET_KEY`, which is in `.env` and not in the dump. Keep a copy of it too.
>
> The same goes for `CALENDAR_SECRET_KEY`, which encrypts the addresses of imported calendars, the subscription links and the credentials of connected calendars.

> A dump contains everything, including password and token hashes. Store it encrypted or in a private place, and keep a copy away from the server.

## Download a copy

From any machine, as an administrator:

```bash
cerebro backup
```

Or use **Administration › Backup** in the portal.

## Schedule one on the server

A daily dump at 03:15 that keeps 14 days, added with `crontab -e`:

```
15 3 * * * cd ~/cerebro && mkdir -p backups && docker compose exec -T postgres pg_dump -U knowledgeos knowledgeos | gzip > backups/cerebro-$(date +\%Y\%m\%d).sql.gz && find backups -name '*.sql.gz' -mtime +14 -delete
```

The database and its user are called `knowledgeos`.

## Restore

A dump restores into an **empty** database. Over a database that already has the data, the statements fail one by one and it does not end up like the copy.

Try your backups from time to time in a separate database:

```bash
docker compose exec -T postgres createdb -U knowledgeos cerebro_restore_test
gunzip -c backups/cerebro-YYYYMMDD.sql.gz | docker compose exec -T postgres psql -U knowledgeos -d cerebro_restore_test
```

To recover an instance, stop the services that use the database, create it again empty and load the dump:

```bash
docker compose --profile full stop
docker compose up -d postgres
docker compose exec -T postgres dropdb -U knowledgeos knowledgeos
docker compose exec -T postgres createdb -U knowledgeos knowledgeos
docker compose exec -T postgres psql -U knowledgeos -d knowledgeos -v ON_ERROR_STOP=1 < cerebro-backup.sql
docker compose --profile full up -d
```

> `dropdb` destroys the current data. Make a copy of it first.

`cerebro restore` runs only the loading step, in one transaction: if any statement fails it stops, says so and changes nothing.
