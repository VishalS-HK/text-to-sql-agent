"""The agent's tools: what Claude may call, and the code that runs each call.

Two halves:
- `TOOLS` is sent to Claude with every request. The name, description and JSON
  schema are all the model knows about a tool, so the descriptions say *when* to use
  each one, not just what it does.
- `run_tool` runs one call Claude asked for and returns text to send back as a
  `tool_result`. It never raises: a failure becomes a result with `is_error=True`,
  so the model reads what went wrong and can try again instead of the loop crashing.
"""

import json
from typing import Any

from pydantic import BaseModel

from app.executor import run_sql
from app.schema import UnknownTableError, describe_table, list_tables

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_tables",
        "description": "List every table and view in the database. Use it only if the "
        "table list in the system prompt is not enough.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "describe_table",
        "description": "Show one table's columns with types, its primary and foreign keys "
        "(how it joins to other tables) and 3 sample rows. Call it for every table you "
        "plan to use before writing SQL, so column names are exact. To look at several "
        "tables, call this tool several times in the same turn.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "description": "Exact name, e.g. 'film'."}
            },
            "required": ["table_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_sql",
        "description": "Run one read-only PostgreSQL query (SELECT or WITH ... SELECT) "
        "and return the columns and rows. At most 100 rows come back; 'truncated' "
        "says if there were more. If it returns an error, read the message (it often "
        "has a HINT), fix the query and try again.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "One SQL query."}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
]


class ToolOutcome(BaseModel):
    content: str  # JSON text sent back to Claude
    is_error: bool = False


def run_tool(name: str, tool_input: dict[str, Any]) -> ToolOutcome:
    """Run the tool Claude named with the input it gave."""
    try:
        if name == "list_tables":
            return _ok([t.model_dump() for t in list_tables()])
        if name == "describe_table":
            return _ok(describe_table(tool_input["table_name"]).model_dump(exclude_none=True))
        if name == "run_sql":
            result = run_sql(tool_input["sql"])
            if result.error:
                return _error(f"{result.error_kind} error: {result.error}", sql=result.sql)
            return _ok(result.model_dump(include={"columns", "rows", "row_count", "truncated"}))
        return _error(f"Unknown tool {name!r}. Available: {', '.join(t['name'] for t in TOOLS)}")
    except UnknownTableError as e:
        return _error(str(e))
    except Exception as e:  # noqa: BLE001 - any failure must reach the model, not crash
        # e.g. the database is down. The type name is enough; no stack trace or secrets.
        return _error(f"The tool failed unexpectedly ({type(e).__name__}). Try again or stop.")


def tool_result_block(tool_use_id: str, outcome: ToolOutcome) -> dict[str, Any]:
    """Wrap an outcome in the `tool_result` content block the Messages API expects."""
    block: dict[str, Any] = {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": outcome.content,
    }
    if outcome.is_error:
        block["is_error"] = True
    return block


def _ok(data: Any) -> ToolOutcome:
    return ToolOutcome(content=_to_json(data))


def _error(message: str, **extra: Any) -> ToolOutcome:
    return ToolOutcome(content=_to_json({"error": message, **extra}), is_error=True)


def _to_json(data: Any) -> str:
    # Compact separators: every character sent back costs input tokens on every later
    # step of the loop. default=str covers any value to_jsonable missed.
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)
