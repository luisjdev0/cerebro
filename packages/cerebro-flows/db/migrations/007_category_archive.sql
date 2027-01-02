-- Archiving a category of flows: it and its flows leave listings, and no flow in it can be
-- created, edited or started until it is restored. Nothing is deleted. NULL = not archived.
-- A single flow is archived with the `flow_definitions.status` it already has.

ALTER TABLE flow_categories ADD COLUMN archived_at TIMESTAMPTZ;
