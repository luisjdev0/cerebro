-- Temporary contexts: past expires_at a context behaves as archived, with that date as its
-- archive date. It is computed when read, so nothing runs on a schedule and nothing is deleted.
-- NULL = permanent.

ALTER TABLE contexts ADD COLUMN expires_at TIMESTAMPTZ;
