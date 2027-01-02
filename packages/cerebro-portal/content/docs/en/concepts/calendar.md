# Calendar

The calendar brings together your own events, calendars you connect or import from elsewhere and the dates of your work: task due dates, project and stage target dates and, for administrators, the runs of [scheduled hooks](/docs/concepts/hooks).

## Calendars and events {#events}

Every person has a calendar called **My events**, which cannot be deleted, and can create more, each with its colour. An event has a title, a start and an end (with a time zone) or whole days, and optionally a place, a description, reminders, its own colour and a repetition.

Repetitions follow the iCalendar rule format (`RRULE`): daily, weekly, monthly or yearly, such as `FREQ=WEEKLY;BYDAY=MO,WE`. A series keeps its wall-clock time across daylight saving changes. It is changed or deleted as a whole.

## Who sees what {#access}

**Calendars are personal.** A calendar and its events, your own, imported or connected, are read and written only by you. Nobody else sees them: not the members of your groups, whatever their [level](/docs/concepts/roles), and not administrators. Groups cannot share a calendar. A token can be limited to some of your calendars.

Your calendar is also fed by the work you have access to: task due dates and project and stage target dates follow the rules of the [planner](/docs/concepts/planner), so an `owner` or an administrator sees more of them than a `user`, and hook runs are shown to administrators only. You can ask for only your own.

A task shows on its due date. Without a due time it is all day. With one it is a half-hour block starting at that time, or, when it starts that same day at a set time, a block from its start to its due time. Project and stage dates are always all day. Times are shown in your time zone.

The root token belongs to nobody, so its calendars are apart from everyone's.

## Connected calendars {#connected}

Google Calendar, Outlook and CalDAV accounts (such as iCloud) can be connected to synchronize their events, both ways or read-only as you choose for each calendar. See [connected calendars](/docs/server/calendar-sync).

## Phone and computer apps {#devices}

The calendar application of your phone or computer can read **and change** your calendars: cerebro is a CalDAV server. Each calendar appears as its own calendar in the application; those you may write in cerebro can be written there, two-way connected ones included (the change then reaches the provider), and the rest are read-only. A device can also show your tasks and project dates, read-only. Scheduled hooks are never sent.

Each device signs in with its own **app password**, made in [Devices](/docs/web-portal/calendar#devices). It opens the calendars over CalDAV and nothing else, is shown once and is stored only as a hash. Revoking it cuts that device off; changing or resetting your password, or deactivating your account, revokes them all. Closing your sessions does not.

## Imported calendars {#imports}

A calendar published as an `.ics` address (Google, Outlook, iCloud and others offer one) can be imported. It is **read-only**, read again every hour unless another interval is chosen, and its events are searched and read like your own. The last successful read and the last problem are shown; when a read fails, the events already there stay.

The address is a secret: it is stored encrypted and never shown again. The server only downloads from public addresses, unless the operator [allows private ones](/docs/server/configuration#calendar).

## Subscribing from another application {#feed}

Each person can turn on a link that other calendar applications subscribe to. It is your calendar: your events and the dates you have access to, of the kinds you choose.

> Anyone who has the link can read what it includes, without signing in. Keep it private, and replace it if it leaks: the old one stops working at once. It also stops when your account is deactivated.

Only an account can have a link, not the root token or the master user, and it is managed with a sign-in or token that is not limited to some modules, calendars or projects.

The same operations are in the API, on the command line (`cerebro calendar`) and, except importing and the link, as tools for an [assistant](/docs/agents/connect).
