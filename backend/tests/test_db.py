"""Integration tests: need the Pagila container running (docker compose up -d)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import Settings
from app.db import get_engine, ping


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@example:5432/x")
    assert Settings().database_url.endswith("@example:5432/x")


def test_ping():
    assert ping() is True


def test_pagila_is_loaded():
    with get_engine().connect() as conn:
        film_count = conn.execute(text("SELECT count(*) FROM film")).scalar_one()
    assert film_count == 1000


def test_agent_role_cannot_write():
    # The role is read-only at the database level, so even a valid UPDATE must fail.
    with get_engine().connect() as conn, pytest.raises(DBAPIError, match="read-only"):
        conn.execute(text("UPDATE film SET title = 'hacked' WHERE film_id = 1"))
