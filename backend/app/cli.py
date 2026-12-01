"""Ask one question from the terminal and see the agent's steps, answer, SQL and rows.

uv run python -m app.cli "top 5 customers by total payments"
uv run python -m app.cli --single-shot "..."   # PR 6 version: one call, no tools
"""

import argparse
import json
import sys

import anthropic

from app.agent import run_agent
from app.executor import QueryResult, run_sql
from app.llm import LLMError, generate_sql

MAX_CELL_CHARS = 40


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask a question about the Pagila data.")
    parser.add_argument("question", help="a question about the Pagila DVD rental data")
    parser.add_argument(
        "--single-shot",
        action="store_true",
        help="one Claude call, no tools (the PR 6 version), to compare with the agent",
    )
    args = parser.parse_args(argv)

    try:
        if args.single_shot:
            return _single_shot(args.question)
        return _agent(args.question)
    except anthropic.AuthenticationError:
        print("Invalid or missing ANTHROPIC_API_KEY. Set it in .env.", file=sys.stderr)
    except (anthropic.APIError, LLMError) as e:
        print(f"Claude call failed: {e}", file=sys.stderr)
    return 1


def _agent(question: str) -> int:
    result = run_agent(question)
    for call in result.tool_calls:
        mark = "x" if call.is_error else "ok"
        print(f"-> {call.name} {json.dumps(call.input)} [{mark}]")
    print(f"\n{result.answer}\n")
    if result.sql:
        print(f"-- SQL\n{result.sql}\n")
        print(format_table(run_sql(result.sql)), end="\n\n")
    print(
        f"-- {result.status}: {result.steps} steps | input: {result.input_tokens} new, "
        f"{result.cache_write_tokens} cache write, {result.cache_read_tokens} cache read "
        f"| output: {result.output_tokens}"
    )
    return 0 if result.status == "answered" else 1


def _single_shot(question: str) -> int:
    draft = generate_sql(question)
    print(f"-- SQL ({draft.input_tokens} in / {draft.output_tokens} out tokens)")
    print(draft.sql, end="\n\n")

    result = run_sql(draft.sql)
    if result.error:
        print(f"-- {result.error_kind} error\n{result.error}", file=sys.stderr)
        return 1
    print(format_table(result))
    return 0


def format_table(result: QueryResult) -> str:
    """Render rows as a plain-text table with aligned columns."""
    cells = [[_cell(v) for v in row] for row in result.rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(result.columns)]
    lines = [
        " | ".join(c.ljust(w) for c, w in zip(result.columns, widths, strict=True)),
        "-+-".join("-" * w for w in widths),
        *(" | ".join(v.ljust(w) for v, w in zip(r, widths, strict=True)) for r in cells),
    ]
    more = " (more rows were cut off)" if result.truncated else ""
    lines.append(f"({result.row_count} rows, {result.elapsed_ms} ms){more}")
    return "\n".join(line.rstrip() for line in lines)


def _cell(value: object) -> str:
    text = "NULL" if value is None else str(value)
    return text if len(text) <= MAX_CELL_CHARS else text[: MAX_CELL_CHARS - 1] + "…"


if __name__ == "__main__":
    sys.exit(main())
