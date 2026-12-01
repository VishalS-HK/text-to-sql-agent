"""Tests for the session store and multi-turn /chat. The agent is faked."""

import pytest
from anthropic.types import TextBlock, ThinkingBlock, ToolUseBlock
from fastapi.testclient import TestClient

from app import agent, sessions
from app.agent import AgentResult
from app.config import get_settings
from app.main import app

client = TestClient(app)


def test_sdk_blocks_are_stored_as_api_dicts():
    messages = [
        {"role": "user", "content": "q"},
        {
            "role": "assistant",
            "content": [
                ThinkingBlock(type="thinking", thinking="hm", signature="sig"),
                TextBlock(type="text", text="Checking."),
                ToolUseBlock(type="tool_use", id="t1", name="list_tables", input={}),
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "[]"}],
        },
    ]
    sessions.save_turn("s1", 0, "q", messages, {"answer": "a"})

    stored = sessions.load_session("s1")
    assert stored.turn_count == 1
    assert stored.messages[1]["content"] == [
        {"type": "thinking", "thinking": "hm", "signature": "sig"},  # signature kept
        {"type": "text", "text": "Checking."},  # unset fields (citations) left out
        {"type": "tool_use", "id": "t1", "name": "list_tables", "input": {}},
    ]
    assert stored.messages[2] == messages[2]


def test_same_turn_saved_twice_is_a_conflict():
    sessions.save_turn("s1", 0, "q", [], {})
    with pytest.raises(sessions.SessionConflict):
        sessions.save_turn("s1", 0, "q again", [{"role": "user", "content": "lost"}], {})
    assert sessions.load_session("s1").messages == []  # the losing write rolled back


def test_unknown_session():
    assert sessions.load_session("nope") is None
    assert sessions.list_turns("nope") is None


class FakeAgent:
    """Answers every question, appending it to the history like the real agent."""

    def __init__(self, monkeypatch):
        self.histories = []
        monkeypatch.setattr(agent, "run_agent", self)

    def __call__(self, question, history=None, **kwargs):
        self.histories.append(history)
        messages = [
            *history,
            {"role": "user", "content": question},
            {"role": "assistant", "content": [TextBlock(type="text", text=f"re: {question}")]},
        ]
        return AgentResult(status="answered", answer=f"re: {question}", messages=messages)


def ask(question, session_id=None):
    response = client.post("/chat", json={"question": question, "session_id": session_id})
    return response.status_code, response.json()


def test_follow_up_gets_earlier_history(monkeypatch):
    fake = FakeAgent(monkeypatch)
    _, first = ask("top customers by payments")
    status, second = ask("now only for 2022", first["session_id"])

    assert status == 200
    assert second["session_id"] == first["session_id"]
    assert fake.histories[0] == []
    assert fake.histories[1] == [
        {"role": "user", "content": "top customers by payments"},
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "re: top customers by payments"}],
        },
    ]

    turns = client.get(f"/sessions/{first['session_id']}").json()
    assert [t["question"] for t in turns] == ["top customers by payments", "now only for 2022"]
    assert turns[1]["response"]["answer"] == "re: now only for 2022"


def test_new_conversations_get_different_sessions(monkeypatch):
    FakeAgent(monkeypatch)
    assert ask("a")[1]["session_id"] != ask("b")[1]["session_id"]


def test_unknown_session_is_404(monkeypatch):
    fake = FakeAgent(monkeypatch)
    assert ask("q", "does-not-exist") == (
        404,
        {"error": "Unknown session_id. Omit it to start a new session."},
    )
    assert fake.histories == []  # no Claude call
    assert client.get("/sessions/does-not-exist").status_code == 404


def test_full_session_is_409(monkeypatch):
    FakeAgent(monkeypatch)
    monkeypatch.setattr(get_settings(), "max_session_turns", 2)
    _, first = ask("1")
    assert ask("2", first["session_id"])[0] == 200
    assert ask("3", first["session_id"])[0] == 409


def test_failed_follow_up_leaves_session_unchanged(monkeypatch):
    FakeAgent(monkeypatch)
    _, first = ask("q")

    def broken(question, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(agent, "run_agent", broken)
    with pytest.raises(RuntimeError):
        ask("follow-up", first["session_id"])
    assert sessions.load_session(first["session_id"]).turn_count == 1
