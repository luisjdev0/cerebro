"""Cron expressions and daylight saving time."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from cerebro_hooks import cron

MADRID = "Europe/Madrid"  # 2026: clocks jump 02:00 -> 03:00 on 29 March and 03:00 -> 02:00 on 25 October


def at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def runs(expression: str, tz: str, after: datetime, count: int = 3) -> list[datetime]:
    found = []
    for _ in range(count):
        after = cron.next_run(expression, tz, after)
        found.append(after)
    return found


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("*/15 * * * *", [at(2026, 1, 1, 0, 15), at(2026, 1, 1, 0, 30), at(2026, 1, 1, 0, 45)]),
        ("5,35 9-10 * * *", [at(2026, 1, 1, 9, 5), at(2026, 1, 1, 9, 35), at(2026, 1, 1, 10, 5)]),
        ("0 8 * * mon-fri", [at(2026, 1, 1, 8), at(2026, 1, 2, 8), at(2026, 1, 5, 8)]),
        ("0 0 * * 7", [at(2026, 1, 4), at(2026, 1, 11), at(2026, 1, 18)]),
        ("0 0 29 feb *", [at(2028, 2, 29), at(2032, 2, 29), at(2036, 2, 29)]),
        # Both day fields restricted: either one matches, as in cron.
        ("0 0 10 * fri", [at(2026, 1, 2), at(2026, 1, 9), at(2026, 1, 10)]),
    ],
)
def test_next_runs(expression, expected):
    assert runs(expression, "UTC", at(2026, 1, 1)) == expected


def test_the_time_zone_applies():
    assert cron.next_run("0 9 * * *", MADRID, at(2026, 1, 10)) == at(2026, 1, 10, 8)
    assert cron.next_run("0 9 * * *", MADRID, at(2026, 7, 10)) == at(2026, 7, 10, 7)


def test_a_time_the_clocks_skip_runs_once_after_the_jump():
    assert runs("30 2 * * *", MADRID, at(2026, 3, 28)) == [
        at(2026, 3, 28, 1, 30),
        at(2026, 3, 29, 1, 30),  # 03:30 local: 02:30 does not exist that day
        at(2026, 3, 30, 0, 30),
    ]


def test_a_time_the_clocks_repeat_runs_only_once():
    assert runs("30 2 * * *", MADRID, at(2026, 10, 24)) == [
        at(2026, 10, 24, 0, 30),
        at(2026, 10, 25, 0, 30),  # the first 02:30
        at(2026, 10, 26, 1, 30),
    ]
    # Asked between the two 02:30: it does not run again.
    assert cron.next_run("30 2 * * *", MADRID, at(2026, 10, 25, 1, 0)) == at(2026, 10, 26, 1, 30)


def test_an_every_hour_schedule_keeps_its_interval_across_both_changes():
    spring = runs("*/30 * * * *", MADRID, at(2026, 3, 29, 0, 0), 4)
    assert spring == [at(2026, 3, 29, 0, 30), at(2026, 3, 29, 1, 0), at(2026, 3, 29, 1, 30), at(2026, 3, 29, 2, 0)]
    autumn = runs("0 * * * *", MADRID, at(2026, 10, 24, 23, 0), 4)
    assert autumn == [at(2026, 10, 25, h) for h in (0, 1, 2, 3)]


@pytest.mark.parametrize(
    "expression", ["", "* * * *", "* * * * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "*/0 * * * *", "5-1 * * * *", "x * * * *", "@daily"]
)
def test_bad_expressions(expression):
    with pytest.raises(cron.CronError):
        cron.parse(expression)


@pytest.mark.parametrize("expression", ["0 0 30 2 *", "* * 31 apr *"])
def test_a_date_that_never_comes(expression):
    with pytest.raises(cron.CronError):
        cron.next_run(expression, "UTC", at(2026, 1, 1))


@pytest.mark.parametrize("name", ["Mars/Base", "", "../etc/passwd", "/etc/localtime"])
def test_bad_time_zones(name):
    with pytest.raises(cron.CronError):
        cron.next_run("* * * * *", name, at(2026, 1, 1))
