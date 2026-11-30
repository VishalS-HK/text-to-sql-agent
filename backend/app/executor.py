"""SQL executor: run model-written SQL safely and return the result as data.

`run_sql` becomes the agent's `run_sql` tool. It never raises for a bad query.
Rejected SQL, timeouts and database errors all come back as a `QueryResult` with
`error` set. In the agent loop (PR 7), that message goes back to the model as a tool
result, so it can read "column "titel" does not exist" and fix its own query.

Safety layers, outermost first:
1. `guard_sql` (sqlglot): one read-only SELECT, with a row limit added.
2. This transaction: `SET TRANSACTION READ ONLY` and a per-query `statement_timeout`.
3. The `agent_ro` role: read-only grants and its own timeout, enforced by Postgres.
"""

import time
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.db import get_engine
from app.jsonable import to_jsonable
from app.sql_guard import SQLGuardError, guard_sql

ErrorKind = Literal["rejected", "timeout", "database"]

_QUERY_CANCELED = "57014"  # Postgres SQLSTATE when statement_timeout stops a query


class QueryResult(BaseModel):
    sql: str  # the SQL that actually ran (after the guard), or the input if rejected
    columns: list[str] = []
    rows: list[list[Any]] = []  # lists, not dicts: column names aren't repeated per row
    row_count: int = 0
    truncated: bool = False  # True when there were more rows than max_rows
    elapsed_ms: int = 0
    error: str | None = None
    error_kind: ErrorKind | None = None


def run_sql(sql: str, max_rows: int | None = None, timeout_ms: int | None = None) -> QueryResult:
    """Check `sql` with the guard, run it read-only, and return rows or an error."""
    settings = get_settings()
    max_rows = max_rows or settings.sql_max_rows
    timeout_ms = timeout_ms or settings.sql_timeout_ms

    try:
        # Ask for one extra row: if it comes back, we know the result was cut off.
        safe_sql = guard_sql(sql, max_rows=max_rows + 1)
    except SQLGuardError as e:
        return QueryResult(sql=sql, error=str(e), error_kind="rejected")

    started = time.perf_counter()
    try:
        with get_engine().connect() as conn:
            # Must be the first statement of the transaction.
            conn.execute(text("SET TRANSACTION READ ONLY"))
            # SET can't take bind parameters; set_config(..., true) is the same as
            # SET LOCAL, so the timeout ends with this transaction.
            conn.execute(
                text("SELECT set_config('statement_timeout', :ms, true)"),
                {"ms": str(timeout_ms)},
            )
            # exec_driver_sql skips SQLAlchemy's parsing (text() would read ':word' in
            # a string literal as a bind parameter). psycopg still treats '%' as a
            # placeholder marker, so a literal % (as in LIKE 'A%') is written as %%.
            result = conn.exec_driver_sql(safe_sql.replace("%", "%%"))
            columns = list(result.keys())
            raw_rows = result.fetchmany(max_rows + 1)
            # Leaving the block rolls back: nothing was written, but it ends cleanly.
    except DBAPIError as e:
        return QueryResult(
            sql=safe_sql,
            elapsed_ms=_ms_since(started),
            **_describe_db_error(e, timeout_ms),
        )

    rows = [[to_jsonable(v) for v in row] for row in raw_rows[:max_rows]]
    return QueryResult(
        sql=safe_sql,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=len(raw_rows) > max_rows,
        elapsed_ms=_ms_since(started),
    )


def _describe_db_error(e: DBAPIError, timeout_ms: int) -> dict[str, Any]:
    if getattr(e.orig, "sqlstate", None) == _QUERY_CANCELED:
        return {
            "error": f"The query took longer than {timeout_ms} ms and was cancelled. "
            "Make it cheaper: filter earlier, aggregate, or avoid large cross joins.",
            "error_kind": "timeout",
        }
    # psycopg's message includes Postgres's LINE/HINT lines (for example "Perhaps you
    # meant to reference the column ..."), which help the model most, so keep them.
    return {"error": str(e.orig).strip(), "error_kind": "database"}


def _ms_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
