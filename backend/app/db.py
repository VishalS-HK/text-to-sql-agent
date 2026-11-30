"""Database access: one shared SQLAlchemy engine for the whole app.

An Engine holds a pool of connections. Creating it once and reusing it avoids
opening a new TCP connection to Postgres on every request.
"""

from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,  # check a pooled connection is alive before using it
    )


def ping() -> bool:
    """Return True if the database answers a trivial query."""
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT 1")).scalar_one() == 1
