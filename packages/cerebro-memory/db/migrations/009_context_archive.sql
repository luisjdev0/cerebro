-- Archiving a context: it leaves listings, searches and automatic scoping, and nothing can be
-- created or edited in it until it is restored. Nothing is deleted. NULL = not archived.

ALTER TABLE contexts ADD COLUMN archived_at TIMESTAMPTZ;
