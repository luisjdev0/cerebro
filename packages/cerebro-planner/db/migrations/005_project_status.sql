-- Where a project stands as its people call it. Informative: archiving is what hides and locks one.
ALTER TABLE cerebro_planner.projects
    ADD COLUMN status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'done', 'cancelled'));

-- The order each person gives their own list of projects. A personal view, like task_ranks.
CREATE TABLE cerebro_planner.project_ranks (
    user_id    UUID    NOT NULL,
    project_id UUID    NOT NULL REFERENCES cerebro_planner.projects (id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    PRIMARY KEY (user_id, project_id)
);
CREATE INDEX project_ranks_project_idx ON cerebro_planner.project_ranks (project_id);
