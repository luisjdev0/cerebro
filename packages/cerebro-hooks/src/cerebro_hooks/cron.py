"""Five-field cron expressions evaluated in an IANA time zone.

Fields: minute, hour, day of month, month, day of week (0 or 7 = Sunday), with `*`, lists, ranges,
steps and month/day names. As in cron, when both the day of month and the day of week are
restricted, a day matching either one matches.

Daylight saving time, the way cron daemons do it:

- A schedule with fixed hours (`30 2 * * *`) runs once per matching wall-clock time. A time the
  clocks skip runs at the same distance after the jump (02:30 becomes 03:30); a time the clocks
  repeat runs only the first time.
- A schedule whose hour field starts with `*` (`*/15 * * * *`) follows real time: nothing runs for
  the skipped hour and the repeated hour runs again, so the interval is kept.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
# Long enough for a 29 February whose next leap year is eight years away.
HORIZON_DAYS = 366 * 9


class CronError(ValueError):
    """An expression or time zone that cannot be used."""


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise CronError(f"unknown time zone '{name}' (use an IANA name such as Europe/Madrid)") from exc


def _number(text: str, names: tuple[str, ...], first_name: int) -> int:
    if text.isascii() and text.isdigit() and len(text) <= 4:
        return int(text)
    if text.lower() in names:
        return names.index(text.lower()) + first_name
    raise CronError(f"'{text}' is not a valid cron value")


def _field(text: str, low: int, high: int, names: tuple[str, ...] = (), first_name: int = 0) -> frozenset[int]:
    values: set[int] = set()
    for part in text.split(","):
        base, slash, step_text = part.partition("/")
        step = _number(step_text, (), 0) if slash else 1
        if step < 1:
            raise CronError(f"'{part}': the step must be 1 or more")
        if base == "*":
            start, end = low, high
        else:
            start_text, dash, end_text = base.partition("-")
            start = _number(start_text, names, first_name)
            end = _number(end_text, names, first_name) if dash else (high if slash else start)
        if not low <= start <= end <= high:
            raise CronError(f"'{part}' is outside {low}-{high}")
        values.update(range(start, end + 1, step))
    return frozenset(values)


@dataclass(frozen=True)
class Cron:
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 0 = Sunday
    either_day: bool
    every_hour: bool  # the hour field starts with `*`: follow real time

    def day_matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        of_month = day.day in self.days
        of_week = day.isoweekday() % 7 in self.weekdays
        return (of_month or of_week) if self.either_day else (of_month and of_week)

    def next_after(self, after: datetime, tz_name: str) -> datetime:
        """The first run strictly after `after` (aware), in UTC."""
        tz = zone(tz_name)
        after = after.astimezone(UTC)
        return self._next_real(after, tz) if self.every_hour else self._next_wall(after, tz)

    def _next_wall(self, after: datetime, tz: ZoneInfo) -> datetime:
        day = after.astimezone(tz).date() - timedelta(days=1)
        for _ in range(HORIZON_DAYS):
            if self.day_matches(day):
                # fold=0: the first of a repeated time; a skipped time moves past the jump.
                found = [
                    moment
                    for hour in self.hours
                    for minute in self.minutes
                    if (moment := datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).astimezone(UTC)) > after
                ]
                if found:
                    return min(found)
            day += timedelta(days=1)
        raise CronError("the schedule never runs")

    def _next_real(self, after: datetime, tz: ZoneInfo) -> datetime:
        moment = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        end = after + timedelta(days=HORIZON_DAYS)
        while moment < end:
            local = moment.astimezone(tz)
            if not self.day_matches(local.date()):
                tomorrow = local.date() + timedelta(days=1)
                midnight = datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=tz).astimezone(UTC)
                moment = max(midnight, moment + timedelta(minutes=1))
            elif local.hour not in self.hours:
                moment += timedelta(minutes=60 - local.minute)
            elif local.minute not in self.minutes:
                moment += timedelta(minutes=1)
            else:
                return moment
        raise CronError("the schedule never runs")


def parse(expression: str) -> Cron:
    fields = expression.split()
    if len(fields) != 5:
        raise CronError("a cron expression has five fields: minute hour day-of-month month day-of-week")
    minute, hour, day, month, weekday = fields
    weekdays = _field(weekday, 0, 7, DAYS, 0)
    return Cron(
        minutes=_field(minute, 0, 59),
        hours=_field(hour, 0, 23),
        days=_field(day, 1, 31),
        months=_field(month, 1, 12, MONTHS, 1),
        weekdays=frozenset(value % 7 for value in weekdays),
        either_day=not day.startswith("*") and not weekday.startswith("*"),
        every_hour=hour.startswith("*"),
    )


def next_run(expression: str, tz_name: str, after: datetime) -> datetime:
    return parse(expression).next_after(after, tz_name)
