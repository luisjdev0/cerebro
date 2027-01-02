-- Project spaces: a planner project owns a context. `project_slug` marks it (project slugs never
-- change). Members of the project get full access inside it (auth.py, `space_contexts`), and it
-- follows the project's life: cerebro-planner creates, archives and deletes it only through the
-- functions below, inside its own transaction, so this module keeps ownership of its rows.

ALTER TABLE cerebro_memory.contexts ADD COLUMN project_slug TEXT;
CREATE UNIQUE INDEX contexts_project_slug_idx ON cerebro_memory.contexts (project_slug)
    WHERE project_slug IS NOT NULL;

-- Creates the context of a project and returns its slug: the project's, or with -2, -3... when
-- taken. An existing context is never adopted, nor a slug that a group's access still names.
CREATE FUNCTION cerebro_memory.project_space_create(p_project text, p_name text, p_creator uuid, p_agent text)
RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    n integer := 1;
    suffix text;
    candidate text;
    created text;
BEGIN
    LOOP
        suffix := CASE WHEN n = 1 THEN '' ELSE '-' || n END;
        candidate := rtrim(left(p_project, 100 - length(suffix)), '-') || suffix;
        IF NOT EXISTS (SELECT 1 FROM cerebro_auth.group_scopes
                       WHERE module_scopes -> 'memory' -> 'contexts' ? candidate) THEN
            INSERT INTO cerebro_memory.contexts (slug, name, kind, description, created_by_user_id, project_slug)
            VALUES (candidate, p_name, 'project', 'Decisions, facts and events of the project ' || p_name,
                    p_creator, p_project)
            ON CONFLICT (slug) DO NOTHING
            RETURNING slug INTO created;
            IF created IS NOT NULL THEN
                INSERT INTO cerebro_memory.audit_log (agent, action, detail)
                VALUES (p_agent, 'create_project_context',
                        jsonb_build_object('context', created, 'project', p_project));
                RETURN created;
            END IF;
        END IF;
        n := n + 1;
    END LOOP;
END $$;

-- Archived and restored with its project.
CREATE FUNCTION cerebro_memory.project_space_archive(p_project text, p_archived boolean, p_agent text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    UPDATE cerebro_memory.contexts
    SET archived_at = CASE WHEN p_archived THEN coalesce(archived_at, now()) END
    WHERE project_slug = p_project;
    IF FOUND THEN
        INSERT INTO cerebro_memory.audit_log (agent, action, detail)
        VALUES (p_agent, CASE WHEN p_archived THEN 'archive_context' ELSE 'unarchive_context' END,
                jsonb_build_object('project', p_project));
    END IF;
END $$;

-- What deleting the project would delete: every memory of its context, and how many of them
-- someone other than `p_user` owns. Locks the context until the caller's transaction ends.
CREATE FUNCTION cerebro_memory.project_space_count(p_project text, p_user uuid)
RETURNS TABLE (slug text, total bigint, by_others bigint) LANGUAGE plpgsql AS $$
DECLARE
    found_id uuid;
    found_slug text;
BEGIN
    SELECT c.id, c.slug INTO found_id, found_slug
    FROM cerebro_memory.contexts c WHERE c.project_slug = p_project FOR UPDATE;
    IF found_id IS NULL THEN
        RETURN;
    END IF;
    RETURN QUERY
        SELECT found_slug, count(*), count(*) FILTER (WHERE m.owner_user_id IS DISTINCT FROM p_user)
        FROM cerebro_memory.memories m WHERE m.context_id = found_id;
END $$;

-- Permanently deletes the context of a project with all its memories.
CREATE FUNCTION cerebro_memory.project_space_delete(p_project text, p_agent text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    found_id uuid;
    found_slug text;
    deleted bigint;
BEGIN
    SELECT c.id, c.slug INTO found_id, found_slug
    FROM cerebro_memory.contexts c WHERE c.project_slug = p_project FOR UPDATE;
    IF found_id IS NULL THEN
        RETURN;
    END IF;
    -- the self-referencing superseded_by would block the delete
    UPDATE cerebro_memory.memories SET superseded_by = NULL
    WHERE superseded_by IN (SELECT id FROM cerebro_memory.memories WHERE context_id = found_id);
    DELETE FROM cerebro_memory.memories WHERE context_id = found_id;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    DELETE FROM cerebro_memory.contexts WHERE id = found_id;
    INSERT INTO cerebro_memory.audit_log (agent, action, detail)
    VALUES (p_agent, 'delete_context',
            jsonb_build_object('context', found_slug, 'project', p_project, 'memories_deleted', deleted));
END $$;

-- For linking a project to an existing context: whether a `user`-level account is told about it
-- (`listed`) and whether it is the context of a project they can use (`space`). No row when
-- there is no such context. `p_projects` is the token's planner limit (NULL = none).
CREATE FUNCTION cerebro_memory.context_access(p_slug text, p_user uuid, p_owner boolean, p_projects text[])
RETURNS TABLE (listed boolean, space boolean) LANGUAGE plpgsql STABLE AS $$
-- plpgsql: cerebro_auth is only looked up when it runs, not when this migration does
BEGIN
    RETURN QUERY
    WITH named AS (
        SELECT gs.module_scopes, gs.allowed_modules
        FROM cerebro_auth.user_groups ug JOIN cerebro_auth.group_scopes gs ON gs.group_id = ug.group_id
        WHERE ug.user_id = p_user
    )
    SELECT coalesce(
               c.created_by_user_id = p_user
               OR EXISTS (SELECT 1 FROM named n WHERE 'memory' = ANY(n.allowed_modules)
                          AND n.module_scopes -> 'memory' -> 'contexts' ? c.slug)
               OR EXISTS (SELECT 1 FROM cerebro_memory.memories m
                          WHERE m.context_id = c.id AND m.owner_user_id = p_user), false),
           coalesce(
               c.project_slug IS NOT NULL
               AND (p_projects IS NULL OR c.project_slug = ANY(p_projects))
               AND (c.created_by_user_id = p_user
                    OR EXISTS (SELECT 1 FROM named n WHERE 'planner' = ANY(n.allowed_modules)
                               AND n.module_scopes -> 'planner' -> 'projects' ? c.project_slug)
                    OR (p_owner AND EXISTS (
                        SELECT 1 FROM cerebro_auth.user_groups a
                        JOIN cerebro_auth.user_groups b ON b.group_id = a.group_id
                        WHERE a.user_id = p_user AND b.user_id = c.created_by_user_id))), false)
    FROM cerebro_memory.contexts c WHERE c.slug = p_slug;
END $$;
