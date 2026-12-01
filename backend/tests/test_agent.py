"""Tests for the agent loop with a scripted fake Claude. Tools run against real Pagila."""

from types import SimpleNamespace

import pytest

from app.agent import iter_agent, run_agent
from app.config import get_settings
from app.schema import TableSummary

TABLES = [TableSummary(name="category", kind="table")]


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool(name, tool_id="toolu_1", **tool_input):
    return SimpleNamespace(type="tool_use", id=tool_id, name=name, input=tool_input)


def reply(*blocks, stop_reason=None):
    if stop_reason is None:
        uses_tools = any(b.type == "tool_use" for b in blocks)
        stop_reason = "tool_use" if uses_tools else "end_turn"
    usage = SimpleNamespace(
        input_tokens=10, output_tokens=5, cache_read_input_tokens=100, cache_creation_input_tokens=0
    )
    # Every real reply from Haiku 5.5 may start with a thinking block.
    content = [SimpleNamespace(type="thinking", thinking=""), *blocks]
    return SimpleNamespace(stop_reason=stop_reason, content=content, usage=usage)


class ScriptedClient:
    """Returns the given replies in order and records each request."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        # Copy the list: the loop keeps appending to the same one.
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.replies.pop(0)


def agent(client, question="q", history=None):
    return run_agent(question, history=history, client=client, tables=TABLES)


def test_tool_then_answer():
    client = ScriptedClient(
        reply(tool("run_sql", sql="SELECT count(*) FROM category")),
        reply(text("There are 16 categories.")),
    )
    result = agent(client)
    assert result.status == "answered"
    assert result.answer == "There are 16 categories."
    assert result.sql == "SELECT count(*) FROM category"
    assert result.steps == 2
    assert (result.input_tokens, result.output_tokens, result.cache_read_tokens) == (20, 10, 200)

    # The second request carried the tool result back, linked by tool_use_id.
    tool_message = client.requests[1]["messages"][-1]
    assert tool_message["role"] == "user"
    [block] = tool_message["content"]
    assert block["tool_use_id"] == "toolu_1"
    assert '"rows":[[16]]' in block["content"]


def test_parallel_tool_calls_answered_in_one_message():
    client = ScriptedClient(
        reply(
            tool("describe_table", "toolu_a", table_name="film"),
            tool("describe_table", "toolu_b", table_name="category"),
        ),
        reply(text("done")),
    )
    result = agent(client)
    tool_message = client.requests[1]["messages"][-1]
    assert [b["tool_use_id"] for b in tool_message["content"]] == ["toolu_a", "toolu_b"]
    assert [c.name for c in result.tool_calls] == ["describe_table", "describe_table"]


def test_self_correction_after_sql_error():
    client = ScriptedClient(
        reply(tool("run_sql", "toolu_1", sql="SELECT nam FROM category LIMIT 1")),
        reply(tool("run_sql", "toolu_2", sql="SELECT name FROM category LIMIT 1")),
        reply(text("Action")),
    )
    result = agent(client)
    assert result.status == "answered"
    assert [c.is_error for c in result.tool_calls] == [True, False]
    assert result.sql == "SELECT name FROM category LIMIT 1"  # the failed query isn't kept

    error_block = client.requests[1]["messages"][-1]["content"][0]
    assert error_block["is_error"] is True
    assert "category.name" in error_block["content"]  # Postgres's HINT reached Claude


def test_stops_at_step_limit():
    steps = get_settings().max_agent_steps
    client = ScriptedClient(*[reply(tool("list_tables")) for _ in range(steps + 5)])
    result = agent(client)
    assert result.status == "step_limit"
    assert result.steps == steps
    assert len(client.requests) == steps  # no call past the limit
    assert "step limit" in result.answer


def test_clarifying_question_ends_the_turn():
    client = ScriptedClient(reply(text("By total payments or by number of rentals?")))
    result = agent(client, "who are our best customers?")
    assert result.status == "answered"
    assert result.answer.endswith("?")
    assert result.tool_calls == [] and result.sql is None and result.steps == 1


def test_history_is_continued_for_follow_ups():
    first = agent(ScriptedClient(reply(text("Which metric?"))), "best customers?")
    client = ScriptedClient(reply(text("ok")))
    agent(client, "by rentals", history=first.messages)
    sent = client.requests[0]["messages"]
    assert sent[0] == {"role": "user", "content": "best customers?"}
    assert sent[-1] == {"role": "user", "content": "by rentals"}


@pytest.mark.parametrize(
    ("stop_reason", "status"), [("refusal", "refused"), ("max_tokens", "max_tokens")]
)
def test_unusable_stops(stop_reason, status):
    result = agent(ScriptedClient(reply(text(""), stop_reason=stop_reason)))
    assert result.status == status
    assert result.answer.startswith("Sorry")


def test_request_shape():
    client = ScriptedClient(reply(text("hi")))
    agent(client)
    request = client.requests[0]
    assert [t["name"] for t in request["tools"]] == ["list_tables", "describe_table", "run_sql"]
    assert request["cache_control"] == {"type": "ephemeral"}
    assert "- category (table)" in request["system"]
    assert "clarifying question" in request["system"]


@pytest.mark.parametrize(
    ("replies", "status"),
    [
        ([reply(tool("list_tables"))] * 20, "step_limit"),  # history ended on tool results
        ([reply(tool("list_tables"), stop_reason="max_tokens")], "max_tokens"),  # cut-off tool_use
    ],
)
def test_stopped_turn_leaves_history_ready_for_a_follow_up(replies, status):
    result = agent(ScriptedClient(*replies))
    assert result.status == status
    last = result.messages[-1]
    assert last == {"role": "assistant", "content": result.answer}
    # No tool_use is left without its tool_result.
    uses = [
        b.id
        for m in result.messages
        if m["role"] == "assistant" and isinstance(m["content"], list)
        for b in m["content"]
        if b.type == "tool_use"
    ]
    results = [
        b["tool_use_id"]
        for m in result.messages
        if m["role"] == "user" and isinstance(m["content"], list)
        for b in m["content"]
    ]
    assert uses == results


def test_iter_agent_yields_steps_in_order():
    client = ScriptedClient(
        reply(
            tool("describe_table", "toolu_a", table_name="category"),
            tool("run_sql", "toolu_b", sql="SELECT FROM nowhere"),
        ),
        reply(text("done")),
    )
    events = list(iter_agent("q", client=client, tables=TABLES))
    assert [e.type for e in events] == [
        "step", "tool_call", "tool_result", "tool_call", "tool_result", "step", "done",
    ]  # fmt: skip
    assert [e.step for e in events if e.type == "step"] == [1, 2]
    call, result = events[3], events[4]
    assert (call.id, call.name, call.input) == (
        "toolu_b",
        "run_sql",
        {"sql": "SELECT FROM nowhere"},
    )
    assert (result.id, result.is_error) == ("toolu_b", True)  # pairs with its call by id
    assert events[-1].result.answer == "done"


def test_turn_records_retries_cost_and_duration():
    client = ScriptedClient(
        reply(tool("run_sql", sql="SELECT nope FROM category")),  # fails: no such column
        reply(tool("run_sql", sql="SELECT count(*) FROM category")),
        reply(text("16.")),
    )
    result = agent(client)
    assert result.retries == 1
    assert result.cost_usd > 0
    assert result.duration_ms >= 0
