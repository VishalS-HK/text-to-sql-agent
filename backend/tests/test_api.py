"""Tests for the HTTP API. The agent is faked; the database is the real Pagila."""

import json

import httpx
import pytest
from anthropic import APIConnectionError, AuthenticationError, RateLimitError
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import agent, db, logs
from app.agent import (
    AgentResult,
    StepStarted,
    ToolCall,
    ToolFinished,
    ToolStarted,
    TurnDone,
)
from app.config import get_settings
from app.main import app

client = TestClient(app)


def fake_agent(monkeypatch, result=None, error=None):
    """Replace run_agent; return the list of questions it was called with."""
    calls = []

    def run_agent(question, **kwargs):
        calls.append(question)
        if error:
            raise error
        return result

    monkeypatch.setattr(agent, "run_agent", run_agent)
    return calls


def api_error(cls, status):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx.Response(status, request=request), body=None)


def test_health_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["database"] is True


def test_health_db_down(monkeypatch):
    def ping():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(db, "ping", ping)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": False, "version": "0.1.0"}


def test_chat_returns_answer_sql_and_rows(monkeypatch):
    sql = "SELECT name FROM category ORDER BY name LIMIT 2"
    calls = fake_agent(
        monkeypatch,
        AgentResult(
            status="answered",
            answer="Action and Animation.",
            sql=sql,
            tool_calls=[ToolCall(name="run_sql", input={"sql": sql}, is_error=False)],
            steps=2,
            output_tokens=42,
            messages=[{"role": "user", "content": "q"}],  # stored, never returned
        ),
    )
    response = client.post("/chat", json={"question": "  first two categories?  "})

    assert response.status_code == 200
    body = response.json()
    assert calls == ["first two categories?"]  # whitespace stripped
    assert body["answer"] == "Action and Animation."
    assert body["sql"] == sql
    assert body["result"]["columns"] == ["name"]
    assert body["result"]["rows"] == [["Action"], ["Animation"]]
    assert body["tool_calls"][0]["name"] == "run_sql"
    assert body["usage"]["steps"] == 2
    assert body["usage"]["output_tokens"] == 42
    assert "messages" not in body


def test_chat_without_sql_has_no_result(monkeypatch):
    fake_agent(monkeypatch, AgentResult(status="answered", answer="By rentals or revenue?"))
    body = client.post("/chat", json={"question": "best store?"}).json()
    assert body["sql"] is None
    assert body["result"] is None


@pytest.mark.parametrize(
    "payload", [{}, {"question": ""}, {"question": "   "}, {"question": "x" * 2001}]
)
def test_chat_rejects_bad_input(monkeypatch, payload):
    calls = fake_agent(monkeypatch)
    assert client.post("/chat", json=payload).status_code == 422
    assert calls == []  # rejected before any Claude call


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (api_error(AuthenticationError, 401), 503),
        (api_error(RateLimitError, 429), 503),
        (APIConnectionError(request=httpx.Request("POST", "https://x")), 502),
        (OperationalError("SELECT 1", {}, Exception("secret-host:5433 refused")), 503),
    ],
)
def test_chat_upstream_failures(monkeypatch, error, status):
    fake_agent(monkeypatch, error=error)
    response = client.post("/chat", json={"question": "anything"})
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert "secret-host" not in response.text  # internal details stay in the logs


def test_cors_allows_frontend_origin():
    response = client.options(
        "/chat",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def fake_stream(monkeypatch, *events, error=None):
    """Replace iter_agent with one that yields `events`, then raises `error` if given."""

    def iter_agent(question, **kwargs):
        yield from events
        if error:
            raise error

    monkeypatch.setattr(agent, "iter_agent", iter_agent)


def read_sse(response):
    """Parse an SSE body into a list of (event, data) pairs."""
    events = []
    for frame in response.text.strip().split("\n\n"):
        name, data = frame.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def test_chat_stream_sends_steps_then_final(monkeypatch):
    sql = "SELECT name FROM category ORDER BY name LIMIT 2"
    done = AgentResult(
        status="answered",
        answer="Action and Animation.",
        sql=sql,
        messages=[{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}],
    )
    fake_stream(
        monkeypatch,
        StepStarted(step=1),
        ToolStarted(id="t1", name="run_sql", input={"sql": sql}),
        ToolFinished(id="t1", name="run_sql", is_error=False),
        StepStarted(step=2),
        TurnDone(result=done),
    )
    response = client.post("/chat/stream", json={"question": "first two categories?"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = read_sse(response)
    assert [name for name, _ in events] == ["step", "tool_call", "tool_result", "step", "final"]
    assert events[1][1] == {
        "type": "tool_call",
        "id": "t1",
        "name": "run_sql",
        "input": {"sql": sql},
    }
    final = events[-1][1]
    assert final["answer"] == "Action and Animation."
    assert final["result"]["rows"] == [["Action"], ["Animation"]]  # same body as /chat
    assert "messages" not in final

    # The turn was saved, so a follow-up continues it.
    [turn] = client.get(f"/sessions/{final['session_id']}").json()
    assert turn["question"] == "first two categories?"


def test_chat_stream_error_mid_stream_ends_with_error_event(monkeypatch):
    fake_stream(monkeypatch, StepStarted(step=1), error=api_error(RateLimitError, 429))
    response = client.post("/chat/stream", json={"question": "anything"})

    assert response.status_code == 200  # already sent before the failure
    events = read_sse(response)
    assert [name for name, _ in events] == ["step", "error"]
    assert events[-1][1] == {
        "error": "Claude is rate-limiting this server. Try again shortly.",
        "status": 503,
    }


def test_chat_stream_unknown_session_is_a_plain_404(monkeypatch):
    fake_stream(monkeypatch)
    response = client.post("/chat/stream", json={"question": "q", "session_id": "nope"})
    assert response.status_code == 404
    assert set(response.json()) == {"error"}


def test_request_id_is_created_and_returned():
    first = client.get("/health").headers["x-request-id"]
    second = client.get("/health").headers["x-request-id"]
    assert len(first) == 32
    assert first != second


@pytest.mark.parametrize(
    ("sent", "kept"), [("trace-abc_123", True), ("bad id\nwith newline", False), ("x" * 65, False)]
)
def test_request_id_from_caller_kept_only_if_safe(sent, kept):
    returned = client.get("/health", headers={"X-Request-ID": sent}).headers["x-request-id"]
    assert (returned == sent) is kept


def test_request_id_reaches_the_stream_and_turn_log(monkeypatch, caplog):
    seen = []

    def iter_agent(question, **kwargs):
        seen.append(logs.request_id.get())  # runs in a worker thread
        yield TurnDone(
            result=AgentResult(status="answered", answer="ok", retries=2, cost_usd=0.0012)
        )

    monkeypatch.setattr(agent, "iter_agent", iter_agent)
    with caplog.at_level("INFO", logger="app"):
        response = client.post(
            "/chat/stream", json={"question": "q"}, headers={"X-Request-ID": "req-1"}
        )

    assert seen == ["req-1"]
    [turn_log] = [r for r in caplog.records if r.getMessage() == "turn finished"]
    assert turn_log.request_id == "req-1"
    assert turn_log.fields["retries"] == 2
    assert turn_log.fields["cost_usd"] == 0.0012
    # Cost stays server-side: it is logged, never sent to the client.
    final = read_sse(response)[-1][1]
    assert "cost_usd" not in final["usage"]
    assert "cost_usd" not in response.text


def test_sql_run_returns_rows():
    response = client.post("/sql/run", json={"sql": "SELECT name FROM category ORDER BY name"})
    assert response.status_code == 200
    body = response.json()
    assert body["columns"] == ["name"]
    assert body["rows"][:2] == [["Action"], ["Animation"]]
    assert body["row_count"] == 16
    assert body["error"] is None
    assert "LIMIT" in body["sql"]  # the guard's version is what ran, and is returned


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM payment",
        "SELECT 1; DROP TABLE film",
        "SELECT pg_sleep(10)",
    ],
)
def test_sql_run_rejects_unsafe_sql_as_data(sql):
    # Same guard as the agent: a 200 with the reason, so the user can fix the query.
    response = client.post("/sql/run", json={"sql": sql})
    assert response.status_code == 200
    body = response.json()
    assert body["error_kind"] == "rejected"
    assert body["rows"] == []


def test_sql_run_uses_the_same_timeout(monkeypatch):
    monkeypatch.setattr(get_settings(), "sql_timeout_ms", 200)
    response = client.post("/sql/run", json={"sql": "SELECT count(*) FROM rental a, rental b"})
    assert response.status_code == 200
    assert response.json()["error_kind"] == "timeout"


def test_sql_run_database_error_is_data():
    response = client.post("/sql/run", json={"sql": "SELECT titel FROM film"})
    assert response.status_code == 200
    body = response.json()
    assert body["error_kind"] == "database"
    assert "titel" in body["error"]


@pytest.mark.parametrize("payload", [{}, {"sql": "   "}, {"sql": "SELECT 1 " + "x" * 10_000}])
def test_sql_run_rejects_bad_input(payload):
    assert client.post("/sql/run", json=payload).status_code == 422


def test_sql_run_saves_nothing(sessions_db):
    client.post("/sql/run", json={"sql": "SELECT 1"})
    assert not sessions_db.exists()  # no session store touched: re-runs are a scratchpad
