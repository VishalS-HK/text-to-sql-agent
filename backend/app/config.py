"""Application settings, loaded from environment variables or a .env file.

pydantic-settings validates types for us, so a missing or malformed setting fails
loudly at startup instead of halfway through a request.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Look for .env in the backend folder first, then the repo root.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://agent_ro:agent_ro@localhost:5433/pagila"
    anthropic_api_key: str | None = None  # not needed until the LLM PRs

    # Limits for every query the agent runs (see executor.py).
    sql_max_rows: int = 100  # rows returned to the model; more are cut off
    sql_timeout_ms: int = 5000  # a query running longer than this is cancelled


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance (read the environment once)."""
    return Settings()
