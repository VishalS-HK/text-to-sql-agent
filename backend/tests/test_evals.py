"""Tests for the eval scorer, and a check that every gold query in the golden set works."""

import pytest

from app.executor import QueryResult, run_sql
from evals.cases import CASES
from evals.score import results_match


def qr(columns, rows):
    return QueryResult(sql="", columns=columns, rows=rows, row_count=len(rows))


GOLD = qr(["name", "total"], [["KARL SEAL", "221.55"], ["ELEANOR HUNT", "216.54"]])


@pytest.mark.parametrize(
    ("pred", "match"),
    [
        (GOLD, True),
        # Row order, column order and names, and case don't matter.
        (qr(["t", "n"], [[216.54, "Eleanor Hunt"], [221.55, "Karl Seal"]]), True),
        # Extra columns are fine.
        (
            qr(
                ["id", "n", "c", "t"],
                [[1, "KARL SEAL", 45, 221.55], [2, "ELEANOR HUNT", 46, 216.54]],
            ),
            True,
        ),
        # First and last name in two columns.
        (qr(["f", "l", "t"], [["Karl", "Seal", 221.55], ["Eleanor", "Hunt", 216.54]]), True),
        # Rounded the way a model might.
        (qr(["n", "t"], [["KARL SEAL", 221.6], ["ELEANOR HUNT", 216.5]]), True),
        # Values present but paired with the wrong rows.
        (qr(["n", "t"], [["KARL SEAL", 216.54], ["ELEANOR HUNT", 221.55]]), False),
        (qr(["n", "t"], [["KARL SEAL", 221.55]]), False),  # missing row
        (qr(["n"], [["KARL SEAL"], ["ELEANOR HUNT"]]), False),  # missing column
        (qr(["n", "t"], [["KARL SEAL", 999], ["ELEANOR HUNT", 216.54]]), False),
    ],
)
def test_results_match(pred, match):
    assert results_match(pred, GOLD) is match


def test_ordered_comparison():
    reversed_rows = qr(["name", "total"], list(reversed(GOLD.rows)))
    assert results_match(reversed_rows, GOLD)
    assert not results_match(reversed_rows, GOLD, ordered=True)


def test_errors_never_match():
    assert not results_match(qr([], []).model_copy(update={"error": "boom"}), qr([], []))


def test_case_ids_are_unique():
    ids = [c.id for c in CASES]
    assert len(ids) == len(set(ids))


GOLD_SQL = [(c.id, sql) for c in CASES for t in c.turns for sql in t.gold]


@pytest.mark.parametrize(
    ("case_id", "sql"), GOLD_SQL, ids=[f"{c}-{i}" for i, (c, _) in enumerate(GOLD_SQL)]
)
def test_gold_sql_runs_on_pagila(case_id, sql):
    result = run_sql(sql)
    assert result.error is None, result.error
    assert result.rows and not result.truncated
    assert results_match(result, result)  # the scorer accepts every gold answer as itself


def test_top_compares_only_the_first_rows():
    ranked = qr(["name", "total"], [*GOLD.rows, ["CLARA SHAW", "195.58"]])
    assert not results_match(ranked, GOLD)
    assert results_match(ranked, GOLD, top=True)
    assert not results_match(
        qr(["n"], [["CLARA SHAW"], ["KARL SEAL"]]), qr(["n"], [["KARL SEAL"]]), top=True
    )


def test_close_averages_stay_distinct():
    gold = qr(["rating", "avg"], [["R", "2.9387"], ["NC-17", "2.9710"]])
    assert results_match(qr(["r", "a"], [["R", 2.94], ["NC-17", 2.97]]), gold)
    assert not results_match(qr(["r", "a"], [["R", 2.97], ["NC-17", 2.94]]), gold)


@pytest.mark.parametrize("month", ["2022-03", "2022-03-01", "2022-03-01T00:00:00+00:00"])
def test_months_match_in_any_format(month):
    gold = qr(["month", "total"], [["2022-03-01T00:00:00+00:00", "10.00"]])
    assert results_match(qr(["m", "t"], [[month, 10]]), gold)
    assert not results_match(qr(["m", "t"], [["2022-04-01", 10]]), gold)
    assert not results_match(qr(["m", "t"], [["2022-03-02", 10]]), gold)
