"""`cerebro hooks <subcommand>`: scheduled webhooks and commands via `HooksClient`, with no
business logic of its own beyond reading files and formatting console output."""

from __future__ import annotations

import argparse
import getpass
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from cerebro_clients import CerebroAPIError, CerebroConnectionError, HooksClient

POLL_SECONDS = 1.0


def _client() -> HooksClient:
    return HooksClient()


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-hooks: {exc}", file=sys.stderr)
        sys.exit(1)
    except CerebroAPIError as exc:
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
        sys.exit(1)


def _fail(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def _read(path: str) -> str:
    """The content of a file, or of stdin for `-`."""
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        _fail(f"cannot read {path}: {exc}")


def _headers(args: argparse.Namespace, *, saved: bool) -> list[dict[str, Any]] | None:
    """`--header "Name: value"` and `--secret-header`. A secret header given by name only is asked
    for without echo; on `update` (`saved`) it keeps the stored value instead, so that a secret need
    not be typed in the command line."""
    if args.header is None and args.secret_header is None:
        return None
    found = []
    for secret, given in ((False, args.header or []), (True, args.secret_header or [])):
        for item in given:
            name, colon, value = item.partition(":")
            header: dict[str, Any] = {"name": name.strip(), "secret": secret}
            if colon:
                header["value"] = value.strip()
            elif not secret:
                _fail(f'write a header as "Name: value" (got {name!r})')
            elif not saved:
                header["value"] = getpass.getpass(f"Value of the secret header {name.strip()}: ")
            found.append(header)
    return found


def _fields(args: argparse.Namespace, *, saved: bool = False) -> dict[str, Any]:
    """The options given, as fields of the API; an empty string is sent as is and clears the field."""
    names = ("description", "cron", "timezone", "method", "url", "retries", "script", "body")
    fields = {name: getattr(args, name) for name in names if getattr(args, name, None) is not None}
    if getattr(args, "command_line", None) is not None:
        fields["command"] = args.command_line
    if getattr(args, "at", None) is not None:
        fields["run_at"] = args.at
    if getattr(args, "timeout", None) is not None:
        fields["timeout_seconds"] = args.timeout
    if getattr(args, "arg", None) is not None:
        fields["args"] = args.arg
    if getattr(args, "body_file", None) is not None:
        fields["body"] = _read(args.body_file)
    headers = _headers(args, saved=saved)
    if headers is not None:
        fields["headers"] = headers
    return fields


def _kind(fields: dict[str, Any]) -> str:
    if fields.get("url"):
        return "webhook"
    if fields.get("command") or fields.get("script"):
        return "command"
    _fail("give --url (a webhook), or --command or --script (a command)")


def _schedule(hook: dict[str, Any]) -> str:
    when = f"cron '{hook['cron']}'" if hook["cron"] else f"once at {hook['run_at']}"
    return f"{when} ({hook['timezone']})"


def _line(hook: dict[str, Any]) -> str:
    state = f"next {hook['next_run_at']}" if hook["enabled"] else "disabled"
    last = f", last {hook['last_run_status']}" if hook["last_run_status"] else ""
    return f"[{hook['kind']}] {hook['name']}  {_schedule(hook)}, {state}{last}"


def _print_hook(hook: dict[str, Any]) -> None:
    print(_line(hook))
    print(f"  id: {hook['id']}")
    if hook["description"]:
        print(f"  description: {hook['description']}")
    if hook["kind"] == "webhook":
        print(f"  {hook['method']} {hook['url']}  (retries {hook['retries']}, timeout {hook['timeout_seconds']} s)")
        for header in hook["headers"]:
            print(f"  header {header['name']}: {'(secret)' if header['secret'] else header['value']}")
        if hook["body"]:
            print(f"  body: {hook['body']}")
    else:
        what = hook["command"] if hook["command"] else " ".join([hook["script"], *hook["args"]])
        print(f"  runs: {what}  (timeout {hook['timeout_seconds']} s)")


def _print_result(run: dict[str, Any]) -> None:
    detail = [f"{label} {run[key]}" for key, label in (("http_status", "HTTP"), ("exit_code", "exit code")) if run.get(key) is not None]
    print(f"{run['status']}{'  ' + ', '.join(detail) if detail else ''}")
    if run.get("error"):
        print(f"  error: {run['error']}")
    if run.get("output"):
        print(run["output"].rstrip("\n"))


def _run_line(run: dict[str, Any]) -> str:
    error = f"  {run['error']}" if run["error"] else ""
    return f"{run['started_at']}  {run['status']}  {run['trigger']}{error}  {run['id']}"


# --------------------------------------------------------------------------- hooks


def cmd_list(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_hooks(kind=args.kind)
    for hook in page["items"]:
        print(_line(hook))
    print(f"({page['total']} hooks)")


def cmd_show(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        _print_hook(client.get_hook(args.hook))


def cmd_create(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    fields = _fields(args)
    kind = _kind(fields)
    if args.disabled:
        fields["enabled"] = False
    with _errors():
        _print_hook(client.create_hook(args.name, kind, **fields))


def cmd_update(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    fields = _fields(args, saved=True)
    if args.name is not None:
        fields["name"] = args.name
    if not fields:
        _fail("nothing to change")
    with _errors():
        _print_hook(client.update_hook(args.hook, **fields))


def _set_enabled(args: argparse.Namespace, client: HooksClient | None, enabled: bool) -> None:
    client = client or _client()
    with _errors():
        print(_line(client.update_hook(args.hook, enabled=enabled)))


def cmd_enable(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    _set_enabled(args, client, True)


def cmd_disable(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    _set_enabled(args, client, False)


def cmd_delete(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.delete_hook(args.hook)
    print(f"Hook '{args.hook}' deleted, with its run history.")


def cmd_run(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        run = client.run_hook(args.hook)
        if not args.wait:
            print(f"Run started: {run['id']}")
            return
        while run["status"] == "running":
            time.sleep(POLL_SECONDS)
            run = client.get_run(args.hook, run["id"])
    _print_result(run)
    if run["status"] != "success":
        sys.exit(1)


def cmd_test(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    fields = _fields(args, saved=args.secrets_from is not None)
    kind = _kind(fields)
    if args.secrets_from is not None:
        fields["secrets_from"] = args.secrets_from
    with _errors():
        result = client.test_hook(kind, **fields)
    _print_result(result)
    if result["status"] != "success":
        sys.exit(1)


def cmd_runs(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_runs(args.hook, limit=args.limit)
    for run in page["items"]:
        print(_run_line(run))
    print(f"({len(page['items'])} of {page['total']} runs kept)")


def cmd_log(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        run_id = args.run_id
        if run_id is None:
            items = client.list_runs(args.hook, limit=1)["items"]
            if not items:
                print("No runs yet.")
                return
            run_id = items[0]["id"]
        run = client.get_run(args.hook, run_id)
    print(_run_line(run))
    _print_result(run)


def cmd_preview(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        found = client.preview_schedule(cron=args.cron, run_at=args.at, timezone=args.timezone)
    for moment in found["next"]:
        print(moment)


def cmd_status(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        stats = client.get_stats()
        runner = client.get_runner()
    print(
        f"{stats['hooks']} hooks: {stats['active']} active, {stats['disabled']} disabled; "
        f"{stats['running']} running, {stats['failures_24h']} failed runs in the last 24 h"
    )
    print("Command runner: available" if runner["available"] else f"Command runner: unavailable - {runner['detail']}")


# --------------------------------------------------------------------------- scripts


def cmd_script_list(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_scripts()
    for script in page["items"]:
        used = f"  used by {', '.join(script['used_by'])}" if script["used_by"] else ""
        print(f"{script['name']}  {script['size_bytes']} bytes{used}")
    print(f"({page['total']} scripts)")


def cmd_script_show(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        script = client.get_script(args.script)
    sys.stdout.write(script["content"] if script["content"].endswith("\n") else script["content"] + "\n")


def cmd_script_upload(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    content = _read(args.file)
    name = args.name or (Path(args.file).name if args.file != "-" else None)
    if name is None:
        _fail("give --name when reading from stdin")
    with _errors():
        try:
            script, verb = client.create_script(name, content), "uploaded"
        except CerebroAPIError as exc:
            if exc.status_code != 409 or not args.replace:
                raise
            script, verb = client.replace_script(name, content), "replaced"
    print(f"Script '{script['name']}' {verb} ({script['size_bytes']} bytes).")


def cmd_script_delete(args: argparse.Namespace, *, client: HooksClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.delete_script(args.script)
    print(f"Script '{args.script}' deleted.")


# --------------------------------------------------------------------------- parser


def add_subparser(sub: argparse._SubParsersAction) -> None:
    hooks = sub.add_parser("hooks", help="cerebro-hooks subcommands (administrators)").add_subparsers(
        dest="hooks_command", required=True
    )

    def command(group: argparse._SubParsersAction, name: str, func: Any, text: str) -> argparse.ArgumentParser:
        parser = group.add_parser(name, help=text)
        parser.set_defaults(func=func)
        return parser

    def schedule(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--cron", default=None, help="repeat: 5 fields, e.g. '*/15 * * * *'")
        parser.add_argument("--at", default=None, help="once: 2027-01-31T09:00:00")
        parser.add_argument("--timezone", default=None, help="IANA name, e.g. Europe/Madrid (default UTC)")

    def definition(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--url", default=None, help="webhook: the URL to call")
        parser.add_argument("--method", default=None, choices=("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"))
        parser.add_argument("--header", action="append", default=None, help='"Name: value" (repeatable)')
        parser.add_argument(
            "--secret-header",
            action="append",
            default=None,
            help='"Name" to be asked for the value (on update: keep the stored one), or "Name: value"',
        )
        body = parser.add_mutually_exclusive_group()
        body.add_argument("--body", default=None, help="request body")
        body.add_argument("--body-file", default=None, help="file with the request body (- for stdin)")
        parser.add_argument("--retries", type=int, default=None, help="webhook: 0 to 3")
        parser.add_argument("--command", dest="command_line", default=None, help="command line to run")
        parser.add_argument("--script", default=None, help="uploaded script to run")
        parser.add_argument("--arg", action="append", default=None, help="argument of the script (repeatable; --arg=-x for a dash)")
        parser.add_argument("--timeout", type=int, default=None, help="seconds")

    p = command(hooks, "list", cmd_list, "List hooks, with next run and last status")
    p.add_argument("--kind", choices=("webhook", "command"), default=None)
    command(hooks, "show", cmd_show, "Show a hook").add_argument("hook", help="name or id")
    p = command(hooks, "create", cmd_create, "Create a webhook (--url) or command (--command/--script) hook")
    p.add_argument("name")
    p.add_argument("--description", default=None)
    schedule(p)
    definition(p)
    p.add_argument("--disabled", action="store_true", help="save it without scheduling it")
    p = command(hooks, "update", cmd_update, "Change a hook")
    p.add_argument("hook", help="name or id")
    p.add_argument("--name", default=None, help="new name")
    p.add_argument("--description", default=None, help='pass "" to clear it')
    schedule(p)
    definition(p)
    command(hooks, "enable", cmd_enable, "Turn the schedule on").add_argument("hook")
    command(hooks, "disable", cmd_disable, "Turn the schedule off").add_argument("hook")
    command(hooks, "delete", cmd_delete, "Delete a hook and its history").add_argument("hook")
    p = command(hooks, "run", cmd_run, "Run a saved hook now")
    p.add_argument("hook")
    p.add_argument("--wait", action="store_true", help="wait for the result; exit 1 if it fails")
    p = command(hooks, "test", cmd_test, "Run a definition once without saving it")
    definition(p)
    p.add_argument("--secrets-from", default=None, help="saved hook whose secret headers to use")
    p = command(hooks, "runs", cmd_runs, "Run history of a hook")
    p.add_argument("hook")
    p.add_argument("--limit", type=int, default=20)
    p = command(hooks, "log", cmd_log, "Output of a run (the last one by default)")
    p.add_argument("hook")
    p.add_argument("run_id", nargs="?", default=None)
    schedule(command(hooks, "preview", cmd_preview, "Next run times of a schedule, without saving it"))
    command(hooks, "status", cmd_status, "Counts, recent failures and whether the runner is available")

    scripts = hooks.add_parser("script", help="Shell scripts of command hooks").add_subparsers(
        dest="script_command", required=True
    )
    command(scripts, "list", cmd_script_list, "List scripts")
    command(scripts, "show", cmd_script_show, "Print a script").add_argument("script", help="name or id")
    p = command(scripts, "upload", cmd_script_upload, "Upload a .sh script")
    p.add_argument("file", help="path of the script (- for stdin)")
    p.add_argument("--name", default=None, help="name ending in .sh (default: the file name)")
    p.add_argument("--replace", action="store_true", help="replace the script of the same name")
    command(scripts, "delete", cmd_script_delete, "Delete a script no hook uses").add_argument("script")
