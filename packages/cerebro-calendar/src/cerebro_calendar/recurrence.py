"""The part of RFC 5545 recurrence rules (RRULE) that calendars use, expanded over a date range.

Supported: FREQ DAILY, WEEKLY, MONTHLY and YEARLY with INTERVAL, COUNT, UNTIL, BYDAY, BYMONTHDAY,
BYMONTH, BYSETPOS and WKST. Anything else is refused.

Written here because the expansion must be bounded whatever the rule says: an imported file is
untrusted, and a general library walks to the year 9999 on a rule that never matches. Every period
of the range is visited once, so the work depends on the range and never on the rule.

Times are naive wall-clock times of the event's own time zone, so that "every Monday at 9:00" stays
at 9:00 across daylight saving changes.
"""

from __future__ import annotations

import calendar as months
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
PARTS = ("FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST")
MAX_RULE_CHARS = 500
MAX_INTERVAL = 1000
MAX_COUNT = 5000
MAX_YEAR = 2200
MAX_PERIODS = 120_000
_BYDAY = re.compile(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")


class RuleError(ValueError):
    """A recurrence rule that cannot be used."""


@dataclass(frozen=True)
class Rule:
    freq: str
    interval: int = 1
    count: int | None = None
    until: str | None = None  # as written: YYYYMMDD or YYYYMMDDTHHMMSS[Z]
    byday: tuple[tuple[int, int], ...] = ()  # (ordinal or 0, weekday 0 = Monday)
    bymonthday: tuple[int, ...] = ()
    bymonth: tuple[int, ...] = ()
    bysetpos: tuple[int, ...] = ()
    wkst: int = 0


def _numbers(text: str, low: int, high: int, what: str) -> tuple[int, ...]:
    found = []
    for item in text.split(","):
        if not re.fullmatch(r"[+-]?\d{1,3}", item) or not low <= int(item) <= high or int(item) == 0:
            raise RuleError(f"{what}: '{item[:20]}' is not valid")
        found.append(int(item))
    return tuple(sorted(set(found)))


def parse(text: str) -> Rule:
    text = text.strip().upper()
    if text.startswith("RRULE:"):
        text = text[6:]
    if not text or len(text) > MAX_RULE_CHARS:
        raise RuleError("the recurrence rule is empty or too long")
    parts: dict[str, str] = {}
    for item in filter(None, text.split(";")):
        name, equals, value = item.partition("=")
        if not equals or not value or name in parts:
            raise RuleError("write the rule as FREQ=WEEKLY;BYDAY=MO,WE")
        if name not in PARTS:
            raise RuleError(f"'{name[:20]}' is not supported in a recurrence rule")
        parts[name] = value
    freq = parts.get("FREQ")
    if freq not in FREQUENCIES:
        raise RuleError("FREQ must be DAILY, WEEKLY, MONTHLY or YEARLY")
    values: dict = {"freq": freq}
    if "INTERVAL" in parts:
        values["interval"] = _numbers(parts["INTERVAL"], 1, MAX_INTERVAL - 1, "INTERVAL")[0]
    if "COUNT" in parts:
        if "UNTIL" in parts:
            raise RuleError("give COUNT or UNTIL, not both")
        if not parts["COUNT"].isdigit() or not 1 <= int(parts["COUNT"]) <= MAX_COUNT:
            raise RuleError(f"COUNT must be between 1 and {MAX_COUNT}")
        values["count"] = int(parts["COUNT"])
    if "UNTIL" in parts:
        values["until"] = parts["UNTIL"]
        parse_until(parts["UNTIL"], ZoneInfo("UTC"))
    if "BYDAY" in parts:
        days = []
        for item in parts["BYDAY"].split(","):
            match = _BYDAY.match(item)
            if not match:
                raise RuleError(f"BYDAY: '{item[:20]}' is not valid")
            ordinal = int(match.group(1) or 0)
            if ordinal and (freq not in ("MONTHLY", "YEARLY") or not -53 <= ordinal <= 53):
                raise RuleError("a numbered weekday only works with a monthly or yearly rule")
            days.append((ordinal, WEEKDAYS.index(match.group(2))))
        values["byday"] = tuple(sorted(set(days)))
    if "BYMONTHDAY" in parts:
        values["bymonthday"] = _numbers(parts["BYMONTHDAY"], -31, 31, "BYMONTHDAY")
    if "BYMONTH" in parts:
        values["bymonth"] = _numbers(parts["BYMONTH"], 1, 12, "BYMONTH")
    if "BYSETPOS" in parts:
        values["bysetpos"] = _numbers(parts["BYSETPOS"], -366, 366, "BYSETPOS")
    if "WKST" in parts:
        if parts["WKST"] not in WEEKDAYS:
            raise RuleError("WKST must be a weekday")
        values["wkst"] = WEEKDAYS.index(parts["WKST"])
    return Rule(**values)


def parse_until(text: str, tz: ZoneInfo) -> datetime:
    """The last moment of the series as a wall-clock time of `tz`."""
    try:
        if re.fullmatch(r"\d{8}", text):
            return datetime.combine(datetime.strptime(text, "%Y%m%d").date(), time(23, 59, 59))
        if re.fullmatch(r"\d{8}T\d{6}Z", text):
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        if re.fullmatch(r"\d{8}T\d{6}", text):
            return datetime.strptime(text, "%Y%m%dT%H%M%S")
    except (ValueError, OverflowError) as exc:
        raise RuleError("UNTIL is not a valid date") from exc
    raise RuleError("UNTIL must look like 20271231 or 20271231T235959Z")


def _month_days(year: int, month: int, rule: Rule, start: date) -> list[date]:
    """The days of one month that the rule picks."""
    length = months.monthrange(year, month)[1]
    picked: set[int] | None = None
    if rule.bymonthday:
        picked = {d if d > 0 else length + 1 + d for d in rule.bymonthday}
        picked = {d for d in picked if 1 <= d <= length}
    if rule.byday:
        first = date(year, month, 1).weekday()
        of_week: set[int] = set()
        for ordinal, weekday in rule.byday:
            all_of = list(range(1 + (weekday - first) % 7, length + 1, 7))
            if not ordinal:
                of_week.update(all_of)
            elif -len(all_of) <= ordinal <= len(all_of):
                of_week.add(all_of[ordinal - 1 if ordinal > 0 else ordinal])
        picked = of_week if picked is None else picked & of_week
    if picked is None:
        picked = {start.day} if start.day <= length else set()
    return [date(year, month, d) for d in sorted(picked)]


def _year_weekdays(year: int, rule: Rule) -> list[date]:
    """BYDAY of a yearly rule without BYMONTH: numbered within the year."""
    first = date(year, 1, 1)
    length = 366 if months.isleap(year) else 365
    found: set[date] = set()
    for ordinal, weekday in rule.byday:
        all_of = [first + timedelta(days=n) for n in range((weekday - first.weekday()) % 7, length, 7)]
        if not ordinal:
            found.update(all_of)
        elif -len(all_of) <= ordinal <= len(all_of):
            found.add(all_of[ordinal - 1 if ordinal > 0 else ordinal])
    return sorted(found)


def _period_index(rule: Rule, start: date, day: date) -> int:
    """How many whole intervals lie between the start and `day`, to skip to a range far ahead."""
    if rule.freq == "DAILY":
        units = (day - start).days
    elif rule.freq == "WEEKLY":
        units = (day - start).days // 7
    elif rule.freq == "MONTHLY":
        units = (day.year - start.year) * 12 + day.month - start.month
    else:
        units = day.year - start.year
    return max(units // rule.interval - 1, 0)


def _period(rule: Rule, start: date, index: int) -> tuple[date, list[date]]:
    """The first day of the `index`-th period and the days the rule picks in it, in order."""
    step = index * rule.interval
    if rule.freq == "DAILY":
        day = start + timedelta(days=step)
        ok = not rule.bymonth or day.month in rule.bymonth
        if ok and rule.bymonthday:
            length = months.monthrange(day.year, day.month)[1]
            ok = day.day in rule.bymonthday or day.day - length - 1 in rule.bymonthday
        if ok and rule.byday:
            ok = day.weekday() in {w for _, w in rule.byday}
        first, days = day, [day] if ok else []
    elif rule.freq == "WEEKLY":
        first = start - timedelta(days=(start.weekday() - rule.wkst) % 7) + timedelta(weeks=step)
        wanted = {w for _, w in rule.byday} or {start.weekday()}
        days = sorted(first + timedelta(days=(w - rule.wkst) % 7) for w in wanted)
        days = [d for d in days if not rule.bymonth or d.month in rule.bymonth]
    elif rule.freq == "MONTHLY":
        year, month = divmod(start.year * 12 + start.month - 1 + step, 12)
        first = date(year, month + 1, 1)
        days = [] if rule.bymonth and month + 1 not in rule.bymonth else _month_days(year, month + 1, rule, start)
    else:
        year = start.year + step
        first = date(year, 1, 1)
        if rule.byday and not rule.bymonth and not rule.bymonthday:
            days = _year_weekdays(year, rule)
        else:
            wanted_months = rule.bymonth or (range(1, 13) if rule.bymonthday else (start.month,))
            days = [d for m in wanted_months for d in _month_days(year, m, rule, start)]
    if rule.bysetpos:
        days = sorted({days[p - 1 if p > 0 else p] for p in rule.bysetpos if -len(days) <= p <= len(days)})
    return first, days


def occurrences(rule: Rule, start: datetime, first: datetime, last: datetime, tz: ZoneInfo) -> Iterator[datetime]:
    """The starts of the series that fall in `[first, last]`, in order. `start` is the first one,
    always part of the series; every argument is a wall-clock time of `tz`."""
    until = parse_until(rule.until, tz) if rule.until else None
    last = min(last, until) if until else last
    last = min(last, datetime(MAX_YEAR, 12, 31))
    emitted = 1
    if first <= start <= last:
        yield start
    if rule.count == 1 or start > last:
        return
    index = 0 if rule.count else _period_index(rule, start.date(), max(first, start).date())
    for _ in range(MAX_PERIODS):
        try:
            period, days = _period(rule, start.date(), index)
        except (OverflowError, ValueError):
            return
        if period > last.date():
            return
        for day in days:
            moment = datetime.combine(day, start.time())
            if moment <= start:
                continue
            if moment > last:
                return
            emitted += 1
            if moment >= first:
                yield moment
            if rule.count and emitted >= rule.count:
                return
        index += 1
