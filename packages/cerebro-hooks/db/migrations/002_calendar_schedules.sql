-- The scheduled runs cerebro-calendar shows. Calendar reads hooks only through this function,
-- which applies the module's one rule: administrators only, and a token whose own module list
-- leaves `hooks` out reads nothing. The level of a viewer with a user is read from
-- cerebro_auth.users, and a revoked user reads nothing.
CREATE FUNCTION cerebro_hooks.calendar_schedules(p_user_id uuid, p_level text, p_token_modules text[])
RETURNS TABLE (id uuid, name text, cron text, run_at timestamptz, timezone text, next_run_at timestamptz)
LANGUAGE plpgsql STABLE AS $$
#variable_conflict use_column
DECLARE
    v_level text := p_level;
BEGIN
    IF p_user_id IS NOT NULL THEN
        SELECT u.access_level INTO v_level FROM cerebro_auth.users u
        WHERE u.id = p_user_id AND u.revoked_at IS NULL;
        IF NOT FOUND THEN RETURN; END IF;
    END IF;
    IF v_level IS DISTINCT FROM 'admin'
       OR (p_token_modules IS NOT NULL AND NOT 'hooks' = ANY(p_token_modules)) THEN
        RETURN;
    END IF;
    RETURN QUERY
    SELECT h.id, h.name, h.cron, h.run_at, h.timezone, h.next_run_at
    FROM cerebro_hooks.hooks h
    WHERE h.enabled AND h.next_run_at IS NOT NULL
    ORDER BY h.name
    LIMIT 500;
END $$;
