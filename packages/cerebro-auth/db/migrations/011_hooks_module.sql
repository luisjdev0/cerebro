-- cerebro-hooks: `hooks` joins the modules a group or a token can be given.

ALTER TABLE cerebro_auth.group_scopes DROP CONSTRAINT group_scopes_allowed_modules_check;
ALTER TABLE cerebro_auth.group_scopes ADD CONSTRAINT group_scopes_allowed_modules_check
    CHECK (allowed_modules <@ ARRAY['memory','docs','flows','planner','hooks']::text[]
           AND array_length(allowed_modules,1) > 0);

ALTER TABLE cerebro_auth.api_tokens DROP CONSTRAINT api_tokens_allowed_modules_check;
ALTER TABLE cerebro_auth.api_tokens ADD CONSTRAINT api_tokens_allowed_modules_check
    CHECK (allowed_modules IS NULL
           OR (allowed_modules <@ ARRAY['memory','docs','flows','planner','hooks']::text[]
               AND array_length(allowed_modules,1) > 0));

-- cerebro-hooks refuses a token whose own module list leaves `hooks` out, administrators included.
-- Administrators' tokens stored with every module (service tokens and sessions of the master user,
-- and tokens of admin users) get it, so they keep reaching everything.
UPDATE cerebro_auth.api_tokens t SET allowed_modules = t.allowed_modules || 'hooks'::text
    WHERE t.revoked_at IS NULL
      AND t.allowed_modules @> ARRAY['memory','docs','flows','planner']::text[]
      AND NOT t.allowed_modules @> ARRAY['hooks']::text[]
      AND (t.access_level = 'admin'
           OR EXISTS (SELECT 1 FROM cerebro_auth.users u WHERE u.id = t.user_id AND u.access_level = 'admin'));
