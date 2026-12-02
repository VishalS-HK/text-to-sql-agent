"""Tests for the abuse limits: the limiter on a fake clock, then the 429s over HTTP."""

import pytest
from fastapi.testclient import TestClient

from app import agent
from app.agent import AgentResult
from app.config import get_settings
from app.limits import FixedWindowLimiter
from app.main import app

client = TestClient(app)


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_limiter_allows_up_to_limit_then_says_how_long():
    clock = FakeClock(1000.0)  # 40 s into the window that starts at 960
    limiter = FixedWindowLimiter(60, clock=clock)
    assert [limiter.hit("a", 2) for _ in range(2)] == [None, None]
    assert limiter.hit("a", 2) == pytest.approx(20.0)  # the window ends at 1020
    assert limiter.hit("b", 2) is None  # keys are counted separately


def test_limiter_starts_again_in_the_next_window():
    clock = FakeClock(1000.0)
    limiter = FixedWindowLimiter(60, clock=clock)
    limiter.hit("a", 1)
    assert limiter.hit("a", 1) is not None
    clock.now = 1020.0
    assert limiter.hit("a", 1) is None


def test_limiter_zero_means_no_limit():
    limiter = FixedWindowLimiter(60)
    assert all(limiter.hit("a", 0) is None for _ in range(100))


@pytest.fixture
def answering_agent(monkeypatch):
    """A fake agent that answers without calling Claude; returns its call count."""
    calls = []

    def run_agent(question, **kwargs):
        calls.append(question)
        return AgentResult(status="answered", answer="ok")

    monkeypatch.setattr(agent, "run_agent", run_agent)
    return calls


def test_chat_per_ip_limit_returns_429_before_the_agent_runs(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "chat_per_minute_per_ip", 2)
    for _ in range(2):
        assert client.post("/chat", json={"question": "hi"}).status_code == 200
    response = client.post("/chat", json={"question": "hi"})
    assert response.status_code == 429
    assert "Too many questions" in response.json()["error"]
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert len(answering_agent) == 2  # the third question never reached Claude


def test_stream_shares_the_chat_limit(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "chat_per_minute_per_ip", 1)
    assert client.post("/chat", json={"question": "hi"}).status_code == 200
    # Checked before the stream starts, so it is a plain 429, not an error event.
    assert client.post("/chat/stream", json={"question": "hi"}).status_code == 429


def test_daily_cap_applies_to_everyone(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "daily_chat_cap", 1)
    assert client.post("/chat", json={"question": "hi"}).status_code == 200
    response = client.post("/chat", json={"question": "hi"})
    assert response.status_code == 429
    assert "questions for today" in response.json()["error"]
    assert int(response.headers["Retry-After"]) <= 86400


def test_sql_run_has_its_own_limit(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "sql_runs_per_minute_per_ip", 1)
    monkeypatch.setattr(get_settings(), "chat_per_minute_per_ip", 1)
    assert client.post("/chat", json={"question": "hi"}).status_code == 200
    body = {"sql": "SELECT 1"}
    assert client.post("/sql/run", json=body).status_code == 200  # not used up by /chat
    assert client.post("/sql/run", json=body).status_code == 429


def test_client_ip_header_gives_each_visitor_their_own_limit(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "chat_per_minute_per_ip", 1)
    monkeypatch.setattr(get_settings(), "client_ip_header", "Fly-Client-IP")
    ask = {"json": {"question": "hi"}}
    assert client.post("/chat", headers={"Fly-Client-IP": "1.1.1.1"}, **ask).status_code == 200
    assert client.post("/chat", headers={"Fly-Client-IP": "1.1.1.1"}, **ask).status_code == 429
    assert client.post("/chat", headers={"Fly-Client-IP": "2.2.2.2"}, **ask).status_code == 200


def test_client_ip_header_is_ignored_when_not_configured(monkeypatch, answering_agent):
    monkeypatch.setattr(get_settings(), "chat_per_minute_per_ip", 1)
    ask = {"json": {"question": "hi"}}
    assert client.post("/chat", headers={"Fly-Client-IP": "1.1.1.1"}, **ask).status_code == 200
    # A made-up header must not buy a fresh limit: both count as the same client.
    assert client.post("/chat", headers={"Fly-Client-IP": "2.2.2.2"}, **ask).status_code == 429
