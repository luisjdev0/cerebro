-- Who may modify a category: the user who created it (or an admin). References
-- cerebro_auth.users.id; no FK (cross-schema, same convention as owner_user_id).
-- Categories that already exist stay NULL: only an admin can modify them.

ALTER TABLE flow_categories ADD COLUMN created_by_user_id UUID;
