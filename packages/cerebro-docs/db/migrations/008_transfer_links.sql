-- Temporary links to export or import a category without the caller's token (links.py): used
-- once, for a few minutes. Only the hash of the link's secret is kept, with the hash of the
-- token that asked, which is resolved again when the link is used.

CREATE TABLE transfer_links (
    token_hash  TEXT PRIMARY KEY,
    caller_hash TEXT NOT NULL,
    action      TEXT NOT NULL CHECK (action IN ('export', 'import')),
    params      JSONB NOT NULL,
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
