"""Conversation store: one SQLite file keeps each session's history between requests.

Follow-ups work because each /chat call sends Claude the whole conversation so far,
including earlier tool calls and SQL. "Now only for 2023" can then edit the last
query instead of starting over. The API is stateless; this file is the memory.

Two tables:
- sessions: the full Claude message history, as JSON, sent back on the next turn.
- turns: one row per question with the response the user saw, to show it again.

A session is created by its first saved turn, so a failed first call leaves nothing.
"""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from app.config import get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    turn_count INTEGER NOT NULL,
    messages TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    session_id TEXT NOT NULL REFERENCES sessions(id),
    idx INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    question TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (session_id, idx)
);
"""


class SessionConflict(Exception):
    """Another request saved a turn to this session first."""


class Session(BaseModel):
    id: str
    turn_count: int
    messages: list[Any]


class Turn(BaseModel):
    question: str
    created_at: str
    response: dict[str, Any]


def load_session(session_id: str) -> Session | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT turn_count, messages FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    if row is None:
        return None
    return Session(id=session_id, turn_count=row[0], messages=json.loads(row[1]))


def save_turn(
    session_id: str, idx: int, question: str, messages: list[Any], response: dict[str, Any]
) -> None:
    """Save turn number `idx` and the history after it, in one transaction.

    The turns primary key makes this safe without locks: if two requests continue
    the same session at once, both try to insert the same idx, and the second gets
    SessionConflict instead of silently overwriting the first one's history.
    """
    now = datetime.now(UTC).isoformat()
    with closing(_connect()) as conn, conn:  # `with conn` commits, or rolls back on error
        conn.execute(
            "INSERT INTO sessions (id, created_at, turn_count, messages) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET turn_count = excluded.turn_count, "
            "messages = excluded.messages",
            (session_id, now, idx + 1, json.dumps(to_jsonable_messages(messages))),
        )
        try:
            conn.execute(
                "INSERT INTO turns (session_id, idx, created_at, question, response) "
                "VALUES (?, ?, ?, ?, ?)",
                (session_id, idx, now, question, json.dumps(response)),
            )
        except sqlite3.IntegrityError as e:
            raise SessionConflict(session_id) from e


def list_turns(session_id: str) -> list[Turn] | None:
    """The session's turns in order, or None if there is no such session."""
    if load_session(session_id) is None:
        return None
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT question, created_at, response FROM turns WHERE session_id = ? ORDER BY idx",
            (session_id,),
        ).fetchall()
    return [Turn(question=q, created_at=c, response=json.loads(r)) for q, c, r in rows]


def to_jsonable_messages(messages: list[Any]) -> list[Any]:
    """Turn SDK content blocks into plain dicts that can go back to the API as-is.

    to_dict() keeps only the fields the API actually sent, under their API names, so
    a thinking block keeps its signature and comes back byte-for-byte as Claude wrote it.
    """
    return [{**m, "content": _content(m["content"])} for m in messages]


def _content(content: Any) -> Any:
    if isinstance(content, str):
        return content
    return [_block(b) for b in content]


def _block(block: Any) -> Any:
    if isinstance(block, dict):
        return block  # already plain (e.g. our tool_result blocks)
    if hasattr(block, "to_dict"):
        return block.to_dict(mode="json")
    return dict(vars(block))  # simple stand-ins, as used in tests


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().sessions_db_path)
    conn.executescript(_SCHEMA)
    return conn
