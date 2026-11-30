"""Schema introspection: what the agent can learn about the database.

These functions become the agent's `list_tables` and `describe_table` tools. Letting
the model look up only the tables a question needs keeps prompts small, and showing
real column names, joins and sample values is what makes its SQL correct.
"""

import datetime as dt
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import inspect, text

from app.db import get_engine

SAMPLE_ROWS = 3
MAX_VALUE_CHARS = 80  # long text (e.g. film descriptions) is shortened in samples
SKIPPED_SAMPLE_TYPES = ("TSVECTOR", "BYTEA")  # unreadable in a prompt, so not sampled


class TableSummary(BaseModel):
    name: str
    kind: Literal["table", "view"]


class Column(BaseModel):
    name: str
    type: str
    nullable: bool
    allowed_values: list[str] | None = None  # filled for enum columns


class ForeignKey(BaseModel):
    columns: list[str]
    references_table: str
    references_columns: list[str]


class TableDescription(BaseModel):
    name: str
    kind: Literal["table", "view"]
    columns: list[Column]
    primary_key: list[str]
    foreign_keys: list[ForeignKey]
    sample_rows: list[dict[str, Any]]


class UnknownTableError(ValueError):
    """Raised for a table name that is not in `list_tables()`."""


# Partitions (payment_p2022_01, ...) are left out: the agent should query the parent
# table `payment`, which covers all of them.
_LIST_TABLES_SQL = text("""
    SELECT c.relname AS name,
           CASE WHEN c.relkind IN ('v', 'm') THEN 'view' ELSE 'table' END AS kind
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p', 'v', 'm')
      AND NOT c.relispartition
    ORDER BY c.relname
""")


def list_tables() -> list[TableSummary]:
    """Return every table and view the agent may query, sorted by name."""
    with get_engine().connect() as conn:
        rows = conn.execute(_LIST_TABLES_SQL).mappings()
        return [TableSummary(**row) for row in rows]


def describe_table(name: str) -> TableDescription:
    """Return columns, keys and a few sample rows for one table or view."""
    tables = {t.name: t for t in list_tables()}
    if name not in tables:
        # The name comes from the LLM, so it is checked against the real list before
        # it goes anywhere near SQL. The list in the message helps the model retry.
        raise UnknownTableError(f"Unknown table {name!r}. Available: {', '.join(tables)}")

    engine = get_engine()
    inspector = inspect(engine)
    columns = [
        Column(
            name=c["name"],
            type=c["type"].compile(dialect=engine.dialect),
            nullable=c["nullable"],
            allowed_values=list(getattr(c["type"], "enums", None) or []) or None,
        )
        for c in inspector.get_columns(name)
    ]
    foreign_keys = [
        ForeignKey(
            columns=fk["constrained_columns"],
            references_table=fk["referred_table"],
            references_columns=fk["referred_columns"],
        )
        for fk in inspector.get_foreign_keys(name)
    ]
    return TableDescription(
        name=name,
        kind=tables[name].kind,
        columns=columns,
        primary_key=inspector.get_pk_constraint(name)["constrained_columns"],
        foreign_keys=foreign_keys,
        sample_rows=_sample_rows(name, columns),
    )


def _sample_rows(table: str, columns: list[Column]) -> list[dict[str, Any]]:
    quote = get_engine().dialect.identifier_preparer.quote
    wanted = [c.name for c in columns if not c.type.upper().startswith(SKIPPED_SAMPLE_TYPES)]
    sql = text(f"SELECT {', '.join(map(quote, wanted))} FROM {quote(table)} LIMIT {SAMPLE_ROWS}")
    with get_engine().connect() as conn:
        rows = conn.execute(sql).mappings()
        return [{k: _jsonable(v) for k, v in row.items()} for row in rows]


def _jsonable(value: Any) -> Any:
    """Turn a database value into something that serialises cleanly to JSON."""
    if isinstance(value, Decimal):
        return str(value)  # keeps 4.99 exact instead of a float like 4.9900000001
    if isinstance(value, dt.date | dt.time):  # dt.datetime is a subclass of dt.date
        return value.isoformat()
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, str) and len(value) > MAX_VALUE_CHARS:
        return value[:MAX_VALUE_CHARS] + "…"
    return value
