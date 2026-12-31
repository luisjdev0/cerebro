-- Project spaces: a planner project owns a category. `project_slug` marks it (project slugs never
-- change). Members of the project get full access inside it (auth.py, `space_categories`), and it
-- follows the project's life: cerebro-planner creates, archives and deletes it only through the
-- functions below, inside its own transaction, so this module keeps ownership of its rows.

ALTER TABLE cerebro_docs.categories ADD COLUMN project_slug TEXT;
CREATE UNIQUE INDEX categories_project_slug_idx ON cerebro_docs.categories (project_slug)
    WHERE project_slug IS NOT NULL;

-- Creates the category of a project and returns its slug: the project's, or with -2, -3... when
-- taken. An existing category is never adopted, nor a slug that a group's access still names.
CREATE FUNCTION cerebro_docs.project_space_create(p_project text, p_name text, p_creator uuid, p_agent text)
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
                       WHERE module_scopes -> 'docs' -> 'categories' ? candidate) THEN
            INSERT INTO cerebro_docs.categories (slug, name, description, created_by_user_id, project_slug)
            VALUES (candidate, p_name, 'Documents of the project ' || p_name, p_creator, p_project)
            ON CONFLICT (slug) DO NOTHING
            RETURNING slug INTO created;
            IF created IS NOT NULL THEN
                RETURN created;
            END IF;
        END IF;
        n := n + 1;
    END LOOP;
END $$;

-- Archived and restored with its project.
CREATE FUNCTION cerebro_docs.project_space_archive(p_project text, p_archived boolean, p_agent text)
RETURNS void LANGUAGE sql AS $$
    UPDATE cerebro_docs.categories
    SET archived_at = CASE WHEN p_archived THEN coalesce(archived_at, now()) END, updated_at = now()
    WHERE project_slug = p_project
$$;

-- What deleting the project would delete: every document of its category, and how many of them
-- someone other than `p_user` owns. Locks the category until the caller's transaction ends.
CREATE FUNCTION cerebro_docs.project_space_count(p_project text, p_user uuid)
RETURNS TABLE (slug text, total bigint, by_others bigint) LANGUAGE plpgsql AS $$
DECLARE
    found_id uuid;
    found_slug text;
BEGIN
    SELECT c.id, c.slug INTO found_id, found_slug
    FROM cerebro_docs.categories c WHERE c.project_slug = p_project FOR UPDATE;
    IF found_id IS NULL THEN
        RETURN;
    END IF;
    RETURN QUERY
        SELECT found_slug, count(*), count(*) FILTER (WHERE d.owner_user_id IS DISTINCT FROM p_user)
        FROM cerebro_docs.documents d WHERE d.category_id = found_id;
END $$;

-- Permanently deletes the category of a project with its documents, their versions and redirects,
-- and the versions that documents since moved elsewhere saved while they were in it.
CREATE FUNCTION cerebro_docs.project_space_delete(p_project text, p_agent text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    found_id uuid;
BEGIN
    SELECT c.id INTO found_id FROM cerebro_docs.categories c WHERE c.project_slug = p_project FOR UPDATE;
    IF found_id IS NULL THEN
        RETURN;
    END IF;
    DELETE FROM cerebro_docs.document_versions WHERE category_id = found_id;
    DELETE FROM cerebro_docs.categories WHERE id = found_id;
END $$;

-- For linking a project to an existing category: whether a `user`-level account is told about it
-- (`listed`) and whether it is the category of a project they can use (`space`). No row when
-- there is no such category. `p_projects` is the token's planner limit (NULL = none).
CREATE FUNCTION cerebro_docs.category_access(p_slug text, p_user uuid, p_owner boolean, p_projects text[])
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
               OR EXISTS (SELECT 1 FROM named n WHERE 'docs' = ANY(n.allowed_modules)
                          AND n.module_scopes -> 'docs' -> 'categories' ? c.slug)
               OR EXISTS (SELECT 1 FROM cerebro_docs.documents d
                          WHERE d.category_id = c.id AND d.owner_user_id = p_user), false),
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
    FROM cerebro_docs.categories c WHERE c.slug = p_slug;
END $$;
