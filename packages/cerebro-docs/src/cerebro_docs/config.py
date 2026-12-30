"""Settings loaded from the environment (and .env for local dev).

Minimal mirror of cerebro_memory.config: same default DATABASE_URL (same
Postgres instance, see ecosistema-cerebro.md SS8), but without any
embeddings/Context Engine - cerebro-docs doesn't do semantic retrieval.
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

    app_host: str = "0.0.0.0"
    app_port: int = 8010

    migrations_dir: str = "db/migrations"


@lru_cache
def get_settings() -> Settings:
    return Settings()
