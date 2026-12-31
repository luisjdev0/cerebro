"""Settings loaded from the environment (and .env for local dev): the same DATABASE_URL as the
other services (one Postgres instance, schema `cerebro_hooks`)."""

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
    app_port: int = 8050

    migrations_dir: str = "db/migrations"

    # Encrypts the header values marked secret. Empty: the service works, secret headers do not.
    hooks_secret_key: str = ""
    # The command runner (a separate container, off by default) and the secret it shares with us.
    hooks_runner_url: str = ""
    hooks_runner_secret: str = ""

    hooks_scheduler: bool = True
    hooks_tick_seconds: float = 2.0
    hooks_max_concurrent: int = 10  # per API process
    hooks_keep_runs: int = 50  # per hook
    hooks_heartbeat_seconds: float = 10.0
    hooks_stale_seconds: float = 60.0  # a running run without a heartbeat for this long was interrupted


@lru_cache
def get_settings() -> Settings:
    return Settings()
