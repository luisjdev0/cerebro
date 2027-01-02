# Schedules screens

Run [webhooks and commands](/docs/concepts/hooks) at set times. The **Schedules** section is for administrators only and has two screens, **Schedules** and **Scripts**. In the API and on the command line a schedule is called a hook.

## Schedules

**Schedules › Schedules** is a table with the name, type, when it runs, next run, last result and an **Active** switch. Above it: how many are active and how many runs failed in the last 24 hours. Times are shown in your browser's time zone.

Selecting a row opens its **History** in a panel at the side: when each run happened, how it ended and what it returned. **Run now** starts a run without changing the schedule, **Edit** opens it and **Delete** removes it with its history, after a confirmation. Selecting the same row again closes the panel.

## Creating and editing

**New schedule** opens in its own tab. In the centre: the name, what it does (**Call a webhook** or **Run a command**) and its definition. A webhook has a method, a URL, headers and a body; a command is written in the box or is an uploaded `.sh` script with its arguments. In the panel at the side: **When** (once, or repeatedly, with the time zone and the next runs) and **Execution** (time limit and, for webhooks, retries).

**Test now** runs what is on the screen once and shows the result without saving anything. **Create**, or **Save**, stores it.

The value of a header marked **Secret** is never shown again: leave it empty to keep it. If the URL moves to another scheme, host or port, type the value again.

## Scripts

**Schedules › Scripts** lists the uploaded scripts with their size, the schedules that use each one and when they changed. **Upload .sh** adds one. Selecting a script shows its content, with **Replace file** and **Delete**; a script cannot be deleted while a schedule uses it.

A notice appears when the [command runner](/docs/server/configuration#hooks) is not available: commands fail until it is.
