"""Tests for the HTTP API. The agent is faked; the database is the real Pagila."""

import httpx
import pytest
from anthropic import APIConnectionError, AuthenticationError, RateLimitError
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import agent, db
from app.agent import AgentResult, ToolCall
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
            messages=[object()],  # not JSON-serializable: must not leak into the response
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
