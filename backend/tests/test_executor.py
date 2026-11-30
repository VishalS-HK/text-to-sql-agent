"""Integration tests for run_sql: need the Pagila container running."""

import json

import pytest

from app.executor import run_sql


def test_returns_columns_and_rows():
    result = run_sql("SELECT film_id, title FROM film WHERE film_id IN (1, 2) ORDER BY film_id")
    assert result.error is None
    assert result.columns == ["film_id", "title"]
    assert result.rows == [[1, "ACADEMY DINOSAUR"], [2, "ACE GOLDFINGER"]]
    assert result.row_count == 2
    assert result.truncated is False


def test_result_is_json_serialisable():
    # Decimal, timestamp and interval values must all survive json.dumps.
    result = run_sql(
        "SELECT amount, payment_date, payment_date - payment_date AS gap FROM payment LIMIT 1"
    )
    assert result.error is None
    json.dumps(result.model_dump())


def test_truncates_and_reports_it():
    result = run_sql("SELECT title FROM film", max_rows=5)
    assert result.row_count == 5
    assert result.truncated is True


def test_exactly_max_rows_is_not_truncated():
    result = run_sql("SELECT title FROM film LIMIT 5", max_rows=5)
    assert result.row_count == 5
    assert result.truncated is False


def test_guard_rejection_is_returned_not_raised():
    result = run_sql("DROP TABLE film")
    assert result.error_kind == "rejected"
    assert "Only SELECT" in result.error
    assert result.rows == []


def test_database_error_keeps_postgres_hint():
    # The HINT is what lets the model fix its own typo.
    result = run_sql("SELECT titel FROM film")
    assert result.error_kind == "database"
    assert 'column "titel" does not exist' in result.error
    assert "film.title" in result.error


def test_timeout_is_returned_not_raised():
    result = run_sql("SELECT count(*) FROM rental a, rental b", timeout_ms=200)
    assert result.error_kind == "timeout"
    assert "200 ms" in result.error


def test_timeout_does_not_leak_to_the_next_query():
    # set_config(..., true) is transaction-local, so a pooled connection that ran a
    # query with a tiny timeout must not keep that timeout.
    run_sql("SELECT 1", timeout_ms=1)
    result = run_sql("SELECT count(*) FROM rental a, (SELECT 1 FROM rental LIMIT 20) b")
    assert result.error is None


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT '50%' AS p", "50%"),  # psycopg would read % as a placeholder
        ("SELECT ':name' AS p", ":name"),  # SQLAlchemy text() would read a bind param
        ("SELECT '10:30' AS p", "10:30"),
    ],
)
def test_special_characters_are_sent_as_written(sql, expected):
    result = run_sql(sql)
    assert result.error is None
    assert result.rows == [[expected]]


def test_like_pattern_works():
    result = run_sql("SELECT count(*) FROM film WHERE title LIKE 'A%'")
    assert result.error is None
    assert result.rows[0][0] > 0
