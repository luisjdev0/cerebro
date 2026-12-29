-- Who may modify a context, and whose learning a disambiguation / preference is.
-- Both reference cerebro_auth.users.id; no FK (cross-schema, see 006_owner_user_id.sql).
--
-- Rows that already exist stay NULL: such a context can only be modified by an admin, and
-- such disambiguations and preferences are only visible to admin/root.

ALTER TABLE contexts ADD COLUMN created_by_user_id UUID;

ALTER TABLE disambiguation_log ADD COLUMN owner_user_id UUID;
CREATE INDEX disambiguation_log_owner_user_id_idx ON disambiguation_log (owner_user_id);

-- One weight per (context, term) and owner, so two users never share one. NULLS NOT DISTINCT
-- keeps the ownerless rows unique too.
ALTER TABLE context_preferences ADD COLUMN owner_user_id UUID;
ALTER TABLE context_preferences DROP CONSTRAINT context_preferences_context_id_term_key;
ALTER TABLE context_preferences ADD CONSTRAINT context_preferences_context_id_term_owner_key
    UNIQUE NULLS NOT DISTINCT (context_id, term, owner_user_id);
