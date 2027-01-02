"""The CalDAV server: calendar apps on a person's devices read and write their cerebro calendars.

`server.py` speaks HTTP and XML (RFC 4918, 4791, 6578, 5397, 6764), `objects.py` turns .ics objects
into events and back, `storage.py` holds the collections and what a write does, `auth.py` checks the
app password of a device."""

from cerebro_calendar.dav.server import register

__all__ = ["register"]
