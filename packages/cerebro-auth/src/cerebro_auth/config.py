"""Settings loaded from the environment (and .env for local dev).

A minimal mirror of cerebro_flows.config: same default DATABASE_URL (same
Postgres instance, its own `cerebro_auth` schema). No Redis here -- cerebro-auth
has no ephemeral/mutable state of its own, unlike cerebro-flows.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_API_TOKEN_LENGTH = 16


def require_api_token(token: str) -> None:
    """Refuses a missing, published or short root token: it grants full administration."""
    if len(token.strip()) < MIN_API_TOKEN_LENGTH or token.startswith("change-me"):
        raise RuntimeError(
            f"API_TOKEN must be set to a secret of your own, at least {MIN_API_TOKEN_LENGTH} characters long. "
            "Generate one with `openssl rand -hex 32` and put it in .env as API_TOKEN=<value>."
        )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://knowledgeos:knowledgeos@localhost:5432/knowledgeos"
    api_token: str = ""  # required: see require_api_token

    app_host: str = "0.0.0.0"
    app_port: int = 8000

    migrations_dir: str = "db/migrations"

    # Master user, defined by the deployment (see passwords.master_login). It is not stored in
    # the database: it lives in the environment, so changing these and restarting is all it
    # takes to rotate it. Both must be set, and the password needs MIN_PASSWORD_LENGTH characters.
    admin_user: str = ""
    admin_password: SecretStr = SecretStr("")

    # Password login (Phase 1A)
    session_ttl_hours: int = 12
    max_failed_attempts: int = 5
    lockout_minutes: int = 15
    # Failures are counted per account and client address (`max_failed_attempts`), per account
    # across addresses (an address that has signed in to it before is exempt), and per public
    # address across accounts. See passwords.py and throttle.py.
    max_failed_attempts_per_account: int = 20
    max_failed_attempts_per_address: int = 30
    max_registrations_per_address_per_hour: int = 30
    # Proxies whose `X-Forwarded-For` is believed: comma-separated addresses or CIDRs, or
    # "private_ranges".
    trusted_proxies: str = "private_ranges"

    # OAuth for MCP connectors (claude.ai, Claude Desktop): the sign-in page that adding the
    # connector opens. `public_url` is the externally visible base URL of the gateway (no
    # trailing slash); when empty it is derived from the request's forwarded headers.
    public_url: str = ""
    # Optional: comma-separated redirect-URI prefixes. Empty (default) = any client may register
    # with an https, loopback or app-scheme redirect, so every MCP provider can connect. Set it
    # (e.g. "https://claude.ai/,https://chatgpt.com/") to accept only those.
    oauth_redirect_allowlist: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
