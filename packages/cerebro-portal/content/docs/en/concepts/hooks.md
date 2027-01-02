# Hooks

A hook is something the server does on a schedule, without anyone asking at that moment: it calls a webhook, or it runs a command or a shell script.

Hooks are for administrators only, reading included: the root token, or a user or token with the `admin` level. A token narrowed to other modules is refused. Changing or running a hook also needs the `write` scope.

## Schedule {#schedule}

A hook runs either once, at a date and time, or repeatedly, by a five-field cron expression: minute, hour, day of month, month and day of week. Both are read in the IANA time zone of the hook, such as `Europe/Madrid` (`UTC` when none is given). As in cron, when both the day of month and the day of week are restricted, a day matching either one counts.

Daylight saving time works as in cron:

| Schedule | When the clocks move |
|---|---|
| Fixed hours, such as `30 2 * * *` | A skipped time runs after the jump (02:30 becomes 03:30), and a repeated time runs only once |
| Every hour, such as `*/15 * * * *` | It follows real time, so the interval between runs is kept |

A schedule can be previewed before saving it: its next three run times.

A disabled hook does not run on its schedule. A one-off hook disables itself after running. If the service was down when a hook was due, it runs once when it comes back, not once for every time it missed. A hook never runs twice at once.

## Webhooks {#webhooks}

A webhook hook sends one HTTP request: a method, a URL, headers and a body. It succeeds when the answer is a 2xx. It can be retried up to three times after a connection error, a timeout, a 429 or a 5xx. Addresses inside your network are allowed.

A header marked **secret** is stored encrypted and never returned or written to a log. When you edit a hook, a secret header sent without a value keeps the stored one, unless the URL moves to another host, port or scheme: then its value has to be sent again. If a redirect leads to another host, port or scheme, the secret and credential headers are not sent there.

> A secret is sent to whatever URL the hook has. Whoever can edit a hook can point it elsewhere and receive it, and only administrators can. The URL and the body are not encrypted: put keys in secret headers.

## Commands {#commands}

A command hook runs a bash command line, or an uploaded `.sh` script with arguments. Scripts are stored in the database, so a backup includes them, and a script that a hook uses cannot be deleted.

Commands run in the **runner**, a separate container that is off until you [turn it on](/docs/server/configuration#hooks). It has `bash`, `curl`, `wget`, `jq`, `git`, `rsync`, `ssh`, `zip`, `unzip`, `gzip` and `python3`. It cannot reach the database or the other services, holds none of their secrets, runs without privileges and can write only to a temporary directory that does not survive a restart.

```mermaid
flowchart LR
    api["cerebro-hooks"] -->|"job, over HTTP"| runner["runner"]
    api --> db[("PostgreSQL")]
    api -->|"webhooks"| out["Other systems"]
    runner --> out
```

Each run has a time limit that ends every process it started, and keeps the end of its output. A command is never retried, because running it twice may not be safe. A hook of this kind can be saved while the runner is off; its runs fail until it is on.

> The runner has access to the internet and to your network. Jobs that run at the same time share a user, so one can see the files of another. Treat a script as code that runs on your server.

## Runs {#runs}

Every run records when it started and ended, whether it succeeded, the HTTP status or exit code, the end of the answer or output and the error. Only the last 50 of each hook are kept. A run cut short by a restart is marked as failed.

A saved hook can be run at any moment without changing its schedule, and a definition can be tried once before saving it.

The same operations are in the API, on the command line (`cerebro hooks`) and as tools for an [assistant](/docs/agents/connect). In the web portal they are the [Schedules screens](/docs/web-portal/schedules).
