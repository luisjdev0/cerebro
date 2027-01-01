"""What an administrator sets up for each provider, and what cerebro says about it: its state, the
address to register and when a credential expires. Never a secret."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlsplit

import asyncpg

from cerebro_calendar import oauth
from cerebro_calendar.config import Settings, is_strong_secret

PROVIDERS = ("google", "microsoft", "caldav")
NAMES = {"google": "Google Calendar", "microsoft": "Microsoft (Outlook)", "caldav": "CalDAV (Apple and others)"}
WARN_DAYS = 30
# Registered when the deployment has no HTTPS address: nothing listens there, and the person copies the
# address the browser lands on.
PASTE_REDIRECT = "http://localhost:53682/cerebro/oauth"


def redirect(settings: Settings) -> tuple[str, str]:
    """`(redirect address, mode)`: `auto` when the provider may send the browser back to cerebro."""
    public = settings.cerebro_public_url.rstrip("/")
    if public:
        parts = urlsplit(public)
        if parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")):
            return f"{public}/api/calendar/oauth/callback", "auto"
    return PASTE_REDIRECT, "paste"


def encryption_ready(settings: Settings) -> bool:
    return is_strong_secret(settings.calendar_secret_key)


def expiry(row: asyncpg.Record | None) -> date | None:
    """When the credential in use stops working, if known."""
    if row is None:
        return None
    return row["certificate_expires_on"] if row["credential_type"] == "certificate" else row["secret_expires_on"]


def _days(day: date | None) -> int | None:
    return None if day is None else (day - datetime.now(UTC).date()).days


def _message(provider: str, row: asyncpg.Record) -> str | None:
    days = _days(expiry(row))
    if days is None or days > WARN_DAYS:
        return None
    what = "certificate" if row["credential_type"] == "certificate" else "client secret"
    when = f"expired on {expiry(row)}" if days < 0 else f"expires on {expiry(row)}"
    return f"The {what} of the {NAMES[provider]} integration {when}"


async def warnings(db: asyncpg.Pool) -> list[str]:
    rows = await db.fetch("SELECT * FROM integrations ORDER BY provider")
    return [m for row in rows if (m := _message(row["provider"], row))]


def _certificate(pem: str | None, expires: date | None) -> dict[str, Any] | None:
    return None if pem is None else {"fingerprint": oauth.thumbprint(pem), "expires_on": expires}


def view(
    settings: Settings, provider: str, row: asyncpg.Record | None, accounts: int, reauth: int
) -> dict[str, Any]:
    address, mode = redirect(settings)
    found: dict[str, Any] = {
        "provider": provider, "name": NAMES[provider], "setup_needed": provider != "caldav",
        "configured": False, "state": "not_configured", "client_id": None, "tenant": None, "credential_type": None,
        "has_secret": False, "secret_expires_on": None, "certificate": None, "pending_certificate": None,
        "expires_on": None, "expires_in_days": None, "warning": None,
        "connected_accounts": accounts, "accounts_to_reconnect": reauth,
        "redirect_uri": None if provider == "caldav" else address, "redirect_mode": None if provider == "caldav" else mode,
        "setup_docs": f"/docs/server/calendar-sync#{provider}",
    }  # fmt: skip
    if provider == "caldav":
        found.update(configured=True, state="ready")
    elif row is not None:
        days = _days(expiry(row))
        complete = row["certificate_pem"] if row["credential_type"] == "certificate" else row["secret_enc"]
        state = "incomplete" if not complete else "ready"
        if complete and days is not None and days <= WARN_DAYS:
            state = "expired" if days < 0 else "expiring"
        found.update(
            configured=bool(complete), state=state, client_id=row["client_id"], tenant=row["tenant"],
            credential_type=row["credential_type"], has_secret=row["secret_enc"] is not None,
            secret_expires_on=row["secret_expires_on"],
            certificate=_certificate(row["certificate_pem"], row["certificate_expires_on"]),
            pending_certificate=_certificate(row["next_certificate_pem"], row["next_certificate_expires_on"]),
            expires_on=expiry(row), expires_in_days=days, warning=_message(provider, row),
        )  # fmt: skip
    if not encryption_ready(settings):
        found.update(state="unavailable", warning="CALENDAR_SECRET_KEY is not set on the server")
    return found
