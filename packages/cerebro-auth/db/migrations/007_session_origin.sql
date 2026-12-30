-- cerebro-auth - what the self-service "My account" sessions list needs.
--
-- `api_tokens.origin` says where a session was opened from. It stays NULL when unknown (API
-- tokens, and every session minted before this migration that cannot be told apart).
ALTER TABLE cerebro_auth.api_tokens
    ADD COLUMN origin TEXT CHECK (origin IN ('portal', 'cli', 'mcp'));

-- A connector gets a new access session and a new refresh token on every refresh: this id is
-- carried across them, so it can be listed and closed as one connection.
ALTER TABLE cerebro_auth.oauth_refresh_tokens
    ADD COLUMN connection_id UUID NOT NULL DEFAULT gen_random_uuid();

-- The sessions of connectors that are alive are known to be MCP ones.
UPDATE cerebro_auth.api_tokens SET origin = 'mcp'
 WHERE token_hash IN (SELECT session_token_hash FROM cerebro_auth.oauth_refresh_tokens
                       WHERE session_token_hash IS NOT NULL);
