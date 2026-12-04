"""Execution accuracy: does the agent's query return the same data as the gold query?

Comparing SQL text would fail correct answers written differently (JOIN order,
aliases, CTEs), so we run both queries and compare their results:
- Every gold column must match some column of the agent's result (extra agent
  columns, such as a count next to a name, are fine; column names don't matter).
- Same rows, in any order unless the turn is marked `ordered`. With `top`, only the
  agent's first rows count: "which X has the most?" answered with a ranked list.
- Numbers match within rounding (0.006, or 0.1%); strings ignore case.
- A month matches as 2022-03, 2022-03-01, or midnight on 2022-03-01.
- First and last name in two columns also match one "first last" gold column.
"""

import re
from decimal import Decimal
from typing import Any

from app.executor import QueryResult

_MONTH_START = re.compile(r"(\d{4}-\d{2})-01(T00:00:00(\+00:00)?)?")


def results_match(
    pred: QueryResult, gold: QueryResult, ordered: bool = False, top: bool = False
) -> bool:
    if pred.error or gold.error:
        return False
    pred_rows = pred.rows[: len(gold.rows)] if top else pred.rows
    if len(pred_rows) != len(gold.rows):
        return False
    gold_cols = _columns(gold.rows, len(gold.columns))
    pred_cols = _columns(pred_rows, len(pred.columns))
    pred_cols += _joined_pairs(pred_cols)
    gold_rows = list(zip(*gold_cols, strict=True))

    # Columns that could stand for each gold column: same values, ignoring row order.
    candidates = [[j for j, p in enumerate(pred_cols) if _same_values(p, g)] for g in gold_cols]
    # Try each way of assigning distinct agent columns to the gold columns. Values
    # alone aren't enough: the rows must line up too (the right name with the right sum).
    for choice in _assignments(candidates):
        rows = list(zip(*(pred_cols[j] for j in choice), strict=True))
        if _same_rows(rows, gold_rows, ordered):
            return True
    return False


def _columns(rows: list[list[Any]], width: int) -> list[tuple]:
    if not rows:
        return [() for _ in range(width)]
    return [tuple(_norm(v) for v in col) for col in zip(*rows, strict=True)]


def _norm(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float | Decimal):
        return float(value)
    if isinstance(value, str):
        try:  # NUMERIC arrives as a string (see jsonable.py)
            return float(value)
        except ValueError:
            month = _MONTH_START.fullmatch(value)
            return month[1] if month else value.strip().lower()
    return value


def _eq(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 0.006 or abs(a - b) <= 0.001 * abs(b)
    return a == b


def _sort_key(v: Any) -> tuple:
    return (0, v, "") if isinstance(v, float) else (1, 0.0, str(v))


def _same_values(p: tuple, g: tuple) -> bool:
    # Rounding never reorders values, so sorted columns line up pairwise.
    pairs = zip(sorted(p, key=_sort_key), sorted(g, key=_sort_key), strict=True)
    return all(_eq(a, b) for a, b in pairs)


def _same_rows(rows: list[tuple], gold: list[tuple], ordered: bool) -> bool:
    def row_eq(r: tuple, g: tuple) -> bool:
        return all(_eq(a, b) for a, b in zip(r, g, strict=True))

    if ordered:
        return all(row_eq(r, g) for r, g in zip(rows, gold, strict=True))
    unused = list(rows)
    for g in gold:
        match = next((r for r in unused if row_eq(r, g)), None)
        if match is None:
            return False
        unused.remove(match)
    return True


def _joined_pairs(cols: list[tuple]) -> list[tuple]:
    """'first' and 'last' columns side by side, also as one 'first last' column."""
    pairs = []
    for a, b in zip(cols, cols[1:], strict=False):
        if all(isinstance(v, str) for v in a + b):
            pairs.append(tuple(f"{x} {y}" for x, y in zip(a, b, strict=True)))
    return pairs


def _assignments(candidates: list[list[int]], limit: int = 1000):
    """Distinct-column choices, one per gold column (at most `limit` tried)."""
    tried = 0

    def walk(i: int, used: tuple[int, ...]):
        nonlocal tried
        if i == len(candidates):
            tried += 1
            yield used
            return
        for j in candidates[i]:
            if j not in used and tried < limit:
                yield from walk(i + 1, (*used, j))

    yield from walk(0, ())
