"""Settings loaded from the environment (and .env for local dev).

A minimal mirror of cerebro_docs.config: the same default DATABASE_URL (same
Postgres instance, its own `cerebro_flows` schema), plus `redis_url` and
`flow_run_ttl_hours` (luisjdev-pendientes/cerebro-flows SS5 - sliding TTL of the
execution pointer in Redis).
"""

from functools import lru_cache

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

    redis_url: str = "redis://localhost:6379/0"
    flow_run_ttl_hours: int = 72

    app_host: str = "0.0.0.0"
    app_port: int = 8020

    migrations_dir: str = "db/migrations"


@lru_cache
def get_settings() -> Settings:
    return Settings()
