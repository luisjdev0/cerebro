# Administration screens

Users, groups, tokens, logs, integrations and backups. Only administrators see them.

## Users

**Administration › Users** lists the accounts, with filters by level and by active or inactive.

A new user has a username, which cannot change, and optionally an email, a password of at least 10 characters and some groups. Without a password the account works only through tokens.

From a user's panel you can change the email, level and groups, set or reset the password, and **Deactivate** or **Reactivate** the account. Deactivating stops all their tokens and keeps their content. The last active administrator cannot be removed.

## Groups

**Administration › Groups** defines what members share: the modules, and optionally only some contexts, categories or projects. You add and remove members in the same panel. Groups grant access to users of the `owner` level, and let users of the `user` level read the contexts, categories and projects named one by one; see [roles](/docs/concepts/roles).

## Tokens

**Administration › Tokens** creates and controls [tokens](/docs/concepts/users-groups-tokens#tokens).

- A token belongs to a user, or is a **Service** token with its own level (**owner** or **admin**) and modules. A token of an administrator reaches everything and cannot be narrowed.
- Its permissions are **Read**, **Write** or both.
- The secret is shown once. Copy it before closing the panel.
- The switch turns a token off and on again. **Revoke** is permanent.

Sign-in sessions are hidden unless you ask to see them.

## Logs

**Administration › Logs** shows what the memory and flows services have recorded, newest first. You can filter the lines, load older ones, turn on **Live** to refresh every five seconds, and copy or download them. Times are in UTC.

## Integrations {#integrations}

**Administration › Integrations** sets up Google and Microsoft so that people can [connect their calendars](/docs/server/calendar-sync). It shows how many accounts are connected, never whose. Secrets are stored encrypted and never shown again; removing an integration keeps the accounts, which stop synchronizing until it is set up again.

## Backup

**Administration › Backup** downloads a full SQL copy of the database. For large instances use `cerebro backup`, which writes straight to disk. Restoring is done on the server; see [backups](/docs/server/backups).

> The file holds everything, including password and token hashes. Keep it somewhere safe.
