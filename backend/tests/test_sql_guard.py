"""Unit tests for the SQL guard. Pure parsing: no database needed."""

import pytest

from app.sql_guard import SQLGuardError, guard_sql

ALLOWED = [
    "SELECT title FROM film",
    "select f.title, c.name from film f join film_category fc using (film_id) "
    "join category c using (category_id)",
    "WITH top AS (SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY 1) "
    "SELECT * FROM top ORDER BY total DESC",
    "SELECT title FROM film WHERE film_id IN (SELECT film_id FROM inventory)",
    "SELECT first_name FROM actor UNION SELECT first_name FROM customer",
    "SELECT date_trunc('month', payment_date), count(*) FROM payment GROUP BY 1",
    "SELECT 'drop table film' AS harmless_string",
    "SELECT title FROM film;",  # one trailing semicolon is fine
]

# (sql, a piece of the expected error message)
BLOCKED = [
    ("", "empty"),
    ("-- only a comment", "empty"),
    ("SELECT 1; SELECT 2", "exactly one statement"),
    ("SELECT 1; DROP TABLE film", "exactly one statement"),
    ("SELEC title FROM film", "parse"),
    ("SELECT FROM WHERE (", "parse"),
    ("DELETE FROM film", "Only SELECT"),
    ("UPDATE film SET title = 'x'", "Only SELECT"),
    ("INSERT INTO actor (first_name) VALUES ('x')", "Only SELECT"),
    ("DROP TABLE film", "Only SELECT"),
    ("TRUNCATE film", "Only SELECT"),
    ("CREATE TABLE t (id int)", "Only SELECT"),
    ("ALTER TABLE film ADD COLUMN x int", "Only SELECT"),
    ("GRANT SELECT ON film TO public", "Only SELECT"),
    ("COPY film TO '/tmp/film.csv'", "Only SELECT"),
    ("EXPLAIN ANALYZE DELETE FROM film", "Only SELECT"),
    ("VALUES (1), (2)", "Only SELECT"),
    ("WITH gone AS (DELETE FROM film RETURNING *) SELECT * FROM gone", "DELETE"),
    ("WITH x AS (UPDATE film SET title = 'x' RETURNING *) SELECT * FROM x", "UPDATE"),
    ("SELECT * INTO film_copy FROM film", "INTO"),
    ("SELECT * FROM film FOR UPDATE", "FOR UPDATE"),
    ("SELECT pg_sleep(60)", "pg_sleep"),
    ("SELECT title FROM film WHERE pg_sleep(1) IS NOT NULL", "pg_sleep"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
    ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
    ("SELECT query_to_xml('delete from film', true, true, '')", "query_to_xml"),
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed_queries_pass(sql):
    assert guard_sql(sql)


@pytest.mark.parametrize(("sql", "message"), BLOCKED)
def test_blocked_queries_raise(sql, message):
    with pytest.raises(SQLGuardError, match=f"(?i){message}"):
        guard_sql(sql)


@pytest.mark.parametrize(
    ("sql", "expected_limit"),
    [
        ("SELECT title FROM film", "LIMIT 100"),  # added when missing
        ("SELECT title FROM film LIMIT 5", "LIMIT 5"),  # smaller limit kept
        ("SELECT title FROM film LIMIT 5000", "LIMIT 100"),  # larger limit lowered
        ("SELECT title FROM film LIMIT ALL", "LIMIT 100"),  # unreadable limit replaced
        ("SELECT title FROM film FETCH FIRST 10 ROWS ONLY", "FETCH FIRST 10 ROWS ONLY"),
        ("SELECT 1 UNION SELECT 2", "LIMIT 100"),  # applies to the whole UNION
    ],
)
def test_row_limit(sql, expected_limit):
    assert guard_sql(sql).endswith(expected_limit)


def test_parse_error_message_is_plain_text():
    with pytest.raises(SQLGuardError) as info:
        guard_sql("SELEC title FROM film")
    assert "\x1b" not in str(info.value)  # no terminal colour codes for the model
    assert "near 'FROM'" in str(info.value)


def test_custom_row_limit():
    assert guard_sql("SELECT title FROM film", max_rows=10).endswith("LIMIT 10")


def test_limit_is_on_outer_query_not_subquery():
    sql = guard_sql("SELECT * FROM (SELECT title FROM film LIMIT 5000) t")
    assert sql.endswith("LIMIT 100")
    assert "LIMIT 5000" in sql  # inner limit only shapes the subquery; outer one caps rows
