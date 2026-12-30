-- cerebro-auth - remember which master credentials the open master sessions were opened with.
--
-- The master user lives in the environment. To close its sessions and connections when
-- ADMIN_USER / ADMIN_PASSWORD change, the service compares them at startup with this one row
-- (an argon2 hash, never the password).
CREATE TABLE cerebro_auth.master_credentials (
    singleton     BOOLEAN PRIMARY KEY DEFAULT true CHECK (singleton),
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
