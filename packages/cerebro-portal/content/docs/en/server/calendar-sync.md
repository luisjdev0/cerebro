# Connected calendars

Events can be synchronized both ways with Google Calendar, Microsoft (Outlook) and CalDAV servers (iCloud and others). An administrator sets up Google and Microsoft once for the server; then each person connects their own accounts. CalDAV needs no setup.

## How it works {#how}

- **Calendars are personal.** Only you see your accounts, their calendars and their events. Administrators see how many accounts are connected, never whose or what they hold.
- **Events only.** Task due dates, project dates and scheduled runs are never sent to a provider.
- You choose the calendars of an account to synchronize, each **two-way** or **read-only**.
- Changes made here are usually sent within a minute. Each calendar is read every 15 minutes (you can set another interval), and you can synchronize it at once.
- When the same event changed on both sides, the **most recent change wins**. An event edited on one side and deleted on the other follows the same rule.
- Only an event you delete is deleted at the provider. A failed or incomplete read removes nothing.
- Removing a synchronized calendar or disconnecting an account removes the copy in cerebro and **deletes nothing at the provider**. Changes not sent yet are lost.
- The colour of an event or calendar is yours: it is not sent.

## What stays read-only {#read-only}

Some events are shown but not changed from cerebro, because changing them would notify other people or lose information:

- Meetings with guests, events someone else organizes and online meetings.
- Special entries of the provider (such as birthdays or working location).
- Repetition rules cerebro cannot express, series with individual instances changed, and texts too long to keep whole.

Change them in the provider's application. Outlook keeps one reminder per event and cannot express every repetition rule, so such an event is refused in an Outlook calendar.

## Before you start {#requirements}

1. Set `CALENDAR_SECRET_KEY` (`openssl rand -hex 32`). Credentials are stored encrypted with it.
2. Set `CEREBRO_PUBLIC_URL`. With an `https://` address (or `localhost`), the provider sends the browser back to cerebro and the connection finishes by itself.
3. Without HTTPS, the address to register is `http://localhost:53682/cerebro/oauth`. After giving access, the browser lands on a page that does not load: copy its whole address and paste it into cerebro.

In the portal, administrators set the integrations up under **Administration › Integrations**, which shows the exact redirect address to register, the state of each one and a warning 30 days before a credential expires; for Microsoft it also downloads, renews and activates the certificate. The API gives the same, and so does `cerebro calendar integrations` on the command line.

## Google Calendar {#google}

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project and enable the **Google Calendar API**.
2. Configure the OAuth consent screen (Google Auth Platform). Choose **Internal** if everyone belongs to your Google Workspace; otherwise **External**.
3. Add the scopes `https://www.googleapis.com/auth/calendar.events` and `https://www.googleapis.com/auth/calendar.calendarlist.readonly`.
4. Create an OAuth client of type **Web application** and add the redirect address cerebro shows.
5. Give cerebro the client id and secret: `cerebro calendar integration-set google --client-id <id>` (the secret is asked for).

> While an external app is in **Testing**, Google only lets the listed test users in and ends their access after 7 days. Publish the app to avoid it. An app that is published and not verified by Google shows a warning when connecting and is limited in users.

## Microsoft (Outlook) {#microsoft}

1. In the [Microsoft Entra admin center](https://entra.microsoft.com/), register an application. Choose which accounts may use it.
2. Add a redirect URI of platform **Web** with the address cerebro shows.
3. Under API permissions, add the delegated Microsoft Graph permissions `Calendars.ReadWrite`, `offline_access`, `openid`, `email` and `profile`. Some organizations require an administrator to grant consent.
4. Give cerebro the application (client) id: `cerebro calendar integration-set microsoft --client-id <id>`. Use `--tenant` with the directory id if the application is only for your organization (the default is `common`).
5. Choose the credential:
   - **Certificate** (default). cerebro generates the key pair. Download the public certificate with `cerebro calendar certificate show > cerebro.crt` and upload it under **Certificates & secrets**. The private key never leaves the server.
   - **Client secret.** Create one in Entra and add `--credential secret`, with `--secret-expires-on YYYY-MM-DD` to be warned before it expires.

**Renewing the certificate** (it lasts two years): `cerebro calendar certificate new`, download it with `certificate show --pending`, upload it to Entra and then `certificate activate`. The old one is used until you activate.

## CalDAV: Apple and others {#caldav}

Nothing to set up. Each person gives the server address, their user name and an app password: `cerebro calendar connect caldav`.

- **iCloud:** the server is `https://caldav.icloud.com` and the user name your Apple Account address. Create an app-specific password at [account.apple.com](https://account.apple.com/) (it requires two-factor authentication). Changing the Apple password revokes it: connect again with a new one.
- **Other servers:** use the CalDAV address your provider or server gives.

The address must be `https://` and public. To reach a server of your own network, the operator has to [allow private addresses](/docs/server/configuration#calendar).

## Connecting your account {#connect}

In the portal, under **Calendar › Connections › Connect calendar** (see [calendar screens](/docs/web-portal/calendar#connections)), or on the command line:

```bash
cerebro calendar connect google              # or microsoft, or caldav
cerebro calendar accounts
cerebro calendar account-calendars <account>
cerebro calendar link <account> <remote id>  # --read-only to never send changes
cerebro calendar disconnect <account>
```

Connecting needs a sign-in or token with `write` that is not limited to some calendars. Assistants cannot connect accounts or set up integrations; they work with the events of the calendars you synchronized.

## When something fails {#problems}

Each calendar shows its last successful synchronization and the last problem. If the provider no longer accepts the sign-in (access revoked, password changed, expired credential), the account asks to be connected again: connecting the same account renews it and keeps its calendars.
