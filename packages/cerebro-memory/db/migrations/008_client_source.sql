-- `source` is the authenticated caller's name, set by the server. What the client says about
-- the origin of a memory is kept apart. Rows that already exist are left as they are.

ALTER TABLE memories ADD COLUMN client_source TEXT;
