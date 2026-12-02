"""HTTP API: the agent behind FastAPI.

uv run fastapi dev app/main.py     # http://localhost:8000/docs for the interactive docs

Endpoints:
- GET  /health  is the process up, and can it reach the database?
- POST /chat    one question in, the agent's answer, SQL and result rows out.
                Send back the returned session_id to ask a follow-up.
- POST /chat/stream  the same turn as Server-Sent Events: step, tool_call and
                tool_result events while the agent works, then one final event with
                the same body /chat returns, or one error event.
- GET  /sessions/{id}  the questions and answers of one session, in order.
- POST /sql/run  run SQL the user edited, through the same guard and limits as the
                agent's queries. No Claude call, and nothing is saved to a session:
                a re-run is a scratchpad, so the agent's history stays its own.

Limits: /chat, /chat/stream and /sql/run answer 429 with Retry-After when a client
goes over its per-minute rate, or the day's question cap is used up (see limits.py).

Errors: FastAPI already returns 422 for a malformed request body. The handlers below
turn failures of the services we depend on into short JSON errors (502/503) instead
of a 500 with a stack trace, and never echo internal details such as the DB URL.
A stream has already sent its 200 when the agent starts, so failures after that
arrive as an error event with the same message and the status /chat would have used.
"""

import json
import logging
import re
import time
import uuid
from collections.abc import Iterator
from typing import Annotated

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__, agent, db, limits, logs, sessions
from app.agent import AgentResult, Status, ToolCall, TurnDone
from app.config import get_settings
from app.executor import QueryResult, run_sql

log = logging.getLogger(__name__)

settings = get_settings()
logs.configure_logging(settings.log_format, settings.log_level)

app = FastAPI(title="Text-to-SQL Agent", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],  # so the frontend can show it in error reports
)

# A caller's own ID is kept only if it looks like an ID: it ends up in every log line.
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Tag the request with an ID for every log line, and log one line when it ends."""
    rid = request.headers.get("x-request-id", "")
    if not _VALID_REQUEST_ID.fullmatch(rid):
        rid = uuid.uuid4().hex
    logs.request_id.set(rid)  # seen by the endpoint, its threads, and a stream
    started = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    # For /chat/stream this is the time to the first byte; the turn line has the total.
    fields = {
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "duration_ms": round((time.monotonic() - started) * 1000),
    }
    log.info("request", extra={"fields": fields})
    return response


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


class SqlRunRequest(BaseModel):
    # Only the size is checked here; whether it is safe to run is the guard's job.
    sql: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=settings.max_sql_chars),
    ]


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
@app.post("/chat", dependencies=[Depends(limits.limit_chat)])
def chat(request: ChatRequest) -> ChatResponse:
    session = _open_session(request)
    turn = agent.run_agent(request.question, history=session.messages)
    return _finish_turn(request, session, turn)


@app.post(
    "/chat/stream",
    response_class=StreamingResponse,
    dependencies=[Depends(limits.limit_chat)],
)
def chat_stream(request: ChatRequest) -> StreamingResponse:
    # Checked before streaming starts, so a bad session_id is still a plain 404/409.
    session = _open_session(request)
    return StreamingResponse(
        _stream_turn(request, session),
        media_type="text/event-stream",
        # Tell proxies (e.g. nginx) not to buffer, or events arrive all at once.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _stream_turn(request: ChatRequest, session: sessions.Session) -> Iterator[str]:
    # A sync generator: Starlette pulls each item in a worker thread, so the blocking
    # Claude and database calls don't stall the event loop, as with /chat.
    try:
        for event in agent.iter_agent(request.question, history=session.messages):
            if isinstance(event, TurnDone):
                # Never stream the raw history: send what /chat would have returned.
                response = _finish_turn(request, session, event.result)
                yield _sse("final", response.model_dump(mode="json"))
            else:
                yield _sse(event.type, event.model_dump(mode="json"))
    except Exception as exc:  # the stream must end with an event, whatever happened
        status, message = _error_for(exc)
        yield _sse("error", {"error": message, "status": status})


def _sse(event: str, data: dict) -> str:
    """One Server-Sent Event frame. JSON has no raw newlines, so one data line is enough."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _open_session(request: ChatRequest) -> sessions.Session:
    if request.session_id is None:
        return sessions.Session(id=uuid.uuid4().hex, turn_count=0, messages=[])
    session = sessions.load_session(request.session_id)
    if session is None:
        raise HTTPException(404, "Unknown session_id. Omit it to start a new session.")
    if session.turn_count >= settings.max_session_turns:
        raise HTTPException(409, "This session is full. Start a new one.")
    return session


def _finish_turn(
    request: ChatRequest, session: sessions.Session, turn: AgentResult
) -> ChatResponse:
    """Build the client's response for a finished turn and save it to the session."""
    _log_turn(session, turn)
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


def _log_turn(session: sessions.Session, turn: AgentResult) -> None:
    """One line per answered turn: what it cost and how hard it was. Server-side only."""
    fields = {
        "session_id": session.id,
        "turn": session.turn_count,
        "status": turn.status,
        "steps": turn.steps,
        "retries": turn.retries,
        "duration_ms": turn.duration_ms,
        "input_tokens": turn.input_tokens,
        "cache_read_tokens": turn.cache_read_tokens,
        "cache_write_tokens": turn.cache_write_tokens,
        "output_tokens": turn.output_tokens,
        "cost_usd": None if turn.cost_usd is None else round(turn.cost_usd, 6),
    }
    log.info("turn finished", extra={"fields": fields})


@app.get("/sessions/{session_id}")
def get_session(session_id: str) -> list[sessions.Turn]:
    turns = sessions.list_turns(session_id)
    if turns is None:
        raise HTTPException(404, "Unknown session_id.")
    return turns


@app.post("/sql/run", dependencies=[Depends(limits.limit_sql_run)])
def sql_run(request: SqlRunRequest) -> QueryResult:
    """Run edited SQL. A rejected or failed query is a 200 with `error` set, as for
    the agent: the client shows the message next to the SQL the user can fix."""
    result = run_sql(request.sql)
    fields = {
        "error_kind": result.error_kind,
        "row_count": result.row_count,
        "elapsed_ms": result.elapsed_ms,
    }
    log.info("sql run", extra={"fields": fields})  # never the SQL itself: it's user input
    return result


def _error(status_code: int, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code, headers=headers)


# Registered on Starlette's class so unknown routes (404) get the same shape too.
@app.exception_handler(StarletteHTTPException)
def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Same {"error": ...} shape as below; keeps headers such as a 429's Retry-After.
    return _error(exc.status_code, exc.detail, exc.headers)


@app.exception_handler(anthropic.APIError)
@app.exception_handler(SQLAlchemyError)
def _upstream_error(request: Request, exc: Exception) -> JSONResponse:
    return _error(*_error_for(exc))


def _error_for(exc: Exception) -> tuple[int, str]:
    """The status and safe message for a failure; details go to the log only.

    Shared by the exception handlers and the stream, so both say the same thing.
    """
    if isinstance(exc, StarletteHTTPException):
        return exc.status_code, exc.detail
    if isinstance(exc, anthropic.APIError):
        log.error("Claude API call failed", exc_info=exc)
        if isinstance(exc, anthropic.AuthenticationError):
            # Our misconfiguration, not the caller's: say so without leaking the key.
            return 503, "The server's Claude API key is missing or invalid."
        if isinstance(exc, anthropic.RateLimitError):
            return 503, "Claude is rate-limiting this server. Try again shortly."
        return 502, "The call to Claude failed. Try again."
    if isinstance(exc, SQLAlchemyError):
        # Query errors never get here (run_sql returns them as data). This is the DB
        # being unreachable, e.g. while list_tables() builds the system prompt.
        log.error("database unavailable", exc_info=exc)
        return 503, "The database is unavailable. Try again shortly."
    log.error("unexpected error", exc_info=exc)  # only reachable from the stream
    return 500, "Something went wrong. Try again."
