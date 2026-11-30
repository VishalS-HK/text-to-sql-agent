"""SQL guard: check model-written SQL before it reaches the database.

This is the first of three layers of safety. The other two are the read-only
`agent_ro` role and `statement_timeout`, which the database enforces no matter what.
The guard exists because it can say *why* a query was rejected: those messages go back
to the model as tool results, so it can fix its own SQL instead of just failing.

We parse the SQL into a syntax tree with sqlglot rather than matching text with regex.
Text matching is easy to fool: `DELETE` hidden inside a CTE, or the word "drop" inside
a string literal, would beat it. The tree tells us what each node actually is.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

DEFAULT_ROW_LIMIT = 100

# Top-level statements we accept: a SELECT (with or without WITH), or a UNION /
# INTERSECT / EXCEPT of SELECTs.
_ALLOWED_ROOTS = (exp.Select, exp.SetOperation)

# Node types that must not appear anywhere in the tree, not even inside a CTE or
# subquery. `Command` is what sqlglot returns for statements it can't fully parse
# (EXPLAIN, VACUUM, ...), so rejecting it also covers the cases we didn't list.
_FORBIDDEN_NODES: dict[type[exp.Expression], str] = {
    exp.Insert: "INSERT",
    exp.Update: "UPDATE",
    exp.Delete: "DELETE",
    exp.Merge: "MERGE",
    exp.Create: "CREATE",
    exp.Drop: "DROP",
    exp.Alter: "ALTER",
    exp.TruncateTable: "TRUNCATE",
    exp.Copy: "COPY",
    exp.Grant: "GRANT",
    exp.Command: "this kind of statement",
    exp.Into: "SELECT ... INTO (it creates a table)",
    exp.Lock: "FOR UPDATE / FOR SHARE (row locks)",
}

# Functions that are valid in a SELECT but do something other than read data: sleep,
# read server files, signal other sessions, change settings, or run a SQL string.
_FORBIDDEN_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
        "pg_try_advisory_lock",
        "set_config",
        "nextval",
        "setval",
        "lo_import",
        "lo_export",
        "dblink",
        "dblink_exec",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "cursor_to_xml",
    }
)


class SQLGuardError(ValueError):
    """The SQL was rejected. The message is written for the model to act on."""


def guard_sql(sql: str, max_rows: int = DEFAULT_ROW_LIMIT) -> str:
    """Validate `sql` and return a safe version of it, with a row limit added.

    Raises SQLGuardError if the SQL can't be parsed, isn't exactly one read-only
    query, or uses a forbidden statement or function.
    """
    tree = _parse_single_statement(sql)

    if not isinstance(tree, _ALLOWED_ROOTS):
        raise SQLGuardError(
            f"Only SELECT queries are allowed (got {tree.key.upper()}). "
            "Rewrite it as a single SELECT or WITH ... SELECT."
        )

    for node in tree.walk():
        if label := _FORBIDDEN_NODES.get(type(node)):
            raise SQLGuardError(f"{label} is not allowed: this database is read-only.")
        if isinstance(node, exp.Func) and _function_name(node) in _FORBIDDEN_FUNCTIONS:
            raise SQLGuardError(f"The function {_function_name(node)}() is not allowed.")

    return _apply_row_limit(tree, max_rows).sql(dialect="postgres")


def _parse_single_statement(sql: str) -> exp.Expression:
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError as e:
        raise SQLGuardError(f"Could not parse the SQL: {_describe_parse_error(e)}") from e

    if not statements:
        raise SQLGuardError("The SQL is empty.")
    if len(statements) > 1:
        raise SQLGuardError(
            f"Send exactly one statement (got {len(statements)}). Remove the extra ';'."
        )
    return statements[0]


def _describe_parse_error(e: ParseError) -> str:
    # str(e) includes terminal colour codes; build a plain message from the fields.
    if not e.errors:
        return str(e)
    err = e.errors[0]
    return f"{err['description']} near '{err['highlight']}' (line {err['line']})."


def _function_name(node: exp.Func) -> str:
    # Functions sqlglot doesn't know become `Anonymous` and keep the name as written.
    if isinstance(node, exp.Anonymous):
        return node.name.lower()
    return node.sql_name().lower()


def _apply_row_limit(tree: exp.Query, max_rows: int) -> exp.Query:
    """Add LIMIT max_rows, or lower an existing limit that is larger than that.

    A limit we can't read as a plain number (LIMIT ALL, LIMIT $1, an expression) is
    replaced too, because we can't prove it stays under max_rows.
    """
    current = _limit_value(tree.args.get("limit"))
    if current is not None and current <= max_rows:
        return tree
    return tree.limit(max_rows, copy=False)


def _limit_value(node: exp.Expression | None) -> int | None:
    if isinstance(node, exp.Limit):
        value = node.expression
    elif isinstance(node, exp.Fetch):  # FETCH FIRST n ROWS ONLY
        value = node.args.get("count")
    else:
        return None
    if isinstance(value, exp.Literal) and value.is_int:
        return int(value.this)
    return None
