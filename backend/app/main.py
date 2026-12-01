"""HTTP API: the agent behind FastAPI.

uv run fastapi dev app/main.py     # http://localhost:8000/docs for the interactive docs

Endpoints:
- GET  /health  is the process up, and can it reach the database?
- POST /chat    one question in, the agent's answer, SQL and result rows out.
                Send back the returned session_id to ask a follow-up.
- GET  /sessions/{id}  the questions and answers of one session, in order.

Errors: FastAPI already returns 422 for a malformed request body. The handlers below
turn failures of the services we depend on into short JSON errors (502/503) instead
of a 500 with a stack trace, and never echo internal details such as the DB URL.
"""

import logging
import uuid
from typing import Annotated

import anthropic
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__, agent, db, sessions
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
    session_id: str | None = None  # omit to start a new conversation


class Usage(BaseModel):
    steps: int
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int


class ChatResponse(BaseModel):
    """What the client needs to show one turn. Leaves out the raw message history."""

    session_id: str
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
    if request.session_id is None:
        session = sessions.Session(id=uuid.uuid4().hex, turn_count=0, messages=[])
    else:
        session = sessions.load_session(request.session_id)
        if session is None:
            raise HTTPException(404, "Unknown session_id. Omit it to start a new session.")
        if session.turn_count >= settings.max_session_turns:
            raise HTTPException(409, "This session is full. Start a new one.")

    turn = agent.run_agent(request.question, history=session.messages)
    # The agent saw at most a summary of the rows; run the final query once more to
    # give the client the full table. It goes through the same guard and limits.
    result = run_sql(turn.sql) if turn.sql else None
    response = ChatResponse(
        session_id=session.id,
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
    try:
        sessions.save_turn(
            session.id,
            session.turn_count,
            request.question,
            turn.messages,
            response.model_dump(mode="json"),
        )
    except sessions.SessionConflict:
        raise HTTPException(409, "Another question in this session finished first.") from None
    return response


@app.get("/sessions/{session_id}")
def get_session(session_id: str) -> list[sessions.Turn]:
    turns = sessions.list_turns(session_id)
    if turns is None:
        raise HTTPException(404, "Unknown session_id.")
    return turns


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)


# Registered on Starlette's class so unknown routes (404) get the same shape too.
@app.exception_handler(StarletteHTTPException)
def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return _error(exc.status_code, exc.detail)  # same {"error": ...} shape as below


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
