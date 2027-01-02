-- App passwords: one per device that reaches a person's calendars over CalDAV. They open nothing
-- else: they are not tokens, and no login accepts them. The secret is random and long, so a fast
-- hash is enough (it is checked on every CalDAV request).

CREATE TABLE cerebro_auth.app_passwords (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        UUID NOT NULL REFERENCES cerebro_auth.users(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    password_hash  TEXT NOT NULL UNIQUE,  -- SHA-256
    include_dates  BOOLEAN NOT NULL DEFAULT true,  -- show tasks and project dates to this device
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at   TIMESTAMPTZ,
    revoked_at     TIMESTAMPTZ
);
CREATE INDEX app_passwords_user_idx ON cerebro_auth.app_passwords (user_id) WHERE revoked_at IS NULL;

-- The one thing cerebro-calendar asks: whose is this password? It also notes the use, at most once a
-- minute, so that the calendar service writes nothing of this schema itself.
CREATE FUNCTION cerebro_auth.app_password_check(p_user_name TEXT, p_hash TEXT)
RETURNS TABLE (user_id UUID, include_dates BOOLEAN) LANGUAGE plpgsql AS $$
#variable_conflict use_column
DECLARE app RECORD;
BEGIN
    SELECT p.id, p.user_id, p.include_dates, p.last_used_at INTO app
    FROM cerebro_auth.app_passwords p JOIN cerebro_auth.users u ON u.id = p.user_id
    WHERE p.password_hash = p_hash AND u.name = p_user_name AND p.revoked_at IS NULL AND u.revoked_at IS NULL;
    IF NOT FOUND THEN RETURN; END IF;
    IF app.last_used_at IS NULL OR app.last_used_at < now() - interval '1 minute' THEN
        UPDATE cerebro_auth.app_passwords SET last_used_at = now() WHERE id = app.id;
    END IF;
    RETURN QUERY SELECT app.user_id, app.include_dates;
END $$;
