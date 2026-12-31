-- cerebro-calendar: `calendar` joins the modules a group or a token can be given.

ALTER TABLE cerebro_auth.group_scopes DROP CONSTRAINT group_scopes_allowed_modules_check;
ALTER TABLE cerebro_auth.group_scopes ADD CONSTRAINT group_scopes_allowed_modules_check
    CHECK (allowed_modules <@ ARRAY['memory','docs','flows','planner','hooks','calendar']::text[]
           AND array_length(allowed_modules,1) > 0);

ALTER TABLE cerebro_auth.api_tokens DROP CONSTRAINT api_tokens_allowed_modules_check;
ALTER TABLE cerebro_auth.api_tokens ADD CONSTRAINT api_tokens_allowed_modules_check
    CHECK (allowed_modules IS NULL
           OR (allowed_modules <@ ARRAY['memory','docs','flows','planner','hooks','calendar']::text[]
               AND array_length(allowed_modules,1) > 0));

-- The calendar is for everyone: groups and tokens that were given every module anyone can have get
-- it too. Ones limited to some modules stay as they are.
UPDATE cerebro_auth.group_scopes SET allowed_modules = allowed_modules || 'calendar'::text
    WHERE allowed_modules @> ARRAY['memory','docs','flows','planner']::text[]
      AND NOT allowed_modules @> ARRAY['calendar']::text[];

UPDATE cerebro_auth.api_tokens SET allowed_modules = allowed_modules || 'calendar'::text
    WHERE revoked_at IS NULL
      AND allowed_modules @> ARRAY['memory','docs','flows','planner']::text[]
      AND NOT allowed_modules @> ARRAY['calendar']::text[];
