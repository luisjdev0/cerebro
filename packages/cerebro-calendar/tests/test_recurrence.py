from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from cerebro_calendar import recurrence

UTC = ZoneInfo("UTC")


def days(rule, start="2027-01-04", first="2027-01-01", last="2027-03-31", tz=UTC):
    found = recurrence.occurrences(
        recurrence.parse(rule),
        datetime.fromisoformat(f"{start}T09:00"),
        datetime.fromisoformat(f"{first}T00:00"),
        datetime.fromisoformat(f"{last}T23:59"),
        tz,
    )
    return [m.date().isoformat() for m in found]


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("FREQ=DAILY;COUNT=3", ["2027-01-04", "2027-01-05", "2027-01-06"]),
        ("FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4", ["2027-01-04", "2027-01-06", "2027-01-11", "2027-01-13"]),
        ("FREQ=WEEKLY;INTERVAL=2;UNTIL=20270201T235959Z", ["2027-01-04", "2027-01-18", "2027-02-01"]),
        ("FREQ=MONTHLY;COUNT=3", ["2027-01-04", "2027-02-04", "2027-03-04"]),
        ("FREQ=MONTHLY;BYDAY=-1FR;COUNT=3", ["2027-01-04", "2027-01-29", "2027-02-26"]),
        ("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3", ["2027-01-04", "2027-01-29", "2027-02-26"]),
        ("FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3", ["2027-01-04", "2027-01-31", "2027-02-28"]),
    ],
)
def test_rules(rule, expected):
    assert days(rule) == expected


def test_yearly_and_month_ends():
    assert days("FREQ=YEARLY", last="2029-12-31") == ["2027-01-04", "2028-01-04", "2029-01-04"]
    assert days("FREQ=MONTHLY", start="2027-01-31", last="2027-05-31") == ["2027-01-31", "2027-03-31", "2027-05-31"]
    assert days("FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", last="2028-12-31") == ["2027-01-04", "2027-03-14", "2028-03-12"]


def test_a_range_far_from_the_start():
    assert days("FREQ=DAILY", start="1990-01-01", first="2027-01-01", last="2027-01-02") == ["2027-01-01", "2027-01-02"]


def test_a_rule_that_never_matches_ends_with_the_range():
    assert days("FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", start="1900-01-01", last="2200-12-31") == []


@pytest.mark.parametrize(
    "rule",
    ["", "FREQ=SECONDLY", "FREQ=DAILY;BYHOUR=1", "FREQ=DAILY;COUNT=999999", "FREQ=WEEKLY;BYDAY=2MO", "FREQ=DAILY;INTERVAL=0",
     "FREQ=DAILY;COUNT=2;UNTIL=20270101", "FREQ=DAILY;UNTIL=soon"],
)  # fmt: skip
def test_what_is_refused(rule):
    with pytest.raises(recurrence.RuleError):
        recurrence.parse(rule)
