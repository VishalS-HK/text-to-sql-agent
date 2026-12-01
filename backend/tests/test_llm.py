"""Unit tests for llm.py and cli.py with a fake Claude client: no API calls, no cost."""

from types import SimpleNamespace

import pytest

from app import cli
from app.executor import QueryResult
from app.llm import LLMError, build_system_prompt, extract_sql, generate_sql
from app.schema import TableSummary

TABLES = [TableSummary(name="film", kind="table"), TableSummary(name="actor", kind="table")]


class FakeClient:
    """Stands in for anthropic.Anthropic: records the request, returns a canned reply."""

    def __init__(self, text="```sql\nSELECT 1\n```", stop_reason="end_turn"):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._response = SimpleNamespace(
            stop_reason=stop_reason,
            # Haiku 5.5 thinks first, so the reply starts with a thinking block.
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=text),
            ],
            usage=SimpleNamespace(input_tokens=300, output_tokens=120),
        )

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


def test_generate_sql_returns_sql_and_usage():
    draft = generate_sql("anything", client=FakeClient(), tables=TABLES)
    assert draft.sql == "SELECT 1"
    assert (draft.input_tokens, draft.output_tokens) == (300, 120)


def test_request_uses_settings_and_question():
    client = FakeClient()
    generate_sql("how many films?", client=client, tables=TABLES)
    request = client.calls[0]
    assert request["model"] == "claude-haiku-5-5"
    assert request["output_config"] == {"effort": "medium"}
    assert request["messages"] == [{"role": "user", "content": "how many films?"}]
    assert "- film (table)" in request["system"]


def test_system_prompt_lists_every_table():
    prompt = build_system_prompt(TABLES)
    assert "- film (table)" in prompt
    assert "- actor (table)" in prompt


@pytest.mark.parametrize(
    ("stop_reason", "message"),
    [("refusal", "declined"), ("max_tokens", "ran out of tokens")],
)
def test_unusable_stop_reasons_raise(stop_reason, message):
    with pytest.raises(LLMError, match=message):
        generate_sql("x", client=FakeClient(stop_reason=stop_reason), tables=TABLES)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("```sql\nSELECT title FROM film;\n```", "SELECT title FROM film;"),
        ("```SQL\nSELECT 1\n```", "SELECT 1"),
        ("```\nSELECT 1\n```", "SELECT 1"),
        ("Here you go:\n```sql\nSELECT 1\n```\nHope that helps.", "SELECT 1"),
        ("SELECT 1", "SELECT 1"),  # no code block: use the whole reply
    ],
)
def test_extract_sql(text, expected):
    assert extract_sql(text) == expected


def test_extract_sql_rejects_empty_reply():
    with pytest.raises(LLMError, match="no SQL"):
        extract_sql("   ")


def test_format_table():
    result = QueryResult(
        sql="SELECT 1",
        columns=["name", "n"],
        rows=[["Sports", 74], [None, 1]],
        row_count=2,
        truncated=True,
        elapsed_ms=5,
    )
    assert cli.format_table(result).splitlines() == [
        "name   | n",
        "-------+---",
        "Sports | 74",
        "NULL   | 1",
        "(2 rows, 5 ms) (more rows were cut off)",
    ]


def test_cli_end_to_end_with_fake_claude(monkeypatch, capsys):
    # Real database, fake Claude: the generated SQL goes through the guard and runs.
    reply = "```sql\nSELECT name FROM category ORDER BY name LIMIT 2\n```"
    monkeypatch.setattr("app.llm.get_client", lambda: FakeClient(text=reply))
    assert cli.main(["--single-shot", "list two categories"]) == 0
    out = capsys.readouterr().out
    assert "Action" in out and "Animation" in out


def test_cli_reports_blocked_sql(monkeypatch, capsys):
    monkeypatch.setattr("app.llm.get_client", lambda: FakeClient(text="DROP TABLE film"))
    assert cli.main(["--single-shot", "drop it"]) == 1
    assert "rejected error" in capsys.readouterr().err
