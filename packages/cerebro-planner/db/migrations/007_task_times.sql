-- Optional times of day for a task's start and due dates. Without a time the task is all day, as
-- before. Both times of a task are wall-clock times of one IANA zone (`timezone`).
ALTER TABLE cerebro_planner.tasks
    ADD COLUMN start_time TIME,
    ADD COLUMN due_time   TIME,
    ADD COLUMN timezone   TEXT,
    ADD CONSTRAINT tasks_start_time_date_check CHECK (start_time IS NULL OR start_date IS NOT NULL),
    ADD CONSTRAINT tasks_due_time_date_check CHECK (due_time IS NULL OR due_date IS NOT NULL),
    ADD CONSTRAINT tasks_time_zone_check CHECK ((start_time IS NULL AND due_time IS NULL) OR timezone IS NOT NULL),
    -- NULL (so allowed) unless both are on one day with both times
    ADD CONSTRAINT tasks_time_order_check CHECK (start_date <> due_date OR start_time <= due_time);

-- cerebro-calendar reads tasks through this function (006): it now says their start and times too.
-- The columns a function returns cannot be changed in place. The arguments stay the same, and the new
-- columns come last. `p_from`/`p_to` still select by the stored due date: a caller that converts
-- timed tasks to another zone asks for a wider range.
DROP FUNCTION cerebro_planner.calendar_dates(uuid, text, text[], jsonb, date, date);

CREATE FUNCTION cerebro_planner.calendar_dates(
    p_user_id uuid, p_level text, p_token_modules text[], p_token_scopes jsonb, p_from date, p_to date)
RETURNS TABLE (source text, id uuid, title text, day date, status text, project_slug text,
               project_name text, owner_user_id uuid, mine boolean,
               start_date date, start_time time, due_time time, timezone text)
LANGUAGE plpgsql STABLE AS $$
#variable_conflict use_column
DECLARE
    v_level text := p_level;
    v_allowed text[];          -- project slugs; NULL = every project
    v_narrow jsonb := p_token_scopes -> 'planner' -> 'projects';
    v_narrowed text[];
    v_shared text[] := '{}';
    v_mates uuid[] := '{}';
BEGIN
    IF p_user_id IS NOT NULL THEN
        SELECT u.access_level INTO v_level FROM cerebro_auth.users u
        WHERE u.id = p_user_id AND u.revoked_at IS NULL;
        IF NOT FOUND THEN RETURN; END IF;
    ELSIF v_level IS DISTINCT FROM 'admin' THEN
        RETURN;
    END IF;
    IF v_level NOT IN ('user', 'owner', 'admin') THEN RETURN; END IF;

    IF v_narrow IS NOT NULL AND jsonb_typeof(v_narrow) <> 'null' THEN
        SELECT coalesce(array_agg(e), '{}') INTO v_narrowed
        FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(v_narrow) = 'array' THEN v_narrow ELSE '[]' END) e;
    END IF;

    IF v_level = 'owner' THEN
        IF NOT EXISTS (SELECT 1 FROM cerebro_auth.user_groups ug
                       JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
                       WHERE ug.user_id = p_user_id AND 'planner' = ANY(gs.allowed_modules))
           OR (p_token_modules IS NOT NULL AND NOT 'planner' = ANY(p_token_modules)) THEN
            RETURN;
        END IF;
        -- the union of what the groups name; NULL when none of them names projects
        SELECT CASE WHEN count(named) > 0 THEN coalesce(array_agg(slug) FILTER (WHERE slug IS NOT NULL), '{}') END
        INTO v_allowed
        FROM (
            SELECT gs.module_scopes -> 'planner' -> 'projects' AS named, e.slug
            FROM cerebro_auth.user_groups ug
            JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
            LEFT JOIN LATERAL jsonb_array_elements_text(
                CASE WHEN jsonb_typeof(gs.module_scopes -> 'planner' -> 'projects') = 'array'
                     THEN gs.module_scopes -> 'planner' -> 'projects' ELSE '[]' END) AS e(slug) ON true
            WHERE ug.user_id = p_user_id
        ) granted;
        IF v_narrowed IS NOT NULL THEN
            v_allowed := CASE WHEN v_allowed IS NULL THEN v_narrowed
                              ELSE ARRAY(SELECT unnest(v_allowed) INTERSECT SELECT unnest(v_narrowed)) END;
        END IF;
        SELECT coalesce(array_agg(DISTINCT ug2.user_id), '{}') INTO v_mates
        FROM cerebro_auth.user_groups ug1
        JOIN cerebro_auth.user_groups ug2 ON ug2.group_id = ug1.group_id
        WHERE ug1.user_id = p_user_id;
    ELSIF v_level = 'user' THEN
        IF p_token_modules IS NOT NULL AND NOT 'planner' = ANY(p_token_modules) THEN RETURN; END IF;
        v_allowed := v_narrowed;
        SELECT coalesce(array_agg(DISTINCT e.slug), '{}') INTO v_shared
        FROM cerebro_auth.user_groups ug
        JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
        CROSS JOIN LATERAL jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(gs.module_scopes -> 'planner' -> 'projects') = 'array'
                 THEN gs.module_scopes -> 'planner' -> 'projects' ELSE '[]' END) AS e(slug)
        WHERE ug.user_id = p_user_id AND 'planner' = ANY(gs.allowed_modules)
          AND (v_allowed IS NULL OR e.slug = ANY(v_allowed));
    END IF;

    RETURN QUERY
    WITH project AS (
        SELECT p.*, (p.created_by_user_id IS NOT DISTINCT FROM p_user_id OR EXISTS (
                   SELECT 1 FROM cerebro_planner.tasks own
                   WHERE own.project_id = p.id AND own.owner_user_id IS NOT DISTINCT FROM p_user_id)) AS is_mine
        FROM cerebro_planner.projects p
        WHERE p.archived_at IS NULL AND (v_allowed IS NULL OR p.slug = ANY(v_allowed))
    ),
    -- the projects a `user` is told about (api.listed_condition)
    listed AS (
        SELECT * FROM project p
        WHERE v_level <> 'user' OR p.created_by_user_id = p_user_id OR p.slug = ANY(v_shared)
           OR EXISTS (SELECT 1 FROM cerebro_planner.tasks own
                      WHERE own.project_id = p.id AND own.owner_user_id = p_user_id)
    )
    SELECT 'task'::text, t.id, t.title, t.due_date, t.status, p.slug, p.name, t.owner_user_id,
           t.owner_user_id IS NOT DISTINCT FROM p_user_id, t.start_date, t.start_time, t.due_time, t.timezone
    FROM cerebro_planner.tasks t
    JOIN project p ON p.id = t.project_id
    WHERE t.due_date BETWEEN p_from AND p_to
      AND CASE v_level
              WHEN 'admin' THEN true
              WHEN 'owner' THEN t.owner_user_id = ANY(v_mates)
              ELSE t.owner_user_id = p_user_id OR p.slug = ANY(v_shared)
          END
    UNION ALL
    SELECT 'project'::text, p.id, p.name, p.target_date, p.status, p.slug, p.name, p.created_by_user_id, p.is_mine,
           NULL::date, NULL::time, NULL::time, NULL::text
    FROM listed p
    WHERE p.target_date BETWEEN p_from AND p_to
    UNION ALL
    SELECT 'stage'::text, s.id, s.name, s.target_date, NULL::text, p.slug, p.name, p.created_by_user_id, p.is_mine,
           NULL::date, NULL::time, NULL::time, NULL::text
    FROM cerebro_planner.stages s
    JOIN listed p ON p.id = s.project_id
    WHERE s.target_date BETWEEN p_from AND p_to
    ORDER BY 4, 1, 3
    LIMIT 5000;
END $$;
