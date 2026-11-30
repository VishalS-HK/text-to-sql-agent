"""Integration tests for schema introspection: need the Pagila container running."""

import json

import pytest

from app.schema import UnknownTableError, describe_table, list_tables


def test_list_tables_includes_tables_and_views():
    kinds = {t.name: t.kind for t in list_tables()}
    assert kinds["film"] == "table"
    assert kinds["payment"] == "table"  # partitioned parent table
    assert kinds["film_list"] == "view"


def test_list_tables_hides_partitions():
    assert not [t.name for t in list_tables() if t.name.startswith("payment_p")]


def test_describe_film_columns():
    film = describe_table("film")
    types = {c.name: c.type for c in film.columns}
    assert types["title"] == "TEXT"
    assert types["special_features"] == "TEXT[]"
    assert film.primary_key == ["film_id"]


def test_enum_column_lists_allowed_values():
    rating = next(c for c in describe_table("film").columns if c.name == "rating")
    assert rating.allowed_values == ["G", "PG", "PG-13", "R", "NC-17"]


def test_describe_rental_foreign_keys():
    fks = {fk.references_table: fk for fk in describe_table("rental").foreign_keys}
    assert set(fks) == {"customer", "inventory", "staff"}
    assert fks["customer"].columns == ["customer_id"]
    assert fks["customer"].references_columns == ["customer_id"]


def test_sample_rows_are_capped_skipped_and_json_safe():
    film = describe_table("film")
    assert len(film.sample_rows) == 3
    assert "fulltext" not in film.sample_rows[0]  # tsvector is skipped
    assert all(len(r["description"]) <= 81 for r in film.sample_rows)  # 80 chars + "…"
    json.dumps(film.model_dump())  # Decimal and timestamp values must serialise


def test_view_has_no_keys():
    view = describe_table("film_list")
    assert view.kind == "view"
    assert view.primary_key == []
    assert view.foreign_keys == []


@pytest.mark.parametrize("name", ["films", "payment_p2022_01", 'film"; DROP TABLE film; --'])
def test_unknown_table_is_rejected(name):
    with pytest.raises(UnknownTableError, match="Available: actor"):
        describe_table(name)
