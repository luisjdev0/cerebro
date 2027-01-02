# Calendar screens

Your [calendar](/docs/concepts/calendar) in the portal. The **Calendar** section has three screens, **Calendar**, **Connections** and **Devices**. Everyone sees their own calendars only; tasks, project and stage dates and schedules are those your account reaches.

## Month, week and day {#views}

**Calendar › Calendar** shows a month, seven days by the hour with **Week**, or a single one with **Day**, which opens on the day you had selected. The arrows move to the previous or next one and **Today** comes back. Weeks start on Monday, or on Sunday if you choose so in [your preferences](/docs/web-portal/account).

At the right, a checkbox shows or hides each source: your calendars, **Tasks**, **Projects and stages**, **Schedules** (administrators only, hidden until you ask for them) and the calendars you connected. The choice is kept in this browser.

Selecting something shows its detail in that same place; selecting it again, or `Escape`, closes it. Your own events have **Edit** and **Delete**, including those of a two-way [connected calendar](/docs/server/calendar-sync): deleting one there deletes it at the provider too. An event that cannot be changed says why (it has guests, for instance). Everything else is read only: tasks and dates link to the [planner](/docs/web-portal/planner) and runs to their [schedule](/docs/web-portal/schedules). The runs of one schedule on the same day appear as one entry with their number, and the detail lists the times. Selecting a day in the month view, anywhere outside its entries, lists everything on it.

## New event {#event}

In the week and day views, drag over the hours to pick a time (15-minute steps) or click for one hour; along **All day**, drag over the days. With a finger, tap: dragging scrolls. Either that or **New event** opens the form at the side, with the block drawn on the grid and moving with the times you type. `Escape` drops it, asking first if you wrote something. **Open in a tab** carries on in a tab of its own, with what you wrote.

The form holds the title, start and end (or **All day**, with the last day included), place and description. At the right, the calendar it is **saved in**, its **repetition** and up to five **reminders**. cerebro sends no notifications: reminders travel in your subscription link, and the other application shows them. The calendars offered are those you can write, two-way connected ones included; an event that is already at a provider cannot move to another calendar.

Editing a repeating event changes the whole series, and so does deleting it.

## Connections {#connections}

**Calendar › Connections** lists the calendars you connected or imported, with their provider, the direction of synchronisation, the last read and its state. Selecting one opens a panel to synchronize it now, change its name, colour, interval or direction (two-way or read-only), or remove it. The colour is one of the palette or any other, chosen with the last circle. Switching to read-only with changes not sent yet asks before discarding them. Removing it deletes nothing at its source.

Below, **Connected accounts** lists your accounts. Selecting one lets you choose more of its calendars, synchronize them, connect it again when the provider no longer accepts the sign-in, or disconnect it.

**Connect calendar** asks where the calendar is from:

- **Google** or **Outlook / Microsoft 365**: once an [administrator has set them up](/docs/server/calendar-sync), you authorise cerebro at the provider. On a server without an HTTPS address the provider opens in another window and ends on a page at `localhost` that does not load; that is expected: copy its whole address and paste it into cerebro.
- **Apple, Nextcloud or other (CalDAV)**: the server address, your user name and an app password.
- **Calendar link (.ics)**: a name, the address, a colour and how often to read it. It is read only.

After connecting an account, **Add** each calendar you want, as two-way or read-only. A calendar your account cannot write is added read-only. The master user and the root token cannot connect accounts.

## Devices {#devices}

**Calendar › Devices** lists the phones and computers that read and change your calendars over [CalDAV](/docs/concepts/calendar#devices), with the day each was added and its last use. **Connect device** asks for a name and whether to include tasks and project dates, and then shows, **only that once**, the server, your user name and the app password, each with **Copy**. Selecting a device shows its detail and **Revoke**.

- **iPhone or iPad:** Settings, Calendar, Accounts, Add Account (on some versions: Apps, Calendar, Calendar Accounts); **Other**, **Add CalDAV Account**; type the server, user name and password.
- **macOS:** Calendar, Settings, Accounts, add a **CalDAV** account, type **Manual**.
- **Android:** with [DAVx⁵](https://www.davx5.com/), add an account with **URL and user name**, using the full address the panel shows (`https://your-server/dav/`).
- **Thunderbird:** New calendar, **On the Network**, with your user name and the same full address.

The [server needs HTTPS](/docs/server/calendar-sync#devices). The master user and the root token cannot connect devices.

## Your calendar elsewhere {#feed}

Below the list, **See cerebro in your other calendar** creates your [subscription link](/docs/concepts/calendar#feed). **Copy** it into the other application, choose what it includes, **Change the link** if it leaked, or **Turn off**.
