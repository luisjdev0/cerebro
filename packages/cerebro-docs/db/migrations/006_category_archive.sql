-- Archiving a category: it and its documents leave listings and search, and nothing can be
-- created or edited in it until it is restored. Nothing is deleted. NULL = not archived.

ALTER TABLE categories ADD COLUMN archived_at TIMESTAMPTZ;
