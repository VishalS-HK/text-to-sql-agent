"""The agent loop: Claude picks tools, we run them, until it can answer.

Each step is one Messages API call:
1. Send the conversation so far, plus the tool definitions.
2. If Claude stops with `tool_use`, run every tool it asked for and send all the
   results back in one user message. Go to 1.
3. Any other stop is the end of the turn: a final answer, or a clarifying question.

`max_agent_steps` bounds the number of calls, and so the cost, of one turn.

`iter_agent` runs the loop as a generator of events, so the API can stream each step
to the browser as it happens. `run_agent` drains it for callers that only want the end.
"""

import time
from collections.abc import Iterator
from typing import Any, Literal

import anthropic
from pydantic import BaseModel

from app.config import get_settings
from app.llm import get_client
from app.pricing import call_cost
from app.schema import TableSummary, list_tables
from app.tools import TOOLS, run_tool, tool_result_block

SYSTEM_PROMPT = """\
You answer questions about the Pagila database (a DVD rental store, PostgreSQL) by \
querying it with your tools.

Tables and views:
{tables}

How to work:
- Before writing SQL, call describe_table for each table you need, all in the same \
turn, so column names and joins are exact.
- Get every number from run_sql. Never guess or invent data.
- If run_sql returns an error, read it (it often has a HINT), fix the query and \
retry. After 2 failed fixes for the same problem, stop and explain what went wrong.

The user sees your last query's result as a table, so make it match the question:
- If they ask for a number of rows ("top 3"), return exactly that many. Follow-ups \
keep that number unless the user changes it.
- Identify people and things by name, not only by id.

Ambiguous questions:
- Ask one short clarifying question, without running any query, only when \
reasonable readings would give clearly different results and nothing in the \
conversation decides between them.
- Otherwise pick the most likely reading, answer, and state the assumption in one \
line (e.g. "Ranked by total payments.").

Answer in a few sentences of plain English with the key numbers. The user sees the \
SQL and the full result table separately, so don't repeat them.
"""

Status = Literal["answered", "step_limit", "refused", "max_tokens"]

_STOP_MESSAGES = {
    "step_limit": "Sorry, I couldn't finish within the step limit. Try a simpler or "
    "more specific question.",
    "refused": "Sorry, I can't help with that question.",
    "max_tokens": "Sorry, my answer got too long and was cut off. Try a narrower question.",
}


class ToolCall(BaseModel):
    name: str
    input: dict[str, Any]
    is_error: bool


class AgentResult(BaseModel):
    status: Status
    answer: str
    sql: str | None = None  # the last query that ran without error
    tool_calls: list[ToolCall] = []
    steps: int = 0  # Messages API calls made
    input_tokens: int = 0  # uncached input
    cache_read_tokens: int = 0  # input served from the prompt cache (much cheaper)
    cache_write_tokens: int = 0
    output_tokens: int = 0  # includes thinking
    # For logs and evals only; main.py never sends these to the client.
    cost_usd: float | None = 0.0  # None if the model has no entry in pricing.PRICES
    retries: int = 0  # tool calls that failed, e.g. SQL the model had to fix
    duration_ms: int = 0
    messages: list[Any] = []  # full history, for follow-up questions (PR 9)


# Events yielded by iter_agent, in order: step, then (tool_call, tool_result) per tool
# the model asked for, repeated per step; always ending with exactly one done.
class StepStarted(BaseModel):
    type: Literal["step"] = "step"
    step: int  # 1-based: the Messages API call about to be made


class ToolStarted(BaseModel):
    type: Literal["tool_call"] = "tool_call"
    id: str  # tool_use id, to pair with its ToolFinished
    name: str
    input: dict[str, Any]


class ToolFinished(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    id: str
    name: str
    is_error: bool


class TurnDone(BaseModel):
    type: Literal["done"] = "done"
    result: AgentResult


AgentEvent = StepStarted | ToolStarted | ToolFinished | TurnDone


def build_system_prompt(tables: list[TableSummary]) -> str:
    lines = "\n".join(f"- {t.name} ({t.kind})" for t in tables)
    return SYSTEM_PROMPT.format(tables=lines)


def run_agent(
    question: str,
    history: list[Any] | None = None,
    client: anthropic.Anthropic | None = None,
    tables: list[TableSummary] | None = None,
) -> AgentResult:
    """Answer `question`, continuing the conversation in `history` if given."""
    *_, done = iter_agent(question, history=history, client=client, tables=tables)
    assert isinstance(done, TurnDone)
    return done.result


def iter_agent(
    question: str,
    history: list[Any] | None = None,
    client: anthropic.Anthropic | None = None,
    tables: list[TableSummary] | None = None,
) -> Iterator[AgentEvent]:
    """Like run_agent, but yields each step as it happens. The last event is TurnDone.

    Errors (Claude API, database) are raised from the generator, like from run_agent.
    """
    settings = get_settings()
    client = client or get_client()
    system = build_system_prompt(tables if tables is not None else list_tables())
    messages = [*(history or []), {"role": "user", "content": question}]
    result = AgentResult(status="step_limit", answer=_STOP_MESSAGES["step_limit"])
    started = time.monotonic()

    for step in range(1, settings.max_agent_steps + 1):
        yield StepStarted(step=step)
        response = client.messages.create(
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            output_config={"effort": settings.llm_effort},
            system=system,
            tools=TOOLS,
            messages=messages,
            # Caches everything up to the last message. Each step resends the whole
            # prefix (tools, system, earlier steps), so later steps read it from
            # the cache instead of paying full price for it again.
            cache_control={"type": "ephemeral"},
        )
        _add_usage(result, response.usage, settings.llm_model)
        # Append the full content, thinking blocks included: they must go back unchanged.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            result.status, result.answer = _final(response)
            break

        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            yield ToolStarted(id=block.id, name=block.name, input=block.input)
            outcome = run_tool(block.name, block.input)
            yield ToolFinished(id=block.id, name=block.name, is_error=outcome.is_error)
            result.tool_calls.append(
                ToolCall(name=block.name, input=block.input, is_error=outcome.is_error)
            )
            if block.name == "run_sql" and not outcome.is_error:
                result.sql = block.input["sql"]
            tool_results.append(tool_result_block(block.id, outcome))
        # All results in ONE user message. Splitting them across messages teaches the
        # model to stop making parallel calls.
        messages.append({"role": "user", "content": tool_results})

    if result.status != "answered":
        # Keep the history valid for a follow-up: it must end with an assistant turn,
        # and a cut-off reply may hold a tool_use with no tool_result. Replace it with
        # the stop message the user saw.
        if messages[-1]["role"] == "assistant":
            messages.pop()
        messages.append({"role": "assistant", "content": result.answer})
    result.messages = messages
    result.retries = sum(c.is_error for c in result.tool_calls)
    result.duration_ms = round((time.monotonic() - started) * 1000)
    yield TurnDone(result=result)


def _final(response: Any) -> tuple[Status, str]:
    if response.stop_reason == "refusal":
        return "refused", _STOP_MESSAGES["refused"]
    if response.stop_reason == "max_tokens":
        return "max_tokens", _STOP_MESSAGES["max_tokens"]
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    return "answered", text


def _add_usage(result: AgentResult, usage: Any, model: str) -> None:
    result.steps += 1
    # Priced per call, not from the totals: the long-context rate depends on each
    # call's own prompt size.
    cost = call_cost(model, usage)
    result.cost_usd = None if cost is None or result.cost_usd is None else result.cost_usd + cost
    result.input_tokens += usage.input_tokens
    result.output_tokens += usage.output_tokens
    result.cache_read_tokens += getattr(usage, "cache_read_input_tokens", None) or 0
    result.cache_write_tokens += getattr(usage, "cache_creation_input_tokens", None) or 0
