-- The order each person gives their own "My tasks" columns. A personal view: it never changes a
-- task or the order of a project's board.
CREATE TABLE cerebro_planner.task_ranks (
    user_id   UUID    NOT NULL,
    task_id   UUID    NOT NULL REFERENCES cerebro_planner.tasks (id) ON DELETE CASCADE,
    -- the column it was ranked in: a rank is ignored once the task leaves it
    status    TEXT    NOT NULL,
    position  INTEGER NOT NULL,
    PRIMARY KEY (user_id, task_id)
);
CREATE INDEX task_ranks_task_idx ON cerebro_planner.task_ranks (task_id);
