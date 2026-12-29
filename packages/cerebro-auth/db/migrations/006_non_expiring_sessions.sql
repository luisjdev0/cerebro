-- cerebro-auth - logins of the CLI and MCP connectors do not expire.
--
-- A password login with "remember" (the CLI, and so the stdio MCP that reuses its saved login)
-- now mints a session with no `expires_at`, and OAuth refresh tokens no longer carry one. They
-- end only when revoked: logout, password change, token revoked or disabled, user disabled.
ALTER TABLE cerebro_auth.oauth_refresh_tokens ALTER COLUMN expires_at DROP NOT NULL;

-- Connectors that are still alive stop expiring too.
UPDATE cerebro_auth.oauth_refresh_tokens SET expires_at = NULL WHERE expires_at > now();
