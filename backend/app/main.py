"""HTTP API: the agent behind FastAPI.

uv run fastapi dev app/main.py     # http://localhost:8000/docs for the interactive docs

Endpoints:
- GET  /health  is the process up, and can it reach the database?
- POST /chat    one question in, the agent's answer, SQL and result rows out.

Each /chat call is stateless for now: PR 9 adds a session_id and stored history,
so follow-up questions can edit the earlier query.

Errors: FastAPI already returns 422 for a malformed request body. The handlers below
turn failures of the services we depend on into short JSON errors (502/503) instead
of a 500 with a stack trace, and never echo internal details such as the DB URL.
"""

import logging
from typing import Annotated

import anthropic
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError

from app import __version__, agent, db
from app.agent import Status, ToolCall
from app.config import get_settings
from app.executor import QueryResult, run_sql

log = logging.getLogger(__name__)

settings = get_settings()

app = FastAPI(title="Text-to-SQL Agent", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ChatRequest(BaseModel):
    # Stripped, and 1..max_question_chars long: an empty or huge question is a 422,
    # before it costs an API call.
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=settings.max_question_chars
        ),
    ]


class Usage(BaseModel):
    steps: int
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int


class ChatResponse(BaseModel):
    """What the client needs to show one turn. Leaves out the raw message history."""

    status: Status
    answer: str
    sql: str | None = None
    result: QueryResult | None = None  # rows of `sql`, for the results table
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage


class HealthResponse(BaseModel):
    status: str
    database: bool
    version: str = __version__


@app.get("/health")
def health() -> JSONResponse:
    # 503 when the DB is down, so a load balancer or uptime check sees it as unhealthy.
    try:
        ok = db.ping()
    except SQLAlchemyError:
        log.exception("health check: database unreachable")
        ok = False
    body = HealthResponse(status="ok" if ok else "degraded", database=ok)
    return JSONResponse(body.model_dump(), status_code=200 if ok else 503)


# A plain `def` endpoint: FastAPI runs it in a worker thread, so the blocking
# Anthropic and database calls don't stall the event loop for other requests.
@app.post("/chat")
def chat(request: ChatRequest) -> ChatResponse:
    turn = agent.run_agent(request.question)
    # The agent saw at most a summary of the rows; run the final query once more to
    # give the client the full table. It goes through the same guard and limits.
    result = run_sql(turn.sql) if turn.sql else None
    return ChatResponse(
        status=turn.status,
        answer=turn.answer,
        sql=turn.sql,
        result=result,
        tool_calls=turn.tool_calls,
        usage=Usage(
            steps=turn.steps,
            input_tokens=turn.input_tokens,
            cache_read_tokens=turn.cache_read_tokens,
            cache_write_tokens=turn.cache_write_tokens,
            output_tokens=turn.output_tokens,
        ),
    )


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)


@app.exception_handler(anthropic.APIError)
def _claude_error(request: Request, exc: anthropic.APIError) -> JSONResponse:
    log.error("Claude API call failed", exc_info=exc)
    if isinstance(exc, anthropic.AuthenticationError):
        # Our misconfiguration, not the caller's: say so without leaking the key.
        return _error(503, "The server's Claude API key is missing or invalid.")
    if isinstance(exc, anthropic.RateLimitError):
        return _error(503, "Claude is rate-limiting this server. Try again shortly.")
    return _error(502, "The call to Claude failed. Try again.")


@app.exception_handler(SQLAlchemyError)
def _database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    # Query errors never get here (run_sql returns them as data). This is the DB
    # being unreachable, e.g. while list_tables() builds the system prompt.
    log.error("database unavailable", exc_info=exc)
    return _error(503, "The database is unavailable. Try again shortly.")
