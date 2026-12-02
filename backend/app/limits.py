"""Abuse limits for a public demo: every question costs real money on the Claude bill.

Two checks, both answered with 429 and a Retry-After header before any work is done:
- per client IP, per minute: one visitor (or script) can't flood the API;
- for everyone together, per UTC day: a hard ceiling on Claude calls, so the bill has
  a known maximum even if many IPs share the work.

The counts live in memory. That is enough for one server process, which is what we
deploy; a restart or redeploy starts the counts again. Several processes or machines
would need a shared store such as Redis instead.

The client IP: behind a proxy, `request.client.host` is the proxy, so every visitor
would share one limit. Set CLIENT_IP_HEADER to a header the proxy itself writes (on
Fly.io, `Fly-Client-IP`) and its value is used instead. Don't trust X-Forwarded-For
for this: its leftmost entry, the one servers usually pick, is whatever the client
sent, so anyone could claim a new IP per request and skip the per-IP limit. Only set
CLIENT_IP_HEADER when the app is reachable through that proxy alone, as on Fly;
otherwise a client could send the header itself.
"""

import math
import threading
import time
from collections import Counter
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request

from app.config import get_settings


class FixedWindowLimiter:
    """At most `limit` hits per key in each `window` seconds (0 means no limit).

    Fixed windows, not sliding ones: a burst can straddle two windows and get up to
    twice the limit, which is fine for stopping abuse and needs one counter per key.
    """

    def __init__(self, window: float, clock=time.time) -> None:
        self.window = window
        self.clock = clock
        self._lock = threading.Lock()  # endpoints run in a thread pool
        self._current: float | None = None
        self._counts: Counter[str] = Counter()

    def hit(self, key: str, limit: int) -> float | None:
        """Count one hit. Return None if allowed, else the seconds until it would be."""
        if limit <= 0:
            return None
        now = self.clock()
        start = now - now % self.window
        with self._lock:
            if start != self._current:
                # A new window: drop every old count, so memory stays one entry per key.
                self._current = start
                self._counts.clear()
            if self._counts[key] >= limit:
                return start + self.window - now
            self._counts[key] += 1
            return None

    def reset(self) -> None:
        with self._lock:
            self._current = None
            self._counts.clear()


_per_minute = FixedWindowLimiter(60)
_per_day = FixedWindowLimiter(86400)  # epoch-aligned, so each window is one UTC day


def reset() -> None:
    """Forget every count (for tests)."""
    _per_minute.reset()
    _per_day.reset()


def _too_many(retry_after: float, message: str) -> HTTPException:
    seconds = max(1, math.ceil(retry_after))
    return HTTPException(429, message, headers={"Retry-After": str(seconds)})


def _client_ip(request: Request) -> str:
    header = get_settings().client_ip_header
    if header and (ip := request.headers.get(header, "").strip()):
        return ip
    return request.client.host if request.client else "unknown"


def limit_chat(request: Request) -> None:
    """Dependency for /chat and /chat/stream: per-IP rate, then the daily cap."""
    settings = get_settings()
    wait = _per_minute.hit(f"chat:{_client_ip(request)}", settings.chat_per_minute_per_ip)
    if wait is not None:
        raise _too_many(wait, "Too many questions. Wait a minute and try again.")
    # Only questions that passed the per-IP check count toward the daily cap.
    wait = _per_day.hit("chat", settings.daily_chat_cap)
    if wait is not None:
        reset_at = datetime.now(UTC) + timedelta(seconds=wait)
        raise _too_many(
            wait,
            f"This demo has answered its {settings.daily_chat_cap} questions for today. "
            f"Try again after {reset_at:%H:%M} UTC.",
        )


def limit_sql_run(request: Request) -> None:
    """Dependency for /sql/run: no Claude call, but each run is a database query."""
    limit = get_settings().sql_runs_per_minute_per_ip
    wait = _per_minute.hit(f"sql:{_client_ip(request)}", limit)
    if wait is not None:
        raise _too_many(wait, "Too many queries. Wait a minute and try again.")
