"""Application settings, loaded from environment variables or a .env file.

pydantic-settings validates types for us, so a missing or malformed setting fails
loudly at startup instead of halfway through a request.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Look for .env in the backend folder first, then the repo root.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://agent_ro:agent_ro@localhost:5433/pagila"
    anthropic_api_key: str | None = None  # if unset, the SDK looks in the environment

    # Claude settings (see llm.py). One place to switch model if evals call for it.
    llm_model: str = "claude-haiku-5-5"
    # Haiku 5.5 thinks before answering, and thinking counts toward max_tokens, so
    # this is room, not a target: you pay only for tokens actually generated.
    llm_max_tokens: int = 16000
    llm_effort: str = "medium"  # low | medium | high | xhigh | max: thinking depth
    # Most API calls one question may make (see agent.py). Normal questions take 2-4.
    max_agent_steps: int = 8

    # Limits for every query the agent runs (see executor.py).
    sql_max_rows: int = 100  # rows returned to the model; more are cut off
    sql_timeout_ms: int = 5000  # a query running longer than this is cancelled

    # Browser origins allowed to call the API (see main.py). In .env, a JSON list:
    # CORS_ORIGINS='["http://localhost:3000","https://my-app.vercel.app"]'
    cors_origins: list[str] = ["http://localhost:3000"]  # the Next.js dev server
    max_question_chars: int = 2000  # longer questions are rejected with 422
    max_sql_chars: int = 10000  # POST /sql/run: longer SQL is rejected with 422

    # Conversation store (see sessions.py). Every turn resends the whole history, so
    # the turn cap also caps what one session can cost.
    sessions_db_path: str = "sessions.db"
    max_session_turns: int = 20

    # Abuse limits for a public demo (see limits.py). 0 turns a limit off.
    chat_per_minute_per_ip: int = 5  # /chat and /chat/stream, per client IP
    sql_runs_per_minute_per_ip: int = 30  # /sql/run, per client IP
    daily_chat_cap: int = 200  # questions per UTC day, all clients together
    # Header holding the client's IP, written by the host's proxy (Fly: Fly-Client-IP).
    # Unset: the connection's own address, right when nothing sits in front of the app.
    client_ip_header: str | None = None

    # Logging (see logs.py): "json" for deploys and log search, "text" to read locally.
    log_format: Literal["json", "text"] = "text"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance (read the environment once)."""
    return Settings()
