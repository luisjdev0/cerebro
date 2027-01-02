from unittest.mock import MagicMock

from cerebro_cli import calendar_commands
from cerebro_cli.main import build_parser


def run(client, *argv):
    args = build_parser().parse_args(["calendar", *argv])
    args.func(args, client=client)


def test_add_sends_only_what_is_given():
    client = MagicMock()
    client.create_event.return_value = {
        "id": "i", "title": "t", "calendar_name": "c", "read_only": False, "start": "s", "end": "e",
        "timezone": "UTC", "reminder_minutes": [],
    }  # fmt: skip
    run(client, "add", "t", "--start", "2027-01-01", "--reminder", "10", "--calendar", "c1")
    client.create_event.assert_called_once_with(title="t", start="2027-01-01", calendar_id="c1", reminder_minutes=[10])


def test_the_address_of_an_import_is_asked_without_echo(monkeypatch, capsys):
    client = MagicMock()
    client.import_calendar.return_value = {
        "id": "i", "name": "n", "color": "#000000", "kind": "ics", "is_default": False, "mine": True, "events": 1,
        "source_host": "example.com", "refresh_minutes": 60, "last_sync_at": None, "sync_error": None,
    }  # fmt: skip
    monkeypatch.setattr(calendar_commands.getpass, "getpass", lambda prompt: "https://example.com/secret.ics")
    run(client, "import", "n")
    client.import_calendar.assert_called_once_with("n", "https://example.com/secret.ics")
    assert "secret" not in capsys.readouterr().out


def test_feed_on_and_off():
    client = MagicMock()
    client.set_feed.return_value = {"enabled": False}
    run(client, "feed", "on", "--source", "event")
    client.set_feed.assert_called_once_with(sources=["event"])
    run(client, "feed", "off")
    client.delete_feed.assert_called_once_with()


CONNECTION = {"id": "c1", "provider": "google", "account": "a@example.com", "server_host": None, "status": "ok", "calendars": 0}


def test_the_caldav_password_is_asked_without_echo(monkeypatch, capsys):
    client = MagicMock()
    client.connect_caldav.return_value = {**CONNECTION, "provider": "caldav"}
    monkeypatch.setattr(calendar_commands.getpass, "getpass", lambda prompt: "app-secret")
    run(client, "connect", "caldav", "--server", "https://dav.example.com", "--username", "me")
    client.connect_caldav.assert_called_once_with("https://dav.example.com", "me", "app-secret")
    assert "app-secret" not in capsys.readouterr().out


def test_connect_with_the_pasted_address(monkeypatch):
    client = MagicMock()
    client.start_connection.return_value = {"authorization_url": "https://p.example.com/a", "mode": "paste"}
    client.complete_connection.return_value = CONNECTION
    monkeypatch.setattr("builtins.input", lambda prompt: "http://localhost:53682/cerebro/oauth?code=c&state=s")
    run(client, "connect", "google")
    client.complete_connection.assert_called_once_with(callback_url="http://localhost:53682/cerebro/oauth?code=c&state=s")


def test_the_client_secret_is_never_an_argument(monkeypatch):
    client = MagicMock()
    client.set_integration.return_value = {
        "provider": "google", "state": "ready", "connected_accounts": 0, "client_id": "i", "credential_type": "secret",
        "redirect_uri": None, "certificate": None, "pending_certificate": None, "warning": None,
    }  # fmt: skip
    monkeypatch.setattr(calendar_commands.getpass, "getpass", lambda prompt: "shh")
    run(client, "integration-set", "google", "--client-id", "i")
    client.set_integration.assert_called_once_with("google", "i", client_secret="shh")
