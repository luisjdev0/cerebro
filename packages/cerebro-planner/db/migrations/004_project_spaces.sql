-- Whether the project owns the memory context / document category it names (created with it,
-- archived and deleted with it) or only links to one. Projects that already exist only link.
ALTER TABLE cerebro_planner.projects ADD COLUMN owns_memory_context BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE cerebro_planner.projects ADD COLUMN owns_docs_category BOOLEAN NOT NULL DEFAULT false;
