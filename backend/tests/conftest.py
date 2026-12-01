import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def sessions_db(tmp_path, monkeypatch):
    """Give every test its own empty sessions database."""
    path = tmp_path / "sessions.db"
    monkeypatch.setattr(get_settings(), "sessions_db_path", str(path))
    return path
