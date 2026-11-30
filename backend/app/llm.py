"""Claude calls: one question in, one SQL query out. No tools yet.

This is the simplest way to use the Messages API: a system prompt, one user message,
one reply. It is deliberately limited. The prompt lists table *names* only, so the
model has to guess column names and sometimes guesses wrong. That gap is what the
agent loop in PR 7 fixes: it gives the model `describe_table` to look columns up and
`run_sql` errors to learn from.
"""

import re
from functools import lru_cache

import anthropic
from pydantic import BaseModel

from app.config import get_settings
from app.schema import TableSummary, list_tables

SYSTEM_PROMPT = """\
You write PostgreSQL queries for the Pagila database, a DVD rental store.

Tables and views you can query:
{tables}

Rules:
- Write exactly one read-only query: SELECT, or WITH ... SELECT.
- Use only the tables above. Columns usually follow the pattern <table>_id for keys.
- Reply with the query in a ```sql code block and nothing else.
"""

# Matches the body of a ```sql ... ``` (or plain ```) block.
_SQL_BLOCK = re.compile(r"```(?:sql)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


class LLMError(RuntimeError):
    """Claude answered, but not with something we can use."""


class SQLDraft(BaseModel):
    sql: str
    input_tokens: int
    output_tokens: int  # includes thinking tokens


@lru_cache
def get_client() -> anthropic.Anthropic:
    # pydantic-settings reads .env into Settings but not into os.environ, so pass the
    # key on. If it is None, the SDK falls back to ANTHROPIC_API_KEY in the environment.
    return anthropic.Anthropic(api_key=get_settings().anthropic_api_key)


def build_system_prompt(tables: list[TableSummary]) -> str:
    lines = "\n".join(f"- {t.name} ({t.kind})" for t in tables)
    return SYSTEM_PROMPT.format(tables=lines)


def generate_sql(
    question: str,
    client: anthropic.Anthropic | None = None,
    tables: list[TableSummary] | None = None,
) -> SQLDraft:
    """Ask Claude for one SQL query that answers `question`.

    `client` and `tables` can be passed in so tests run without the API or database.
    API errors (bad key, rate limit, network) are raised as the SDK's own exceptions.
    """
    settings = get_settings()
    client = client or get_client()
    tables = tables if tables is not None else list_tables()

    response = client.messages.create(
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
        output_config={"effort": settings.llm_effort},
        system=build_system_prompt(tables),
        messages=[{"role": "user", "content": question}],
    )

    if response.stop_reason == "refusal":
        raise LLMError("Claude declined to answer this question.")
    if response.stop_reason == "max_tokens":
        raise LLMError("Claude ran out of tokens before finishing; raise llm_max_tokens.")

    # The reply may start with thinking blocks, so pick text blocks by type, never
    # by position (response.content[0] can be a thinking block).
    text = "".join(block.text for block in response.content if block.type == "text")
    return SQLDraft(
        sql=extract_sql(text),
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )


def extract_sql(text: str) -> str:
    """Pull the query out of the reply: the first code block, else the whole text."""
    match = _SQL_BLOCK.search(text)
    sql = (match.group(1) if match else text).strip()
    if not sql:
        raise LLMError("Claude's reply contained no SQL.")
    return sql
