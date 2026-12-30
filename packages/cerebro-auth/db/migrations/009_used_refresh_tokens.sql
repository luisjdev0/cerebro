-- cerebro-auth - rotated refresh tokens are remembered (hashed), so that presenting one again
-- ends the connection it belonged to (OAuth 2.1 refresh token reuse detection).
CREATE TABLE cerebro_auth.oauth_used_refresh_tokens (
    token_hash    TEXT PRIMARY KEY,
    connection_id UUID NOT NULL,
    user_name     TEXT NOT NULL,
    is_master     BOOLEAN NOT NULL,
    used_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX oauth_used_refresh_connection_idx ON cerebro_auth.oauth_used_refresh_tokens (connection_id);
