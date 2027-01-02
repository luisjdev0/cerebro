-- Short-term memories: past expires_at a memory leaves search, listings, the timeline and
-- relations, but is not deleted. NULL = permanent.

ALTER TABLE memories ADD COLUMN expires_at TIMESTAMPTZ;

CREATE INDEX memories_expires_at_idx ON memories (expires_at) WHERE expires_at IS NOT NULL;
