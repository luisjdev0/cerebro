"""Settings loaded from the environment (and .env for local dev): the same DATABASE_URL as the
other services (one Postgres instance, schema `cerebro_calendar`)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_API_TOKEN_LENGTH = 16
MIN_SECRET_LENGTH = 32


def require_api_token(token: str) -> None:
    """Refuses a missing, published or short root token: it grants full administration."""
    if len(token.strip()) < MIN_API_TOKEN_LENGTH or token.startswith("change-me"):
        raise RuntimeError(
            f"API_TOKEN must be set to a secret of your own, at least {MIN_API_TOKEN_LENGTH} characters long. "
            "Generate one with `openssl rand -hex 32` and put it in .env as API_TOKEN=<value>."
        )


def is_strong_secret(secret: str) -> bool:
    """Long, not a published placeholder, and not a repetition of a few characters."""
    return len(secret) >= MIN_SECRET_LENGTH and not secret.startswith("change-me") and len(set(secret)) >= 8


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://knowledgeos:knowledgeos@localhost:5432/knowledgeos"
    api_token: str = ""  # required: see require_api_token

    app_host: str = "0.0.0.0"
    app_port: int = 8070

    migrations_dir: str = "db/migrations"

    # Encrypts the address of imported calendars, the feed links and everything connections keep
    # (tokens, passwords, client secrets, private keys). Empty: local events work, the rest does not.
    calendar_secret_key: str = ""
    # External address of the deployment, to build the whole feed link and the sign-in return address.
    cerebro_public_url: str = ""

    # CalDAV: the proxies whose `X-Forwarded-For` is believed, as in cerebro-auth (attempt limits).
    trusted_proxies: str = "private_ranges"

    # Imports
    calendar_scheduler: bool = True
    calendar_tick_seconds: float = 30.0
    calendar_allow_private_urls: bool = False
    calendar_max_bytes: int = 5_000_000
    calendar_max_events: int = 5000
    calendar_fetch_timeout: float = 30.0
    calendar_manual_sync_seconds: int = 30  # between two syncs asked for by hand
    # Connected calendars (Google, Microsoft, CalDAV)
    calendar_sync_max_events: int = 20_000  # per calendar


@lru_cache
def get_settings() -> Settings:
    return Settings()
