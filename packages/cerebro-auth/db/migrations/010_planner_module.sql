-- cerebro-planner: `planner` joins the modules a group or a token can be given.

ALTER TABLE cerebro_auth.group_scopes DROP CONSTRAINT group_scopes_allowed_modules_check;
ALTER TABLE cerebro_auth.group_scopes ADD CONSTRAINT group_scopes_allowed_modules_check
    CHECK (allowed_modules <@ ARRAY['memory','docs','flows','planner']::text[]
           AND array_length(allowed_modules,1) > 0);

ALTER TABLE cerebro_auth.api_tokens DROP CONSTRAINT api_tokens_allowed_modules_check;
ALTER TABLE cerebro_auth.api_tokens ADD CONSTRAINT api_tokens_allowed_modules_check
    CHECK (allowed_modules IS NULL
           OR (allowed_modules <@ ARRAY['memory','docs','flows','planner']::text[]
               AND array_length(allowed_modules,1) > 0));

-- An administrator's service token is stored with every module. Access does not change
-- (administrators are never scoped); this keeps the stored list saying so.
UPDATE cerebro_auth.api_tokens SET allowed_modules = allowed_modules || 'planner'::text
    WHERE access_level = 'admin' AND user_id IS NULL AND revoked_at IS NULL
      AND allowed_modules @> ARRAY['memory','docs','flows']::text[]
      AND NOT allowed_modules @> ARRAY['planner']::text[];
