-- One order for the tasks of a project, whatever their status: the list view moves a task among
-- all of them, and a board column is that same order narrowed to one status.
UPDATE cerebro_planner.tasks t SET position = n.position
FROM (
    SELECT id, row_number() OVER (
        PARTITION BY project_id
        ORDER BY array_position(ARRAY['in_progress','blocked','pending','done']::text[], status), position, created_at, id
    ) - 1 AS position
    FROM cerebro_planner.tasks
) n
WHERE t.id = n.id;

-- The same for each person's own order: it no longer belongs to a column.
DELETE FROM cerebro_planner.task_ranks;
ALTER TABLE cerebro_planner.task_ranks DROP COLUMN status;
