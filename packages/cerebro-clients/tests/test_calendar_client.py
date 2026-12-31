import json

import httpx
import pytest
from cerebro_clients import CalendarClient


def client():
    seen: list[httpx.Request] = []

    def capture(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    return CalendarClient("http://calendar", "tok", "agent", transport=httpx.MockTransport(capture)), seen


@pytest.mark.parametrize(
    ("call", "method", "path", "body"),
    [
        (lambda c: c.list_calendars(), "GET", "/calendars", None),
        (lambda c: c.create_calendar("a", color="#000000"), "POST", "/calendars", {"name": "a", "color": "#000000"}),
        (lambda c: c.import_calendar("a", "u"), "POST", "/calendars/import", {"name": "a", "url": "u"}),
        (lambda c: c.sync_calendar("i"), "POST", "/calendars/i/sync", None),
        (lambda c: c.create_event("t", "2027-01-01"), "POST", "/events", {"title": "t", "start": "2027-01-01"}),
        (lambda c: c.update_event("i", rrule=""), "PATCH", "/events/i", {"rrule": ""}),
        (lambda c: c.delete_event("i"), "DELETE", "/events/i", None),
        (lambda c: c.set_feed(sources=["event"]), "PUT", "/feed", {"sources": ["event"]}),
        (lambda c: c.rotate_feed(), "POST", "/feed/rotate", None),
    ],
)
def test_one_request_per_method(call, method, path, body):
    made, seen = client()
    call(made)
    assert (seen[0].method, seen[0].url.path) == (method, path)
    assert (json.loads(seen[0].content) if seen[0].content else None) == body


def test_the_range_query_sends_only_what_is_given():
    made, seen = client()
    made.list_items(start="2027-01-01", sources=["event", "task"], mine=True)
    assert seen[0].url.query == b"start=2027-01-01&sources=event&sources=task&mine=true"
