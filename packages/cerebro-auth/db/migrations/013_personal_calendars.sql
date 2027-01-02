-- Calendars are personal: a group cannot name them. Grants written before are removed, so that
-- nothing keeps a setting with no effect.
UPDATE cerebro_auth.group_scopes SET module_scopes = module_scopes - 'calendar' WHERE module_scopes ? 'calendar';
