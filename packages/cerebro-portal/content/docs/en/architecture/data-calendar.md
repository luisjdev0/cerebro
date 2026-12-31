# Calendar schema {#data-calendar}

Owned by `cerebro-calendar`. Migrations: `packages/cerebro-calendar/db/migrations/` (`001`), applied by `cerebro_calendar.db.apply_migrations`.

## Diagram {#diagram}

```mermaid
erDiagram
  calendars ||--o{ events : "holds"
  calendars {
    uuid id PK
    text name
    text color
    text kind
    boolean is_default
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
    text source_url_enc
    text source_host
    integer refresh_minutes
    timestamptz last_sync_at
    timestamptz last_attempt_at
    text sync_error
    timestamptz next_sync_at
    timestamptz syncing_until
    text etag
    text last_modified
  }
  events {
    uuid id PK
    uuid calendar_id FK
    text uid
    text recurrence_id
    text title
    text description
    text location
    boolean all_day
    timestamptz start_at
    timestamptz end_at
    date start_date
    date end_date
    text timezone
    text rrule
    text_array exdates
    integer_array reminder_minutes
    text color
    boolean cancelled
    timestamptz span_start
    timestamptz span_end
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
  }
  feeds {
    uuid user_id PK
    text token_hash UK
    text token_enc
    text_array sources
    boolean include_others
    timestamptz created_at
    timestamptz rotated_at
  }
```

Every schema also has `schema_migrations` (below). The diagram leaves it out.

## Dates of other modules {#published-dates}

Calendar does not read other modules' tables: it calls `cerebro_planner.calendar_dates` and `cerebro_hooks.calendar_schedules`, SQL functions each module publishes in its migrations, which apply that module's own access rules to the viewer. When they are absent, the calendar works without those dates.

## Tables {#tables}

### `cerebro_calendar.calendars` {#calendars}

A calendar of one person: local, or an imported subscription.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `name` | `text` | no | none | Display name. |
| `color` | `text` | no | none | `#rrggbb`. |
| `kind` | `text` | no | `'local'` | `local` or `ics` (an imported subscription). |
| `is_default` | `boolean` | no | `false` | The built-in "My events" of a person. |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `created_by_user_id` | `uuid` | yes | none | The person it belongs to (no FK). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last edit. |
| `source_url_enc` | `text` | yes | none | Imported: the address, encrypted. |
| `source_host` | `text` | yes | none | Imported: its host, to show. |
| `refresh_minutes` | `integer` | no | `60` | Imported: how often it is read, 15 to 1440. |
| `last_sync_at` | `timestamptz` | yes | none | Last successful read. |
| `last_attempt_at` | `timestamptz` | yes | none | Last read tried. |
| `sync_error` | `text` | yes | none | Why the last read failed, or what it left out. |
| `next_sync_at` | `timestamptz` | yes | none | When it is due. |
| `syncing_until` | `timestamptz` | yes | none | Set while a read is under way. |
| `etag` | `text` | yes | none | Sent back to the source to skip unchanged files. |
| `last_modified` | `text` | yes | none | The same, by date. |

**Constraints and indexes.** `CHECK` on `color`, `kind`, `refresh_minutes`; only an imported calendar has an address. One default calendar per person (`calendars_default_idx`).

### `cerebro_calendar.events` {#events}

One event or series, local or imported.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `calendar_id` | `uuid` | no | none | Its calendar; decides who reads and changes it. |
| `uid` | `text` | no | none | iCalendar UID. |
| `recurrence_id` | `text` | no | `''` | Which instance of a series this row replaces; empty otherwise. |
| `title` | `text` | no | none | Title. |
| `description` | `text` | yes | none | Details. |
| `location` | `text` | yes | none | Place. |
| `all_day` | `boolean` | no | none | Whole days, or a time. |
| `start_at` | `timestamptz` | yes | none | Timed: start. |
| `end_at` | `timestamptz` | yes | none | Timed: end. |
| `start_date` | `date` | yes | none | All-day: first day. |
| `end_date` | `date` | yes | none | All-day: last day, included. |
| `timezone` | `text` | no | `'UTC'` | IANA zone it was written in. |
| `rrule` | `text` | yes | none | Recurrence rule. |
| `exdates` | `text[]` | no | `'{}'` | Instances left out. |
| `reminder_minutes` | `integer[]` | no | `'{}'` | Reminders, minutes before. |
| `color` | `text` | yes | none | Own colour; the calendar's when NULL. |
| `cancelled` | `boolean` | no | `false` | Imported: cancelled at the source. |
| `span_start` | `timestamptz` | no | none | Lower bound to find the rows of a range. |
| `span_end` | `timestamptz` | yes | none | Upper bound; NULL for a series. |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `created_by_user_id` | `uuid` | yes | none | Who added it (no FK). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |

**Constraints and indexes.** `UNIQUE (calendar_id, uid, recurrence_id)`. Either instants or dates, according to `all_day`. Deleted with its calendar.

### `cerebro_calendar.feeds` {#feeds}

The subscription link of a person.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `user_id` | `uuid` | no | none | Owner of the link; one per person. |
| `token_hash` | `text` | no | none | SHA-256 of the secret, to find it. |
| `token_enc` | `text` | no | none | The secret, encrypted, so its owner can read the link again. |
| `sources` | `text[]` | no | none | What it includes. |
| `include_others` | `boolean` | no | `false` | Also what belongs to others and the owner may read. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `rotated_at` | `timestamptz` | yes | none | Last time the link was replaced. |

**Constraints and indexes.** `UNIQUE (token_hash)`.

### `cerebro_calendar.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
