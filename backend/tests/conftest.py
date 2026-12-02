import pytest

from app import limits
from app.config import get_settings


@pytest.fixture(autouse=True)
def sessions_db(tmp_path, monkeypatch):
    """Give every test its own empty sessions database."""
    path = tmp_path / "sessions.db"
    monkeypatch.setattr(get_settings(), "sessions_db_path", str(path))
    return path


@pytest.fixture(autouse=True)
def fresh_limits():
    """Start every test with no requests counted against the rate limits."""
    limits.reset()
