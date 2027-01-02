# Calendar schema {#data-calendar}

Owned by `cerebro-calendar`. Migrations: `packages/cerebro-calendar/db/migrations/` (`001` to `004`), applied by `cerebro_calendar.db.apply_migrations`.

## Diagram {#diagram}

```mermaid
erDiagram
  connections ||--o{ calendars : "provides"
  calendars ||--o{ deletions : "has pending"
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
    uuid connection_id FK
    text remote_id
    text sync_mode
    boolean remote_writable
    text sync_token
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
    text remote_id
    text remote_etag
    text remote_ref
    jsonb remote_base
    text remote_raw
    text read_only_reason
    boolean dirty
    timestamptz local_changed_at
  }
  feeds {
    uuid user_id PK
    text token_hash UK
    text token_enc
    text_array sources
    timestamptz created_at
    timestamptz rotated_at
  }
  integrations {
    text provider PK
    text client_id
    text tenant
    text credential_type
    text secret_enc
    date secret_expires_on
    text private_key_enc
    text certificate_pem
    date certificate_expires_on
    text next_private_key_enc
    text next_certificate_pem
    date next_certificate_expires_on
    timestamptz updated_at
    text updated_by
  }
  calendars ||--o| dav_collections : "counts revisions in"
  calendars ||--o{ dav_resources : "is seen as"
  dav_collections {
    uuid calendar_id PK,FK
    bigint rev
  }
  dav_resources {
    uuid calendar_id PK,FK
    text name PK
    text uid
    text ics_uid
    bigint rev
    boolean deleted
    text raw
    jsonb base
  }
  connections {
    uuid id PK
    uuid user_id
    text provider
    text account
    text server_host
    text credentials_enc
    text status
    text error
    timestamptz created_at
    timestamptz updated_at
  }
  oauth_states {
    text state_hash PK
    uuid user_id
    text provider
    text verifier_enc
    text redirect_uri
    timestamptz expires_at
  }
  deletions {
    uuid calendar_id PK
    text remote_id PK
    text etag
    timestamptz deleted_at
  }
```

Every schema also has `schema_migrations` (below). The diagram leaves it out.

## Dates of other modules {#published-dates}

Calendar does not read other modules' tables: it calls `cerebro_planner.calendar_dates` and `cerebro_hooks.calendar_schedules`, SQL functions each module publishes in its migrations, which apply that module's own access rules to the viewer. When they are absent, the calendar works without those dates.

## Tables {#tables}

### `cerebro_calendar.calendars` {#calendars}

A calendar of one person: local, an imported subscription, or one of a connected account.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `name` | `text` | no | none | Display name. |
| `color` | `text` | no | none | `#rrggbb`. |
| `kind` | `text` | no | `'local'` | `local`, `ics` (an imported subscription), `google`, `microsoft` or `caldav`. |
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
| `connection_id` | `uuid` | yes | none | Connected: the account it comes from. |
| `remote_id` | `text` | yes | none | Connected: the calendar at the provider. |
| `sync_mode` | `text` | yes | none | Connected: `two_way` or `read_only`. |
| `remote_writable` | `boolean` | no | `false` | Connected: whether the account may write it at the provider. |
| `sync_token` | `text` | yes | none | Connected: where the next read continues from, when the provider offers it. |

**Constraints and indexes.** `CHECK` on `color`, `kind`, `refresh_minutes`, `sync_mode`; only an imported calendar has an address, and a connected one has its account, `remote_id` and `sync_mode`. One row per account and remote calendar (`calendars_remote_idx`). Deleted with its account. One default calendar per person (`calendars_default_idx`).

### `cerebro_calendar.events` {#events}

One event or series: local, imported or connected.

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
| `remote_id` | `text` | yes | none | Its identifier at the provider; NULL while it is not there. |
| `remote_etag` | `text` | yes | none | The version last seen, so that a change made meanwhile is not overwritten. |
| `remote_ref` | `text` | yes | none | Identifier sent when creating it, so that a retry does not duplicate it. |
| `remote_base` | `jsonb` | yes | none | The fields as last seen at the provider. |
| `remote_raw` | `text` | yes | none | The resource as the provider gave it, to keep what cerebro does not model. |
| `read_only_reason` | `text` | yes | none | Why it cannot be changed here: `recurrence`, `exceptions`, `guests`, `not_organizer`, `online_meeting`, `special` or `too_long`. |
| `dirty` | `boolean` | no | `false` | It has a change not sent to the provider yet. |
| `local_changed_at` | `timestamptz` | yes | none | When that change was made; the most recent change wins a conflict. |

**Constraints and indexes.** `UNIQUE (calendar_id, uid, recurrence_id)`. Either instants or dates, according to `all_day`. Deleted with its calendar.

### `cerebro_calendar.feeds` {#feeds}

The subscription link of a person.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `user_id` | `uuid` | no | none | Owner of the link; one per person. |
| `token_hash` | `text` | no | none | SHA-256 of the secret, to find it. |
| `token_enc` | `text` | no | none | The secret, encrypted, so its owner can read the link again. |
| `sources` | `text[]` | no | none | What it includes. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `rotated_at` | `timestamptz` | yes | none | Last time the link was replaced. |

**Constraints and indexes.** `UNIQUE (token_hash)`.

### `cerebro_calendar.integrations` {#integrations}

What an administrator set up for Google or Microsoft.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `provider` | `text` | no | none | `google` or `microsoft`. Primary key. |
| `client_id` | `text` | no | none | Client or application id. |
| `tenant` | `text` | yes | none | Microsoft: which accounts may sign in. |
| `credential_type` | `text` | no | none | `secret` or `certificate`. |
| `secret_enc` | `text` | yes | none | Client secret, encrypted. |
| `secret_expires_on` | `date` | yes | none | When the secret expires, if the administrator said. |
| `private_key_enc` | `text` | yes | none | Private key of the certificate in use, encrypted. |
| `certificate_pem` | `text` | yes | none | Public certificate in use. |
| `certificate_expires_on` | `date` | yes | none | When it expires. |
| `next_private_key_enc` | `text` | yes | none | Private key of the certificate waiting to be activated, encrypted. |
| `next_certificate_pem` | `text` | yes | none | Public certificate waiting to be activated. |
| `next_certificate_expires_on` | `date` | yes | none | When that one expires. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |
| `updated_by` | `text` | yes | none | Name of who made it. |

**Constraints and indexes.** `CHECK` on `provider` and `credential_type`.

### `cerebro_calendar.connections` {#connections}

One account of a person at a provider.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `user_id` | `uuid` | no | none | The person it belongs to (no FK). |
| `provider` | `text` | no | none | `google`, `microsoft` or `caldav`. |
| `account` | `text` | no | none | Address or user name of the account. |
| `server_host` | `text` | yes | none | CalDAV: the server, to show. |
| `credentials_enc` | `text` | no | none | Tokens, or CalDAV address and app password, encrypted. |
| `status` | `text` | no | `'ok'` | `ok`, or `reauth` when it has to be connected again. |
| `error` | `text` | yes | none | Why it has to be connected again. |
| `created_at` | `timestamptz` | no | `now()` | When it was connected. |
| `updated_at` | `timestamptz` | no | `now()` | Last renewal of the credential. |

**Constraints and indexes.** One row per person, provider, account and server (`connections_account_idx`).

### `cerebro_calendar.oauth_states` {#oauth_states}

A sign-in that was started and not finished. Single use, ten minutes.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `state_hash` | `text` | no | none | SHA-256 of the `state`. Primary key. |
| `user_id` | `uuid` | no | none | Who started it; only they can finish it. |
| `provider` | `text` | no | none | `google` or `microsoft`. |
| `verifier_enc` | `text` | no | none | PKCE verifier, encrypted. |
| `redirect_uri` | `text` | no | none | Return address used. |
| `expires_at` | `timestamptz` | no | none | Until when it is good. |

**Constraints and indexes.** `CHECK` on `provider`.

### `cerebro_calendar.deletions` {#deletions}

Events deleted here that the provider still has. Only an explicit deletion writes a row.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | none | Its calendar. |
| `remote_id` | `text` | no | none | The event at the provider. |
| `etag` | `text` | yes | none | The version that was deleted. |
| `deleted_at` | `timestamptz` | no | `now()` | When. |

**Constraints and indexes.** `PRIMARY KEY (calendar_id, remote_id)`. Deleted with its calendar.

### `cerebro_calendar.dav_collections` {#dav_collections}

The revision counter of each calendar, which is its CalDAV sync token.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | none | The calendar. |
| `rev` | `bigint` | no | none | Last revision given. |

**Constraints and indexes.** `PRIMARY KEY (calendar_id)`. Deleted with its calendar.

### `cerebro_calendar.dav_resources` {#dav_resources}

What a [device](/docs/concepts/calendar#devices) sees: one `.ics` object per event or series, that is per `(calendar_id, uid)` of `events`. A trigger on `events` (deferred to the commit) keeps it up to date whoever writes, and leaves a tombstone when the event goes, so that devices learn of the deletion.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | none | Its calendar. |
| `name` | `text` | no | none | Last segment of its address. |
| `uid` | `text` | no | none | `events.uid` of its rows. |
| `ics_uid` | `text` | no | none | The `UID` devices see; kept when a provider renames the event. |
| `rev` | `bigint` | no | none | Revision of its last change, also its ETag. |
| `deleted` | `boolean` | no | `false` | A tombstone. |
| `raw` | `text` | yes | none | The object as a device last sent it. |
| `base` | `jsonb` | yes | none | The fields of its rows when `raw` was stored: while they match, `raw` is served as it is. |

**Constraints and indexes.** `PRIMARY KEY (calendar_id, name)`; one live object per `(calendar_id, uid)`; `(calendar_id, rev)` for incremental reads. Deleted with its calendar. Tombstones are not pruned.

**Code.** `dav/`, and the functions of `004_caldav.sql`.

### `cerebro_calendar.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
