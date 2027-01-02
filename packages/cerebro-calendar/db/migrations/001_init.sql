-- cerebro-calendar: calendars, their events and each person's feed link. The runner (db.py) already
-- created the schema and its `schema_migrations` table.
--
-- `created_by_user_id` / `user_id` reference cerebro_auth.users.id (no FK: cross-schema, as in the
-- other modules).

CREATE TABLE cerebro_calendar.calendars (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL,
    color               TEXT NOT NULL CHECK (color ~ '^#[0-9a-f]{6}$'),
    -- 'local' is written through the API; 'ics' is an imported subscription (providers.py)
    kind                TEXT NOT NULL DEFAULT 'local' CHECK (kind IN ('local', 'ics')),
    -- the built-in "My events" of a person
    is_default          BOOLEAN NOT NULL DEFAULT false,
    created_by          TEXT,
    created_by_user_id  UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- imported calendars only; the address is a secret, stored encrypted
    source_url_enc      TEXT,
    source_host         TEXT,
    refresh_minutes     INTEGER NOT NULL DEFAULT 60 CHECK (refresh_minutes BETWEEN 15 AND 1440),
    last_sync_at        TIMESTAMPTZ,
    last_attempt_at     TIMESTAMPTZ,
    sync_error          TEXT,
    next_sync_at        TIMESTAMPTZ,
    syncing_until       TIMESTAMPTZ,
    etag                TEXT,
    last_modified       TEXT,
    CHECK ((kind = 'local') = (source_url_enc IS NULL)),
    CHECK (NOT is_default OR kind = 'local')
);
CREATE UNIQUE INDEX calendars_default_idx ON cerebro_calendar.calendars (created_by_user_id)
    NULLS NOT DISTINCT WHERE is_default;
CREATE INDEX calendars_owner_idx ON cerebro_calendar.calendars (created_by_user_id);
CREATE INDEX calendars_due_idx ON cerebro_calendar.calendars (next_sync_at) WHERE kind <> 'local';

CREATE TABLE cerebro_calendar.events (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_id         UUID NOT NULL REFERENCES cerebro_calendar.calendars(id) ON DELETE CASCADE,
    -- the iCalendar UID; with recurrence_id ('' for the event or series itself) it identifies the
    -- event at its source
    uid                 TEXT NOT NULL,
    recurrence_id       TEXT NOT NULL DEFAULT '',
    title               TEXT NOT NULL,
    description         TEXT,
    location            TEXT,
    all_day             BOOLEAN NOT NULL,
    start_at            TIMESTAMPTZ,
    end_at              TIMESTAMPTZ,
    start_date          DATE,
    end_date            DATE,  -- included
    timezone            TEXT NOT NULL DEFAULT 'UTC',
    rrule               TEXT,
    exdates             TEXT[] NOT NULL DEFAULT '{}',
    reminder_minutes    INTEGER[] NOT NULL DEFAULT '{}',
    color               TEXT,
    cancelled           BOOLEAN NOT NULL DEFAULT false,
    -- bounds to find the rows of a date range; span_end is null for a series
    span_start          TIMESTAMPTZ NOT NULL,
    span_end            TIMESTAMPTZ,
    created_by          TEXT,
    created_by_user_id  UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (calendar_id, uid, recurrence_id),
    CHECK (CASE WHEN all_day
               THEN start_date IS NOT NULL AND end_date >= start_date AND start_at IS NULL AND end_at IS NULL
               ELSE start_at IS NOT NULL AND end_at >= start_at AND start_date IS NULL AND end_date IS NULL
           END)
);
CREATE INDEX events_range_idx ON cerebro_calendar.events (calendar_id, span_start);

-- One subscription link per person. Found by the hash of its secret; the secret itself is kept
-- encrypted so that its owner can read the link again.
CREATE TABLE cerebro_calendar.feeds (
    user_id         UUID PRIMARY KEY,
    token_hash      TEXT UNIQUE NOT NULL,
    token_enc       TEXT NOT NULL,
    sources         TEXT[] NOT NULL,
    include_others  BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_at      TIMESTAMPTZ
);
