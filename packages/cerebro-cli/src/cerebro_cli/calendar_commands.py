"""`cerebro calendar <subcommand>`: calendars, events, dates and the feed link via `CalendarClient`,
with no business logic of its own beyond asking for secrets and formatting console output."""

from __future__ import annotations

import argparse
import getpass
import sys
from contextlib import contextmanager
from typing import Any, Iterator

from cerebro_clients import CalendarClient, CerebroAPIError, CerebroConnectionError

SOURCES = ("event", "external", "task", "project", "stage", "hook")


def _client() -> CalendarClient:
    return CalendarClient()


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except CerebroConnectionError as exc:
        print(f"Could not connect to cerebro-calendar: {exc}", file=sys.stderr)
        sys.exit(1)
    except CerebroAPIError as exc:
        print(f"The API returned {exc.status_code}: {exc.detail}", file=sys.stderr)
        sys.exit(1)


def _fail(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def _ask_url(given: str | None) -> str:
    """The address of a calendar is a secret: asked without echo unless given."""
    url = given or getpass.getpass("Address of the calendar (.ics): ").strip()
    if not url:
        _fail("an address is required")
    return url


def _calendar_line(calendar: dict[str, Any]) -> str:
    notes = [calendar["kind"] if calendar["kind"] != "local" else "", "default" if calendar["is_default"] else ""]
    if not calendar["mine"]:
        notes.append(f"of {calendar['owner_name'] or 'another account'}")
    notes = ", ".join(n for n in notes if n)
    return f"{calendar['id']}  {calendar['name']}  {calendar['color']}{f'  ({notes})' if notes else ''}"


def _print_calendar(calendar: dict[str, Any]) -> None:
    print(_calendar_line(calendar))
    print(f"  events: {calendar['events']}")
    if calendar["kind"] != "local":
        print(f"  source: {calendar['source_host']}, every {calendar['refresh_minutes']} min, read-only")
        print(f"  last sync: {calendar['last_sync_at'] or 'never'}")
        if calendar["sync_error"]:
            print(f"  problem: {calendar['sync_error']}")


def _item_line(item: dict[str, Any]) -> str:
    when = item["start"] if item["start"] == item["end"] else f"{item['start']} to {item['end']}"
    detail = item.get("calendar_name") or item.get("project_name") or ""
    status = f" [{item['status']}]" if item.get("status") else ""
    return f"{when}  {item['source']:<8} {item['title']}{status}{f'  ({detail})' if detail else ''}  {item['id']}"


def _print_event(event: dict[str, Any]) -> None:
    print(f"{event['title']}  ({event['calendar_name']}{', read-only' if event['read_only'] else ''})")
    print(f"  id: {event['id']}")
    zone = f" {event['timezone']}" if event["timezone"] else " (all day)"
    print(f"  when: {event['start']} to {event['end']}{zone}")
    for key, label in (("rrule", "repeats"), ("location", "place"), ("description", "details")):
        if event.get(key):
            print(f"  {label}: {event[key]}")
    if event["reminder_minutes"]:
        print(f"  reminders: {', '.join(str(m) for m in event['reminder_minutes'])} minutes before")


def _event_fields(args: argparse.Namespace) -> dict[str, Any]:
    """The options given; an empty string is sent as is and clears the field."""
    names = ("title", "start", "end", "timezone", "rrule", "location", "description", "color")
    fields = {name: getattr(args, name) for name in names if getattr(args, name, None) is not None}
    if args.calendar is not None:
        fields["calendar_id"] = args.calendar
    if args.reminder is not None:
        fields["reminder_minutes"] = args.reminder
    return fields


# --------------------------------------------------------------------------- calendars


def cmd_calendars(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_calendars(mine=args.mine)
    for calendar in page["items"]:
        print(_calendar_line(calendar))
    print(f"({page['total']} calendars)")


def cmd_new(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    fields = {"color": args.color} if args.color else {}
    with _errors():
        _print_calendar(client.create_calendar(args.name, **fields))


def cmd_import(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    fields: dict[str, Any] = {"color": args.color} if args.color else {}
    if args.refresh_minutes is not None:
        fields["refresh_minutes"] = args.refresh_minutes
    url = _ask_url(args.url)
    with _errors():
        _print_calendar(client.import_calendar(args.name, url, **fields))


def cmd_edit_calendar(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    given = {"name": args.name, "color": args.color, "refresh_minutes": args.refresh_minutes}
    fields = {k: v for k, v in given.items() if v is not None}
    if args.new_url:
        fields["url"] = _ask_url(None)
    if not fields:
        _fail("nothing to change")
    with _errors():
        _print_calendar(client.update_calendar(args.calendar_id, **fields))


def cmd_delete_calendar(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.delete_calendar(args.calendar_id)
    print("Calendar deleted, with its events.")


def cmd_sync(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        calendar = client.sync_calendar(args.calendar_id)
    _print_calendar(calendar)


# --------------------------------------------------------------------------- events


def cmd_items(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        page = client.list_items(
            start=args.start, end=args.end, timezone=args.timezone, sources=args.source,
            calendar_id=args.calendar, q=args.search, mine=args.mine,
        )  # fmt: skip
    for item in page["items"]:
        print(_item_line(item))
    print(f"({page['total']} items, {page['start']} to {page['end']} {page['timezone']})")
    if page["truncated"]:
        print("There are more: ask for a shorter range.")
    if page["unavailable"]:
        print(f"Not available on this server: {', '.join(page['unavailable'])}")


def cmd_show(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        _print_event(client.get_event(args.event_id))


def cmd_add(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    fields = _event_fields(args)
    with _errors():
        _print_event(client.create_event(**fields))


def cmd_edit(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    fields = _event_fields(args)
    if not fields:
        _fail("nothing to change")
    with _errors():
        _print_event(client.update_event(args.event_id, **fields))


def cmd_delete(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        client.delete_event(args.event_id)
    print("Event deleted.")


# --------------------------------------------------------------------------- feed


def _print_feed(feed: dict[str, Any]) -> None:
    if not feed["enabled"]:
        print("You have no feed link. Turn it on with `cerebro calendar feed on`.")
        return
    print(feed["url"] or f"<your gateway address>{feed['path']}")
    print(f"  includes: {', '.join(feed['sources']) or 'nothing'}" + (", of others too" if feed["include_others"] else ""))
    print("  Anyone with this link can read it: keep it private.")


def cmd_feed(args: argparse.Namespace, *, client: CalendarClient | None = None) -> None:
    client = client or _client()
    with _errors():
        if args.action == "show":
            _print_feed(client.get_feed())
        elif args.action == "on":
            fields: dict[str, Any] = {}
            if args.source is not None:
                fields["sources"] = args.source
            if args.include_others is not None:
                fields["include_others"] = args.include_others
            _print_feed(client.set_feed(**fields))
        elif args.action == "rotate":
            _print_feed(client.rotate_feed())
        else:
            client.delete_feed()
            print("Feed turned off: the link no longer works.")


# --------------------------------------------------------------------------- parser


def _add_event_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--end", default=None, help="last day (all-day) or end date and time")
    parser.add_argument("--timezone", default=None, help="IANA time zone, e.g. Europe/Madrid")
    parser.add_argument("--rrule", default=None, help="recurrence, e.g. FREQ=WEEKLY;BYDAY=MO")
    parser.add_argument("--calendar", default=None, help="calendar id (default: My events)")
    parser.add_argument("--location", default=None)
    parser.add_argument("--description", default=None)
    parser.add_argument("--color", default=None, help="#rrggbb")
    parser.add_argument("--reminder", type=int, action="append", default=None, help="minutes before; repeatable")


def add_subparser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser("calendar", help="Calendars, events, dates and the subscription feed")
    commands = parser.add_subparsers(dest="calendar_command", required=True)

    p = commands.add_parser("items", help="What falls in a range: events and due dates")
    p.add_argument("--from", dest="start", default=None, help="YYYY-MM-DD (default: today)")
    p.add_argument("--to", dest="end", default=None, help="last day (default: 30 days later)")
    p.add_argument("--timezone", default=None, help="IANA time zone (default: UTC)")
    p.add_argument("--source", action="append", choices=SOURCES, default=None, help="repeatable (default: all)")
    p.add_argument("--calendar", default=None, help="only the events of this calendar id")
    p.add_argument("--search", default=None, help="only items containing this text")
    p.add_argument("--mine", action="store_true", help="only your own")
    p.set_defaults(func=cmd_items)

    p = commands.add_parser("show", help="One event")
    p.add_argument("event_id")
    p.set_defaults(func=cmd_show)

    p = commands.add_parser("add", help="Create an event")
    p.add_argument("title")
    p.add_argument("--start", required=True, help="YYYY-MM-DD (all day) or 2027-03-01T10:00")
    _add_event_options(p)
    p.set_defaults(func=cmd_add)

    p = commands.add_parser("edit", help="Change an event (a series as a whole)")
    p.add_argument("event_id")
    p.add_argument("--title", default=None)
    p.add_argument("--start", default=None)
    _add_event_options(p)
    p.set_defaults(func=cmd_edit)

    p = commands.add_parser("delete", help="Delete an event (a series as a whole)")
    p.add_argument("event_id")
    p.set_defaults(func=cmd_delete)

    p = commands.add_parser("list", help="List calendars")
    p.add_argument("--mine", action="store_true", help="only your own")
    p.set_defaults(func=cmd_calendars)

    p = commands.add_parser("new", help="Create a calendar")
    p.add_argument("name")
    p.add_argument("--color", default=None, help="#rrggbb")
    p.set_defaults(func=cmd_new)

    p = commands.add_parser("import", help="Subscribe to an external .ics calendar (read-only)")
    p.add_argument("name")
    p.add_argument("--url", default=None, help="address; asked without echo when missing (it is a secret)")
    p.add_argument("--color", default=None, help="#rrggbb")
    p.add_argument("--refresh-minutes", type=int, default=None, help="15 to 1440 (default 60)")
    p.set_defaults(func=cmd_import)

    p = commands.add_parser("set", help="Change a calendar")
    p.add_argument("calendar_id")
    p.add_argument("--name", default=None)
    p.add_argument("--color", default=None, help="#rrggbb")
    p.add_argument("--refresh-minutes", type=int, default=None)
    p.add_argument("--new-url", action="store_true", help="ask for a new address (imported calendars)")
    p.set_defaults(func=cmd_edit_calendar)

    p = commands.add_parser("remove", help="Delete a calendar with its events")
    p.add_argument("calendar_id")
    p.set_defaults(func=cmd_delete_calendar)

    p = commands.add_parser("sync", help="Refresh an imported calendar now")
    p.add_argument("calendar_id")
    p.set_defaults(func=cmd_sync)

    p = commands.add_parser("feed", help="Your subscription link (.ics) for other calendar apps")
    p.add_argument("action", choices=["show", "on", "rotate", "off"])
    p.add_argument("--source", action="append", choices=SOURCES, default=None, help="with 'on'; repeatable")
    p.add_argument("--include-others", action=argparse.BooleanOptionalAction, default=None, help="with 'on'")
    p.set_defaults(func=cmd_feed)
