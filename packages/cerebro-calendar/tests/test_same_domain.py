"""Where a CalDAV password may follow a redirect."""

from cerebro_calendar.fetcher import _same_domain


def test_the_password_follows_only_to_the_same_server():
    assert _same_domain("dav.example.com", "dav.example.com")
    assert _same_domain("example.com", "dav.example.com")
    assert _same_domain("caldav.icloud.com", "p01-caldav.icloud.com")
    assert not _same_domain("mine.co.uk", "theirs.co.uk")
    assert not _same_domain("dav.example.com", "evil-dav.example.com")
    assert not _same_domain("dav.example.com", "example.com")
