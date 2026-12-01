"""Tests for the agent's tools. run_tool cases use the real Pagila database."""

import json

import pytest

from app.tools import TOOLS, ToolOutcome, run_tool, tool_result_block


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t["name"])
def test_tool_schemas_are_strict(tool):
    # strict: true requires additionalProperties false and every property required.
    schema = tool["input_schema"]
    assert tool["strict"] is True
    assert tool["description"]
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert sorted(schema.get("required", [])) == sorted(schema["properties"])


def test_list_tables():
    outcome = run_tool("list_tables", {})
    assert not outcome.is_error
    names = [t["name"] for t in json.loads(outcome.content)]
    assert "film" in names


def test_describe_table():
    outcome = run_tool("describe_table", {"table_name": "film"})
    assert not outcome.is_error
    data = json.loads(outcome.content)
    assert "title" in [c["name"] for c in data["columns"]]
    assert "allowed_values" not in data["columns"][0]  # None fields are left out


def test_describe_unknown_table_lists_real_ones():
    outcome = run_tool("describe_table", {"table_name": "films"})
    assert outcome.is_error
    assert "Available:" in json.loads(outcome.content)["error"]


def test_run_sql_returns_rows():
    outcome = run_tool("run_sql", {"sql": "SELECT name FROM category ORDER BY name LIMIT 1"})
    assert not outcome.is_error
    assert json.loads(outcome.content) == {
        "columns": ["name"],
        "rows": [["Action"]],
        "row_count": 1,
        "truncated": False,
    }


def test_run_sql_database_error_is_an_error_result():
    outcome = run_tool("run_sql", {"sql": "SELECT titel FROM film"})
    assert outcome.is_error
    data = json.loads(outcome.content)
    assert data["error"].startswith("database error:")
    assert "film.title" in data["error"]  # Postgres's HINT reaches the model
    assert data["sql"].startswith("SELECT titel")


def test_run_sql_rejected_query_is_an_error_result():
    outcome = run_tool("run_sql", {"sql": "DELETE FROM film"})
    assert outcome.is_error
    assert json.loads(outcome.content)["error"].startswith("rejected error:")


def test_unknown_tool():
    outcome = run_tool("drop_everything", {})
    assert outcome.is_error
    assert "run_sql" in json.loads(outcome.content)["error"]


def test_unexpected_failure_is_caught(monkeypatch):
    def broken(_sql):
        raise ConnectionError("db down, password=secret")

    monkeypatch.setattr("app.tools.run_sql", broken)
    outcome = run_tool("run_sql", {"sql": "SELECT 1"})
    assert outcome.is_error
    assert "ConnectionError" in outcome.content
    assert "secret" not in outcome.content  # the raw message is not passed on


def test_tool_result_block():
    assert tool_result_block("toolu_1", ToolOutcome(content="{}")) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "{}",
    }
    error_block = tool_result_block("toolu_2", ToolOutcome(content="{}", is_error=True))
    assert error_block["is_error"] is True
