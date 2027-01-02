-- Two-way connections with Google, Microsoft and CalDAV: what an administrator sets up, what each person
-- connects, and the bookkeeping of the synchronization. Secrets are stored encrypted (secretbox.py).

CREATE TABLE cerebro_calendar.integrations (
    provider                 TEXT PRIMARY KEY CHECK (provider IN ('google', 'microsoft')),
    client_id                TEXT NOT NULL,
    tenant                   TEXT,  -- microsoft
    credential_type          TEXT NOT NULL CHECK (credential_type IN ('secret', 'certificate')),
    secret_enc               TEXT,
    secret_expires_on        DATE,
    -- the certificate in use, and one generated to replace it that is not active yet
    private_key_enc          TEXT,
    certificate_pem          TEXT,
    certificate_expires_on   DATE,
    next_private_key_enc     TEXT,
    next_certificate_pem     TEXT,
    next_certificate_expires_on DATE,
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by               TEXT
);

-- One account of a person at a provider. `user_id` references cerebro_auth.users.id (no FK).
CREATE TABLE cerebro_calendar.connections (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL,
    provider        TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'caldav')),
    account         TEXT NOT NULL,
    server_host     TEXT,  -- caldav
    credentials_enc TEXT NOT NULL,  -- tokens, or CalDAV address and app password
    status          TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'reauth')),
    error           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX connections_account_idx ON cerebro_calendar.connections
    (user_id, provider, account, coalesce(server_host, ''));

-- A started sign-in: single use, short lived, bound to the user who started it.
CREATE TABLE cerebro_calendar.oauth_states (
    state_hash    TEXT PRIMARY KEY,
    user_id       UUID NOT NULL,
    provider      TEXT NOT NULL CHECK (provider IN ('google', 'microsoft')),
    verifier_enc  TEXT NOT NULL,  -- PKCE
    redirect_uri  TEXT NOT NULL,
    expires_at    TIMESTAMPTZ NOT NULL
);

-- Calendars: the new kinds, and what a synced one needs.
DO $$
DECLARE found TEXT;
BEGIN
    FOR found IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'cerebro_calendar.calendars'::regclass AND contype = 'c'
          AND (pg_get_constraintdef(oid) LIKE '%source_url_enc%' OR conname = 'calendars_kind_check')
    LOOP
        EXECUTE format('ALTER TABLE cerebro_calendar.calendars DROP CONSTRAINT %I', found);
    END LOOP;
END $$;

ALTER TABLE cerebro_calendar.calendars
    ADD COLUMN connection_id   UUID REFERENCES cerebro_calendar.connections(id) ON DELETE CASCADE,
    ADD COLUMN remote_id       TEXT,  -- the calendar at the provider
    ADD COLUMN sync_mode       TEXT CHECK (sync_mode IN ('two_way', 'read_only')),
    ADD COLUMN remote_writable BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN sync_token      TEXT,
    ADD CONSTRAINT calendars_kind_check CHECK (kind IN ('local', 'ics', 'google', 'microsoft', 'caldav')),
    ADD CONSTRAINT calendars_source_check CHECK ((kind = 'ics') = (source_url_enc IS NOT NULL)),
    ADD CONSTRAINT calendars_connection_check CHECK (
        (kind IN ('google', 'microsoft', 'caldav'))
        = (connection_id IS NOT NULL AND remote_id IS NOT NULL AND sync_mode IS NOT NULL));
CREATE UNIQUE INDEX calendars_remote_idx ON cerebro_calendar.calendars (connection_id, remote_id);

ALTER TABLE cerebro_calendar.events
    ADD COLUMN remote_id        TEXT,  -- NULL: not at the provider (yet)
    ADD COLUMN remote_etag      TEXT,
    ADD COLUMN remote_ref       TEXT,  -- the identifier sent when creating it, so that a retry does not duplicate it
    ADD COLUMN remote_base      JSONB,  -- the fields as last seen at the provider
    ADD COLUMN remote_raw       TEXT,  -- the resource as the provider gave it, to keep what cerebro does not model
    ADD COLUMN read_only_reason TEXT,
    ADD COLUMN dirty            BOOLEAN NOT NULL DEFAULT false,  -- a local change not sent yet
    ADD COLUMN local_changed_at TIMESTAMPTZ;
CREATE INDEX events_remote_idx ON cerebro_calendar.events (calendar_id, remote_id);

-- Events the user deleted in cerebro that the provider still has. Only an explicit delete writes here:
-- a row missing locally is never taken as a deletion.
CREATE TABLE cerebro_calendar.deletions (
    calendar_id UUID NOT NULL REFERENCES cerebro_calendar.calendars(id) ON DELETE CASCADE,
    remote_id   TEXT NOT NULL,
    etag        TEXT,
    deleted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (calendar_id, remote_id)
);
